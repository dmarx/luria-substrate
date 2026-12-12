"""Opt-in #121 operators. No SQL supplied by a record is executed."""
from contextlib import closing
from dataclasses import dataclass
import json
import sqlite3

from luria_substrate.kernel import AccessPath, Collection, Domain, Operator
from luria_substrate.native import InvalidMutation, _id, canonical
from luria_substrate.query_expression import validate_binding, validate_expression
from luria_substrate.realization import MATERIAL
from luria_substrate.review_facts import current
from project.delegated_queries import Inputs, ONE, PREMISES, sqlite
from project.query_reachability import worklist

PLANS = ("python", "bulk", "keyed", "split", "split_python")


@dataclass(frozen=True)
class Review:
    """Fixed trusted template. Parameters are logical IDs, never SQL identifiers."""
    root_type: str
    depends: str
    evidence: str

    def __post_init__(self):
        for value in (self.root_type, self.depends, self.evidence):
            _id(value)

    def params(self, root):
        return dict(root=root, depends=self.depends, evidence=self.evidence)


def python_gaps(inputs, args):
    def adjacent(node):
        return (x for x in inputs.targets(node, args["depends"]) if inputs.revision(x))

    root = args["root"]
    return {(x, inputs.revision(x)) for x in worklist(root, adjacent) - {root}
            if not any(inputs.revision(y) for y in inputs.targets(x, args["evidence"]))}


SNAPSHOT_SQL = """
WITH RECURSIVE reach(id) AS (
    VALUES (:root)
    UNION
    SELECT e.dst FROM reach r JOIN edge e ON e.src=r.id
        JOIN live l ON l.id=e.dst WHERE e.pred=:depends
)
SELECT r.id, l.rev FROM reach r JOIN live l ON l.id=r.id
WHERE r.id<>:root AND NOT EXISTS (
    SELECT 1 FROM edge e JOIN live w ON w.id=e.dst
    WHERE e.src=r.id AND e.pred=:evidence
)
"""


def staged(reader, spec, roots, *, explain=False):
    """One partition stages and indexes a complete snapshot once for all roots."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE live(id TEXT PRIMARY KEY, rev INTEGER) WITHOUT ROWID;
            CREATE TABLE edge(src TEXT, pred TEXT, dst TEXT,
                              PRIMARY KEY(src,pred,dst)) WITHOUT ROWID;
        """)
        db.executemany("INSERT INTO live VALUES (?,?)",
                       ((x, n) for x, _, n, _, payload in reader.lookup("pilot_current")
                        if not json.loads(payload)["withdrawn"]))
        db.executemany("INSERT INTO edge VALUES (?,?,?)", reader.lookup("pilot_edges"))
        if explain:
            return [row[-1] for row in db.execute("EXPLAIN QUERY PLAN " + SNAPSHOT_SQL,
                                                 spec.params(roots[0]))]
        return {(root, x, rev) for root in roots
                for x, rev in db.execute(SNAPSHOT_SQL, spec.params(root))}


def review_plan(spec, mode):
    """Named kernel extension for an isolated database. Root IDs witness the count."""
    if mode not in PLANS:
        raise ValueError(mode)
    version = canonical(["review-v1", mode, spec.root_type, spec.depends, spec.evidence])
    collections, paths, operators = [], [], []

    def add(name, arity, reads, evaluate, domain, **indexes):
        collections.append(Collection(name, arity))
        operators.append(Operator(name, name, reads, evaluate, domain, version))
        paths.extend(AccessPath(k, name, cols) for k, cols in indexes.items())

    def available(key, reader):
        inputs = ((spec.root_type, "type"), (spec.depends, "predicate"), (spec.evidence, "predicate"))
        missing = [x for x, kind in inputs if (x, kind) not in reader.lookup("ontology_live_of", (x,))]
        return {(key[0], "blocked" if missing else "ok")}

    add("pilot_status", 2, ("ontology_live_of",), available,
        Domain("type_members", (spec.root_type,), (1,)), pilot_enabled=(1,), pilot_status_of=(0,))
    roots = Domain("pilot_enabled", ("ok",), (0,))
    if mode in ("split", "split_python"):
        def reach(key, reader):
            root, = key
            inputs = Inputs(reader)
            if mode == "split_python":
                def adjacent(node):
                    return (x for x in inputs.targets(node, spec.depends) if inputs.live(x))
                return {(root, x) for x in worklist(root, adjacent) - {root}}
            return {(root, x) for x, in sqlite(inputs, spec.params(root), PREMISES)}

        add("pilot_reach", 2, ("outgoing", "ontology_live_of"), reach, roots,
            pilot_nodes=(), pilot_parents=(1,))

        def gaps(key, reader):
            # The domain projects distinct premise IDs across all decision roots.
            # ONE excludes :root. Empty string cannot name a native identity.
            args = dict(premise=key[0], root="", evidence=spec.evidence)
            inputs = Inputs(reader)
            if mode == "split_python":
                if any(inputs.revision(x) for x in inputs.targets(key[0], spec.evidence)):
                    return set()
                rows = {(key[0], inputs.revision(key[0]))}
            else:
                rows = sqlite(inputs, args, ONE)
            return {(root, x, rev) for x, rev in rows
                    for root, _ in reader.lookup("pilot_parents", key)}

        domain = Domain("pilot_nodes", (), (1,))
        reads = ("outgoing", "current_of", "pilot_parents")
    elif mode == "bulk":
        domain = None
        paths.extend([AccessPath("pilot_current", "current", ()),
                      AccessPath("pilot_edges", "asserted_edge", ())])
        reads = ("pilot_current", "pilot_edges", "pilot_enabled")

        def gaps(key, reader):
            enabled = sorted(x for x, _ in reader.lookup("pilot_enabled", ("ok",)))
            return staged(reader, spec, enabled) if enabled else set()
    else:
        domain = roots
        reads = ("outgoing", "current_of")
        evaluate = python_gaps if mode == "python" else sqlite

        def gaps(key, reader):
            root, = key
            rows = evaluate(Inputs(reader), spec.params(root))
            return {(root, x, rev) for x, rev in rows}

    add("pilot_gap", 3, reads, gaps, domain, pilot_by_root=(0,), pilot_by_node=(1,), pilot_pairs=())

    def count(key, reader):
        pairs = reader.lookup("pilot_by_node", key)
        witnesses = sorted({root for root, _, _ in pairs})
        revision, = {rev for _, _, rev in pairs}
        return {(key[0], revision, len(witnesses), canonical(witnesses))}

    add("pilot_count", 4, ("pilot_by_node",), count, Domain("pilot_pairs", (), (1,)))
    return dict(collections=collections, paths=paths, operators=operators)


