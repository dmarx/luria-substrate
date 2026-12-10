"""Incremental realization of Luria's held, pattern and invariant relations.

Luria remains authoritative for fact extraction and pattern parsing. The
optional integration uses its own Clingo programs as a reference, not a
second handwritten approximation. This module does not implement full lint.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Iterable

from .kernel import AccessPath, Collection, Domain, Fact, IncompatiblePlan, Operator, Reader, Row, Store

# The precise input vocabulary consumed by these operators. Other Luria fact
# families are intentionally outside this projection.
ARITIES = {
    "doc": 2, "status": 2, "value": 4, "ref_value": 3,
    "ref_target": 3, "ref_converse": 3, "ref_invariant": 3,
    "holds": 3, "chain": 2, "chain_relation": 3,
    "chain_sibling": 2, "chain_invariant": 2,
}
COLLECTIONS = tuple(Collection(n, a) for n, a in ARITIES.items()) + (
    Collection("reads", 4),
    Collection("held", 4),
    Collection("matches", 2),  # name, encoded tuple of positional bindings
    Collection("relation_finding", 4),
    Collection("chain_result", 4),  # kind, chain, first, last
)

PATHS = (
    AccessPath("docs", "doc", ()),
    AccessPath("doc_type", "doc", (0,)),
    AccessPath("instances", "doc", (1,)),
    AccessPath("status_of", "status", (0,)),
    AccessPath("value_of", "value", (0, 1)),
    AccessPath("refs_of", "ref_value", (0,)),
    AccessPath("targets_of", "ref_target", (0, 1)),
    AccessPath("scheme_targets", "ref_target", (0,)),
    AccessPath("converses_of", "ref_converse", (0,)),
    AccessPath("reads_out", "reads", (0, 2)),
    AccessPath("reads_in", "reads", (3,)),
    AccessPath("held_out", "held", (0, 1, 2)),
    AccessPath("held_in", "held", (0, 1, 3)),
    AccessPath("held_field", "held", (0, 1)),
    AccessPath("holds_of", "holds", (0, 1)),
    AccessPath("relation_invariants", "ref_invariant", ()),
    AccessPath("relation_invariant", "ref_invariant", (0, 1)),
    AccessPath("chains", "chain", ()),
    AccessPath("chain_invariants", "chain_invariant", (0,)),
    AccessPath("chain_relations", "chain_relation", (0,)),
    AccessPath("chain_siblings", "chain_sibling", (0,)),
    AccessPath("matches_named", "matches", (0,)),
)
DOC_DOMAIN = Domain("docs", (), (0, 1))


def direct_reads(key: Row, r: Reader) -> set[Row]:
    code, scheme = key
    result = set()
    for _, field, target in r.lookup("refs_of", (code,)):
        permitted = {t for _, _, t in r.lookup("targets_of", (scheme, field))}
        # Exactly relations.lp: '*' is not treated as a wildcard here.
        if permitted & {t for _, t in r.lookup("doc_type", (target,))}:
            result.add((scheme, field, code, target))
    return result


def effective(key: Row, r: Reader) -> set[Row]:
    code, scheme = key
    result = set(r.lookup("reads_out", (scheme, code)))
    converse = {}
    for _, field, back in r.lookup("converses_of", (scheme,)):
        converse.setdefault(back, set()).add(field)
    targets = {(f, t) for _, f, t in r.lookup("scheme_targets", (scheme,))}
    if converse:
        for far, back, source, _ in r.lookup("reads_in", (code,)):
            for field in converse.get(back, ()):
                if (field, far) in targets:
                    result.add((scheme, field, code, source))
    return result


def values(r: Reader, code, field):
    if field == "status":
        return {v for _, v in r.lookup("status_of", (code,))}
    return {v for _, _, _, v in r.lookup("value_of", (code, field))}


def node_matches(r: Reader, node, code) -> bool:
    if (code, node.label) not in r.lookup("doc_type", (code,)):
        return False
    for field, value in node.props:
        if value not in values(r, code, field):
            return False
    if node.test:
        field, op, allowed = node.test
        actual = values(r, code, field)
        if op == "in":
            return bool(actual.intersection(allowed))
        if op not in ("<>", "not in"):
            raise ValueError(f"unsupported comparison {op}")
        return bool(actual) and not actual.intersection(allowed)
    return True


def hop_targets(r: Reader, path, i, start):
    hop = path.hops[i]
    scheme = path.near(i).label
    def step(code):
        for field in hop.fields:
            if hop.right:
                yield from (t for _, _, _, t in r.lookup("held_out", (scheme, field, code)))
            else:
                yield from (s for _, _, s, _ in r.lookup("held_in", (scheme, field, code)))
    if not hop.variable:
        return set(step(start))
    # Luria's variable hops are walks, not simple paths. Saturate the
    # length at low for unbounded walks, just as the Clingo lowering does.
    cap = hop.high if hop.high is not None else hop.low
    pending = [(start, 0)]
    seen = {(start, 0)}
    result = set()
    while pending:
        code, length = pending.pop()
        if length >= hop.low:
            result.add(code)
        if hop.high is not None and length == cap:
            continue
        next_length = min(length + 1, cap)
        for target in step(code):
            state = (target, next_length)
            if state not in seen:
                seen.add(state)
                pending.append(state)
    return result


def walk(r: Reader, path, bindings=None, first=None):
    """Enumerate positional matches with shared/repeated variables respected."""
    bindings = {} if bindings is None else dict(bindings)
    first_node = path.nodes[0]
    if first is not None:
        starts = (first,)
    elif first_node.var and first_node.var in bindings:
        starts = (bindings[first_node.var],)
    else:
        starts = (c for c, _ in r.lookup("instances", (first_node.label,)))

    def extend(i, code, bound, row):
        node = path.nodes[i]
        if node.var and node.var in bound and bound[node.var] != code:
            return
        if not node_matches(r, node, code):
            return
        if node.var and node.var not in bound:
            bound = {**bound, node.var: code}
        row = (*row, code)
        if i == len(path.hops):
            yield row, bound
            return
        for target in hop_targets(r, path, i, code):
            yield from extend(i + 1, target, bound, row)

    for code in starts:
        yield from extend(0, code, bindings, ())


def pattern_operator(patterns):
    by_label = {}
    for name, pattern in patterns.items():
        if name != pattern.name:
            raise ValueError("pattern name mismatch")
        by_label.setdefault(pattern.first.label, []).append(pattern)

    def evaluate(key, r):
        code, scheme = key
        result = set()
        for pattern in by_label.get(scheme, ()):
            for row, bound in walk(r, pattern.path, first=code):
                if any(next(walk(r, neg, bound), None) is not None
                       for neg in pattern.negations):
                    continue
                result.add((pattern.name, json.dumps(row, ensure_ascii=True, separators=(",", ":"))))
        return result

    # Changing parsed pattern definitions changes the persisted plan.
    # The caller must create a fresh database rather than reuse old results.
    version = hashlib.sha256(repr(sorted(patterns.items())).encode()).hexdigest()
    return Operator("patterns", "matches",
                    ("doc_type", "instances", "status_of", "value_of", "held_out", "held_in"),
                    evaluate, DOC_DOMAIN, version="1:" + version)


def relation_findings(key, r):
    scheme, field = key
    invariants = {i for _, _, i in r.lookup("relation_invariant", key)}
    pairs = {tuple(sorted((s, t))) for _, _, s, t in r.lookup("held_field", key)}
    return {(scheme, field, a, b) for a, b in pairs
            if not any(shared(r, a, b, i) for i in invariants)}


def held_values(r, code, field):
    return {v for _, _, v in r.lookup("holds_of", (code, field))}


def shared(r, a, b, field):
    return bool(held_values(r, a, field) & held_values(r, b, field))


def chain_results(key, r):
    name, scheme = key
    invariants = {i for _, i in r.lookup("chain_invariants", (name,))}
    if not invariants:
        return set()
    fields = {f for _, f, _ in r.lookup("chain_relations", (name,))}
    fields |= {f for _, f in r.lookup("chain_siblings", (name,))}
    members = {c for c, _ in r.lookup("instances", (scheme,))}
    pairs = set()
    for field in fields:
        edges = {(s, t) for _, _, s, t in r.lookup("held_field", (scheme, field))}
        for _, encoded in r.lookup("matches_named", (field,)):
            row = json.loads(encoded)
            if len(row) > 1:
                edges.add((row[0], row[-1]))
        pairs.update(tuple(sorted((s, t))) for s, t in edges if s in members and t in members)
    adj = {}
    for a, b in pairs:
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)
    # Cache field values within the evaluation; Reader still records each
    # distinct access, including absence.
    val = {(code, i): held_values(r, code, i) for code in adj for i in invariants}
    out = {("unbound_edge", name, a, b) for a, b in pairs
           if not any(val[a, i] & val[b, i] for i in invariants)}
    unseen = set(adj)
    while unseen:
        seed = unseen.pop()
        component = {seed}
        stack = [seed]
        while stack:
            for neighbor in adj[stack.pop()] & unseen:
                unseen.remove(neighbor)
                component.add(neighbor)
                stack.append(neighbor)
        root = min(component)
        out.update(("member", name, root, c) for c in component)
        if not any(set.intersection(*(val[c, i] for c in component)) for i in invariants):
            out.add(("unbound_line", name, root, root))
    return out


def open_record(filename, patterns) -> Store:
    operators = (
        Operator("direct", "reads", ("refs_of", "targets_of", "doc_type"),
                 direct_reads, DOC_DOMAIN),
        Operator("effective", "held", ("reads_out", "reads_in", "converses_of", "scheme_targets"),
                 effective, DOC_DOMAIN),
        pattern_operator(patterns),
        Operator("relation_invariants", "relation_finding",
                 ("relation_invariant", "held_field", "holds_of"), relation_findings,
                 Domain("relation_invariants", (), (0, 1))),
        Operator("chain_invariants", "chain_result",
                 ("chain_invariants", "chain_relations", "chain_siblings",
                  "instances", "held_field", "matches_named", "holds_of"),
                 chain_results, Domain("chains", (), (0, 1))),
    )
    return Store(filename, COLLECTIONS, PATHS, operators)


@dataclass(frozen=True)
class Snapshot:
    facts: frozenset[Fact]
    patterns: dict


def project(facts: Iterable) -> frozenset[Fact]:
    """Project upstream Fact objects. Reject malformed supported facts."""
    result = set()
    for f in facts:
        if f.predicate in ARITIES:
            row = tuple(f.args)
            if len(row) != ARITIES[f.predicate] or any(type(v) not in (int, str) for v in row):
                raise ValueError(f"invalid Luria fact: {f!r}")
            result.add((f.predicate, row))
    return frozenset(result)


def read_project(root: Path) -> Snapshot:
    from luria.config import rooted
    from luria.facts import facts
    from luria.pattern_rules import needs_values

    with rooted(Path(root)):
        from luria.config import current
        cfg = current()
        patterns = {name: p.parsed for name, p in cfg.patterns.items()}
        families = {"schema", "documents"}
        if needs_values(patterns):
            families.add("values")
        return Snapshot(project(facts(cfg, families=families)), patterns)


def sync(db: Store, snapshot: Snapshot, *, actor: str, reason: str, compare=False):
    """Reconcile a complete upstream fact snapshot in one transaction.

    Ingestion still scans the source corpus; incremental maintenance begins
    at the normalized fact boundary. Use an isolated, unchanged checkout.
    """
    plan = next((op for op in db.operators if op.name == "patterns"), None)
    if plan is None or plan.version != pattern_operator(snapshot.patterns).version:
        raise IncompatiblePlan("pattern definitions changed; open a new database")
    head = db.head
    # A concurrent commit would invalidate this read; apply checks the head
    # under the write lock. No history replay is needed for the current view.
    old = frozenset((name, row) for name in ARITIES for row in db.facts(name))
    validator = None
    if compare:
        expected = reference(snapshot)
        def validator(candidate):
            assert_equivalent(candidate, expected, snapshot.patterns)
    return db.apply(added=snapshot.facts - old, removed=old - snapshot.facts,
                    actor=actor, reason=reason, expected_head=head, validate=validator)


def reference(snapshot: Snapshot) -> dict[str, set[Row]]:
    """Evaluate the actual upstream rules and parser's Clingo lowering."""
    from luria.facts import Fact as UpstreamFact
    from luria.logic import solve, rules
    from luria.pattern_rules import program

    result = solve([rules("relations"), rules("invariants"),
                    program(snapshot.patterns, nodes=True, rows=True)],
                   [UpstreamFact(c, r) for c, r in snapshot.facts])
    # Normalize full positional matches without relying on Clingo's tuple
    # string formatting. Other shown predicates retain their exact tuples.
    groups = {}
    for name, match, i, code in result.get("pattern_node", ()):
        groups.setdefault((name, match), {})[i] = code
    normalized = {(name, tuple(nodes[i] for i in sorted(nodes)))
                  for (name, _), nodes in groups.items()}
    result["matches"] = normalized
    return result


