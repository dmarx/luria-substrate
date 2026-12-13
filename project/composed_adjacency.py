"""Project experiment for #127: union direct and derived argument adjacency.

The two plans implement the same identity reachability. Split exposes a
witness relation and its pair projection before traversal. This is not a
saved-query syntax, generic recursive maintenance plan or shared cache.
"""
from dataclasses import dataclass

from luria_substrate.kernel import AccessPath, Collection, Domain, Operator
from luria_substrate.native import _id, canonical
from luria_substrate.reachability import reachable
from luria_substrate.review_facts import current


@dataclass(frozen=True)
class ArgumentGraph:
    claim: str
    argument: str
    rests: str
    concludes: str
    rejected: str

    def __post_init__(self):
        for value in self.ids:
            _id(value)

    @property
    def ids(self):
        return (self.claim, self.argument, self.rests, self.concludes, self.rejected)


def argument_plan(spec, mode):
    if mode not in ("direct", "split"):
        raise ValueError(mode)
    version = canonical(["argument-graph-v1", mode, *spec.ids])
    collections, paths, operators = [], [], []

    def add(name, arity, reads, fn, domain=None, **indexes):
        collections.append(Collection(name, arity))
        operators.append(Operator(name, name, reads, fn, domain, version))
        paths.extend(AccessPath(path, name, cols) for path, cols in indexes.items())

    def status(key, reader):
        expected = zip(spec.ids, ("type", "type", "predicate", "predicate", "term"))
        ok = all((oid, kind) in reader.lookup("ontology_live_of", (oid,))
                 for oid, kind in expected)
        return {("ok" if ok else "blocked",)}

    add("ag_status", 1, ("ontology_live_of",), status, ag_state=())
    roots = Domain("type_members", (spec.claim,), (1,))
    arguments = Domain("type_members", (spec.argument,), (1,))

    def enabled(reader):
        return ("ok",) in reader.lookup("ag_state")

    def eligible(reader, oid, typ, *, argument=False):
        obj = current(reader, oid)
        if not obj or obj["data"]["withdrawn"] or obj["data"]["type_id"] != typ:
            return False
        return not argument or obj["data"]["standing"] != spec.rejected

    def targets(reader, oid, pred, typ):
        return {t for _, _, t in reader.lookup("outgoing", (oid, pred))
                if eligible(reader, t, typ)}

    def direct_neighbors(reader, claim):
        return targets(reader, claim, spec.rests, spec.claim)

    def expanded_neighbors(reader, claim):
        result = direct_neighbors(reader, claim)
        for arg, _, _ in reader.lookup("incoming", (spec.concludes, claim)):
            if eligible(reader, arg, spec.argument, argument=True):
                result.update(targets(reader, arg, spec.rests, spec.claim))
        return result

    if mode == "split":
        def witnesses(key, reader):
            arg, = key
            if not enabled(reader) or not eligible(reader, arg, spec.argument, argument=True):
                return set()
            conclusions = targets(reader, arg, spec.concludes, spec.claim)
            premises = targets(reader, arg, spec.rests, spec.claim)
            return {(c, arg, p) for c in conclusions for p in premises}

        add("ag_witness", 3, ("ag_state", "current_of", "outgoing"), witnesses,
            arguments, ag_by_conclusion=(0,))

        def pairs(key, reader):
            claim, = key
            if not enabled(reader):
                return set()
            # Pair identity intentionally drops witness identity. A witness
            # exchange that leaves the pair relation unchanged must not
            # invalidate downstream traversals.
            return {(claim, target) for target in direct_neighbors(reader, claim)} | {
                (c, p) for c, _, p in reader.lookup("ag_by_conclusion", key)}

        add("ag_pair", 2, ("ag_state", "current_of", "outgoing", "ag_by_conclusion"),
            pairs, roots, ag_adjacent=(0,))

        def neighbors(reader, claim):
            return {p for _, p in reader.lookup("ag_adjacent", (claim,))}

        reads = ("ag_state", "ag_adjacent")
    else:
        neighbors = expanded_neighbors
        reads = ("ag_state", "outgoing", "incoming", "current_of")

    def closure(key, reader):
        root, = key
        if not enabled(reader):
            return set()
        return {(root, node) for node in reachable(root, lambda x: neighbors(reader, x))}

    add("ag_reach", 2, reads, closure, roots, ag_reach_of=(0,))
    return dict(collections=collections, paths=paths, operators=operators)