def read_views(record, roots):
    """Call within the caller's pinned snapshot. Stable identity order."""
    result = []
    for root in sorted(roots):
        status = record.lookup("pilot_status_of", (root,))
        if not status:
            raise InvalidMutation("unknown review root")
        (_, state), = status
        rows = sorted((x, rev) for _, x, rev in record.lookup("pilot_by_root", (root,)))
        result.append((root, state, rows))
    return result


def compile_union(reader, binding):
    """Compile only the exact v2 composition union used at journal head 109."""
    def expect(x, kind):
        if (x, kind) not in reader.lookup("identity_of", (x,)):
            raise InvalidMutation("wrong parameter kind")

    b = current(reader, binding)
    if not b or b["kind"] != "query_binding" or b["data"]["withdrawn"]:
        raise InvalidMutation("unavailable binding")
    bound = b["data"]["realization"]
    q = current(reader, bound["query"])
    if not q or q["kind"] != "query" or q["data"]["withdrawn"]:
        raise InvalidMutation("unavailable query")
    spec = q["data"]["realization"]
    if spec.get("version") != 2:
        raise InvalidMutation("unsupported version")
    validate_expression(spec, expect, material=MATERIAL)
    validate_binding(spec, bound["params"], expect)
    names = spec["types"]
    if (spec["kind"] != "composition" or spec["order"] != "code" or
            spec["where"] != ["or", *[["type", n] for n in names]]):
        raise InvalidMutation("unsupported selector")
    types = [bound["params"][name] for name in names]
    if any((x, "type") not in reader.lookup("ontology_live_of", (x,)) for x in types):
        raise InvalidMutation("unavailable type")

    def members(x):
        return canonical([oid for _, oid in reader.lookup("type_members", (x,))])

    def composition(oid):
        return (oid, "composition") in reader.lookup("identity_of", (oid,))

    def code(oid):
        return next((c for c, _ in reader.lookup("realization_code_of", (oid,))), "")

    with closing(sqlite3.connect(":memory:")) as db:
        db.create_function("members", 1, members)
        db.create_function("composition", 1, composition)
        db.create_function("code", 1, code)
        rows = db.execute("""
            SELECT DISTINCT m.value FROM json_each(?) t
            CROSS JOIN json_each(members(t.value)) m
            WHERE composition(m.value) ORDER BY code(m.value), m.value
        """, (canonical(types),))
        return dict(binding_revision=b["revision"], query=q["id"], query_revision=q["revision"],
                    members=[oid for oid, in rows])


def union_plan():
    def evaluate(key, reader):
        try:
            result = compile_union(reader, key[0])
        except InvalidMutation as exc:
            return {(key[0], "blocked", str(exc))}
        return {(key[0], "ok", canonical(result))}

    return dict(collections=[Collection("pilot_union", 3)],
                operators=[Operator("pilot_union", "pilot_union",
                                    ("current_of", "ontology_live_of", "type_members",
                                     "identity_of", "realization_code_of"), evaluate,
                                    Domain("realization_kind", ("query_binding",), (0,)),
                                    version="union-v1")])