def results(db: Store, patterns: dict) -> dict[str, set]:
    matches = {(name, tuple(json.loads(encoded))) for name, encoded in db.facts("matches")}
    edge, via, rows, nodes = set(), set(), set(), set()
    # Compare rows and nodes using the upstream solver's exact match-key
    # encoding. These are query results, not persisted kernel scalar types.
    import clingo
    for name, match in matches:
        pattern = patterns[name]
        match_key = str(clingo.Function("", [clingo.String(v) for v in match]))
        for i, (node, code) in enumerate(zip(pattern.path.nodes, match)):
            nodes.add((name, match_key, i, code))
            if node.var:
                rows.add((name, match_key, node.var, code))
        if len(match) > 1:
            edge.add((name, match[0], match[-1]))
            shown = {pattern.first.var, pattern.last.var}
            for i, node in enumerate(pattern.path.nodes[1:-1], start=1):
                if node.var and node.var not in shown:
                    shown.add(node.var)
                    via.add((name, match[0], match[-1], node.var, match[i]))
    chain = db.facts("chain_result")
    return {
        "held": set(db.facts("held")),
        "matches": matches,
        "pattern_edge": edge, "pattern_via": via, "pattern_row": rows, "pattern_node": nodes,
        "unbound_relation": set(db.facts("relation_finding")),
        "member": {(n, a, b) for kind, n, a, b in chain if kind == "member"},
        "unbound_edge": {(n, a, b) for kind, n, a, b in chain if kind == "unbound_edge"},
        "unbound_line": {(n, a) for kind, n, a, _ in chain if kind == "unbound_line"},
    }


class ParityError(RuntimeError):
    pass


def assert_equivalent(db: Store, expected: dict, patterns: dict):
    actual = results(db, patterns)
    differences = []
    for name, rows in actual.items():
        wanted = expected.get(name, set())
        if rows != wanted:
            missing, extra = wanted - rows, rows - wanted
            differences.append(f"{name}: missing {len(missing)}, extra {len(extra)}; "
                               f"examples missing={sorted(missing, key=repr)[:3]!r} "
                               f"extra={sorted(extra, key=repr)[:3]!r}")
    if differences:
        raise ParityError("\n".join(differences))
