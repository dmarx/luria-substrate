"""Read-only conceptual membership over explicitly selected subsumption edges.

No inherited contracts, standing, or new structural assignments. The supplied
predicate must denote narrower-to-broader conceptual subsumption in the
caller's ontology. All reads use the supplied record/Reader.
"""
from .native import InvalidMutation, _id
from .query_expression import _reachable_types


def conceptual_membership(reader, root, predicate):
    """Return exact live direct and derived member identities.

    Use a coherent snapshot for ad hoc reads, or a tracked Reader inside
    an operator. Unavailable roots/predicates are errors, not empty sets.
    Multiple paths collapse to sets; cycles terminate. No path witnesses
    or general implication over arbitrary relationship predicates.
    """
    root, predicate = _id(root), _id(predicate)
    for oid, kind in ((root, "type"), (predicate, "predicate")):
        if (oid, kind) not in reader.lookup("ontology_live_of", (oid,)):
            raise InvalidMutation(f"unavailable {kind}: {oid}")
    descendants = _reachable_types(reader, root, predicate, "incoming", "transitive")
    partitions = {typ: sorted(member for _, member in reader.lookup("type_members", (typ,)))
                  for typ in sorted(descendants | {root})}
    direct = set(partitions[root])
    effective = set().union(*map(set, partitions.values()))
    return {"root": root, "predicate": predicate, "subsumed_types": sorted(descendants),
            "direct_members": sorted(direct), "derived_members": sorted(effective-direct),
            "effective_members": sorted(effective), "members_by_type": partitions}
