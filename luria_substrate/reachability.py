"""Finite set reachability over a caller-supplied adjacency function.

Adapted from the worklist measured in project/query_reachability.py (OBS-051,
#122). The caller owns the graph semantics and access tracking. No cache or
database access is hidden here; do not share evaluated answers between kernel
partitions without accounting for each consumer's reads.
"""


def reachable(root, neighbors, *, transitive=True):
    """Return proper reachable identities, excluding root even on a cycle.

    A direct walk expands only root. A transitive walk expands each visited
    identity once. Empty adjacency is observable through the supplied callback.
    """
    if not transitive:
        return set(neighbors(root)) - {root}
    seen = {root}
    pending = [root]
    while pending:
        for target in neighbors(pending.pop()):
            if target not in seen:
                seen.add(target)
                pending.append(target)
    return seen - {root}
