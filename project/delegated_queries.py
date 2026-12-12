"""Optional experiment. Fixed, trusted queries over a transaction-local Reader."""
from contextlib import closing
from functools import cache
import json
import sqlite3

from luria_substrate.review_facts import current, retired


class Inputs:
    """Fresh per operator partition, including when several roots share a premise."""

    def __init__(self, reader):
        @cache
        def targets(source, predicate):
            return tuple(sorted(t for _, _, t in reader.lookup("outgoing", (source, predicate))))

        @cache
        def revision(oid):
            obj = current(reader, oid)
            if obj and not retired(obj["data"]):
                return obj["revision"]
            return None

        # For the split closure, revisions are irrelevant. Native supersession
        # withdraws the object, so ontology_live_of is sufficient here.
        self.live = lambda x: bool(reader.lookup("ontology_live_of", (x,)))
        self.targets = targets
        self.revision = revision


# Keep the recursive key finite even in cycles. Only the final projection
# attaches a revision. The root is a traversal seed, never its own premise.
CLOSURE = """
WITH RECURSIVE reach(id) AS (
    SELECT :root WHERE is_live(:root)
    UNION
    SELECT e.value FROM reach AS r
    CROSS JOIN {links} AS e
    WHERE is_live(e.value)
)
"""
GAPS = """
SELECT r.id, live_revision(r.id) FROM reach AS r
WHERE r.id <> :root AND NOT EXISTS (
    SELECT 1 FROM {witnesses} AS w
    WHERE live_revision(w.value) IS NOT NULL
)
"""
WHOLE = CLOSURE + GAPS
PREMISES = CLOSURE + "SELECT id FROM reach WHERE id <> :root"
ONE = "WITH reach(id) AS (VALUES (:premise)) " + GAPS


def sqlite(inputs, params, sql=WHOLE):
    with closing(sqlite3.connect(":memory:")) as db:
        check = inputs.live if sql == PREMISES else lambda x: inputs.revision(x) is not None
        db.create_function("is_live", 1, check)
        db.create_function("live_revision", 1, inputs.revision)
        db.create_function("targets", 2, lambda x, p: json.dumps(inputs.targets(x, p)))
        query = sql.format(links="json_each(targets(r.id, :depends))",
                           witnesses="json_each(targets(r.id, :evidence))")
        return set(db.execute(query, params))


def virtual(inputs, params):
    """Try APSW's existing table adapter instead of writing a virtual table."""
    import apsw.ext

    def edges(source, predicate):
        for target in inputs.targets(source, predicate):
            yield (target,)

    edges.columns = ("value",)
    edges.column_access = apsw.ext.VTColumnAccess.By_Index
    with closing(apsw.Connection(":memory:")) as db:
        db.create_scalar_function("is_live", lambda x: inputs.revision(x) is not None, 1)
        db.create_scalar_function("live_revision", inputs.revision, 1)
        apsw.ext.make_virtual_module(db, "edges", edges, eponymous_only=True)
        sql = WHOLE.format(links="edges(r.id, :depends)", witnesses="edges(r.id, :evidence)")
        return set(db.execute(sql, params))


RULES = """
reach(root) :- revision(root,_).
revision(root, @live(root)).
step(X, @targets(X,depends)) :- reach(X).
reach(Y) :- step(_,Y), revision(Y,_).
revision(Y, @live(Y)) :- step(_,Y).
witness(X, @targets(X,evidence)) :- reach(X), X != root.
supported(X) :- witness(X,Y), available(Y).
available(Y) :- witness(_,Y), V = @live(Y).
gap(X,V) :- reach(X), X != root, revision(X,V), not supported(X).
#show gap/2.
"""


def rules(inputs, params):
    """Stratified negation. Consume the actual model, not the set of ground atoms."""
    import clingo

    class Context:
        def targets(self, x, predicate):
            return [clingo.String(t) for t in inputs.targets(x.string, predicate.string)]

        def live(self, x):
            value = inputs.revision(x.string)
            return [] if value is None else [clingo.String(str(value))]

    ctl = clingo.Control(["--models=0"])
    names = ["root", "depends", "evidence"]
    ctl.add("base", names, RULES)
    ctl.ground([("base", [clingo.String(params[k]) for k in names])], context=Context())
    outputs = []

    def collect(model):
        outputs.append({(a.arguments[0].string, int(a.arguments[1].string))
                        for a in model.symbols(shown=True)})

    result = ctl.solve(on_model=collect)
    if not result.exhausted or len(outputs) != 1:
        raise ValueError("expected one complete model")
    return outputs[0]


ENGINES = (sqlite, virtual, rules)


def bulk(reader, params):
    """Conservative alternative. Supply complete inputs to an opaque SQL query."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE live(id TEXT PRIMARY KEY, rev INTEGER);
            CREATE TABLE edge(src TEXT, pred TEXT, dst TEXT);
        """)
        db.executemany("INSERT INTO live VALUES (?,?)",
                       ((x, n) for x, _, n, _, payload in reader.lookup("all_current")
                        if not retired(json.loads(payload))))
        db.executemany("INSERT INTO edge VALUES (?,?,?)", reader.lookup("all_edges"))
        return set(db.execute("""
            WITH RECURSIVE reach(id) AS (
                SELECT id FROM live WHERE id = :root
                UNION
                SELECT e.dst FROM reach r JOIN edge e ON e.src = r.id
                    JOIN live l ON l.id = e.dst WHERE e.pred = :depends
            )
            SELECT r.id, l.rev FROM reach r JOIN live l ON l.id = r.id
            WHERE r.id <> :root AND NOT EXISTS (
                SELECT 1 FROM edge e JOIN live w ON w.id = e.dst
                WHERE e.src = r.id AND e.pred = :evidence
            )
        """, params))
