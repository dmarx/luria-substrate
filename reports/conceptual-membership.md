# Existing query language suffices for conceptual commitment membership

Owner challenged the necessity of the proposed ad hoc library API. Inspection
of v5 confirms that an exact root selector and a reachable selector can be
combined, and candidate_types exposes the selected structural partitions.
The project query in transaction 113 intentionally excludes the root.
For effective membership, revise its types to
["root", ["reachable","root","p","incoming","transitive"]].
Direct and derived-only selections use the corresponding single selector.
No library changes are necessary for the composition population of interest.
The fixture exercises existing native transactions and saved queries, with
overlapping parents, removal of last support and cycles. The previous API
proposal is withdrawn: generalized nontext identity results are a separate
capability without demonstrated demand here. No journal entry in this
branch; the project query revision belongs with the pending onboarding
ontology changes, which also revise the commitment hierarchy and tests.
Metatype governance remains deferred.