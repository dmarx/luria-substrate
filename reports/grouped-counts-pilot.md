# Grouped native binding counts (#130 / REQ-030)

The next reusable consumer is a typed grouped aggregate over existing row
bindings. This is an opt-in DAG, not another saved-query version. It uses
merged v7 definitions and is independent of #146/#147's draft changes.

The group universe is an explicit named identity-column relation, not the
set of keys that happen to occur in contributor rows. Every selected group
has a count, including zero. An absent group has no row. All source schemas
are checked before extracting rows, even if empty. Missing or incompatible
inputs block the whole result. Contributor sources may have different
declared member types, but must have the declared group type. A source may
retain intermediate witnesses; the count projects just (group, member)
identity and takes the distinct union of contributions, not number of
witness rows or revisions. Restrict output to the explicit group universe.

The result exposes identity and integer columns with stable identity
ordering, exact query/binding revisions, original witness row revision
references, and the contributing member identities. Provenance changes
can change the explanation without changing the count. Projected identity
membership and the group domain are maintained separately so unchanged
counts need not be recomputed. The read API returns a coherent snapshot.

The source-pinned 16-document Nucleation argument fixture provides
independent pairs and triples. Count distinct argument and undercutter
identities per claim; the same argument in an outline row and two undercut
triples counts once. This is a new bounded consumer of the fixture, not a
claim that Nucleation publishes that combined count. Test independently
against both pinned expected tuples and the raw current revision graph,
including mixed member types, zero group, first/last support, redundant
assertion, provenance-only edit, incompatible interface, reorder,
rollback/reopen, group withdrawal and blocked universe across all three
storage formats.

This is not arbitrary scalar projection, vocabulary enumeration, general
group-by expressions, summation, rank or a native compositional query
definition. The grouping boundary can later consume a vocabulary-derived
domain without manufacturing empty groups from contributing rows. Source
normalization overlaps with #146 and should be factored when the interface
is settled. No latency or full REQ-030 satisfaction claim. Results pending
Actions.
