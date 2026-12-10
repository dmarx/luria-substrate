"""Small Nucleation-inspired workload over normalized graph facts.

This is NOT the full Luria relation/pattern compiler. Inputs must already
be normalized; callers enforce single-valued standing and type as needed.
"""
from .kernel import AccessPath, Collection, Domain, Operator, Reader, Store, Row

COLLECTIONS = (
    Collection("type", 2),
    Collection("standing", 2),
    Collection("edge", 3),
    Collection("line", 2),
    Collection("argued_from", 2),
    Collection("argument_support", 3),
    Collection("inverted_premise", 2),
    Collection("chain", 3),
)
PATHS = (
    AccessPath("type_of", "type", (0,)),
    AccessPath("instances", "type", (1,)),
    AccessPath("status", "standing", (0,)),
    AccessPath("outgoing", "edge", (0, 1)),
    AccessPath("edges_by_predicate", "edge", (1,)),
    AccessPath("lines", "line", (0,)),
    AccessPath("all_lines", "line", ()),
    AccessPath("all_argument_edges", "argued_from", ()),
    AccessPath("supports_by_pair", "argument_support", (0, 1)),
)


def is_claim(reader: Reader, entity: str) -> bool:
    return (entity, "CLAIM") in reader.lookup("type_of", (entity,))


def argument_support(key: Row, reader: Reader):
    (argument,) = key
    if (argument, "Rejected") in reader.lookup("status", key):
        return set()
    conclusions = reader.lookup("outgoing", (argument, "concludes"))
    premises = reader.lookup("outgoing", (argument, "rests_on"))
    return {
        (c, p, argument)
        for _, _, c in conclusions
        for _, _, p in premises
        if is_claim(reader, c) and is_claim(reader, p)
    }


def argued_from(key: Row, reader: Reader):
    # Distinct union across argument-owned partitions; keep witness identity
    # in the separate support collection.
    return {(c, p) for c, p, _ in argument_support(key, reader)}


def inverted_premise(key: Row, reader: Reader):
    (claim,) = key
    if (claim, "Active") not in reader.lookup("status", key):
        return set()
    return {
        (claim, p) for _, _, p in reader.lookup("outgoing", (claim, "rests_on"))
        if is_claim(reader, p) and (p, "Proposed") in reader.lookup("status", (p,))
    }


def chain(key: Row, reader: Reader):
    # Initial specialized linear-time connectivity operator. Rebuild only
    # this chain when its input keys change, not all computations.
    claims = {c for c, _ in reader.lookup("instances", ("CLAIM",))}
    edges = {(s, t) for s, _, t in reader.lookup("edges_by_predicate", ("rests_on",))}
    edges |= set(reader.lookup("all_argument_edges"))
    pairs = {(min(s, t), max(s, t)) for s, t in edges if s in claims and t in claims}
    adjacency = {}
    for a, b in pairs:
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
    lines = {}
    for entity, value in reader.lookup("all_lines"):
        lines.setdefault(entity, set()).add(value)
    result = {
        ("unbound_edge", a, b) for a, b in pairs
        if not lines.get(a, set()) & lines.get(b, set())
    }
    unseen = set(adjacency)
    while unseen:
        seed = unseen.pop()
        members = {seed}
        stack = [seed]
        while stack:
            for neighbor in adjacency[stack.pop()] & unseen:
                unseen.remove(neighbor)
                members.add(neighbor)
                stack.append(neighbor)
        root = min(members)
        result.update(("member", root, member) for member in members)
        common = set(lines.get(root, ()))
        for member in members:
            common.intersection_update(lines.get(member, ()))
            if not common:
                break
        if not common:
            result.add(("unbound_line", root, root))
    return result


ARG_DOMAIN = Domain("instances", ("ARG",), (0,))
CLAIM_DOMAIN = Domain("instances", ("CLAIM",), (0,))
ARG_READS = ("status", "outgoing", "type_of")
OPERATORS = (
    Operator("argument_support", "argument_support", ARG_READS, argument_support, ARG_DOMAIN),
    Operator("argued_from", "argued_from", ARG_READS, argued_from, ARG_DOMAIN),
    Operator("inverted_premise", "inverted_premise", ARG_READS, inverted_premise, CLAIM_DOMAIN),
    Operator("argument_chain", "chain",
             ("instances", "edges_by_predicate", "all_argument_edges", "all_lines"), chain),
)


def open_graph(filename=":memory:") -> Store:
    return Store(filename, COLLECTIONS, PATHS, OPERATORS)
