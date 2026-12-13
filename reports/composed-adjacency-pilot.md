# Composed adjacency pilot (#127)

Motivation: REQ-027/028/035/036, OBS-051–053, and the pinned Nucleation
argument chain in luria.yaml (rests_on union argued_from).
This project-only pilot is independent of draft #137's saved-query format.
It tests whether the existing kernel can maintain an addressable derived
adjacency stage and reuse it across traversal partitions. It is not a
new native expression contract or an assessment.

## Fixed logical scope

Eligible CLAIM and ARG are nonwithdrawn exact-type identities; ARG must
not have the designated Rejected standing. The witness relation is
(conclusion, argument, premise), from asserted concludes and rests_on
edges. The projected pair relation is the distinct union of direct
CLAIM rests_on CLAIM and projected derived witnesses. Proper reachability
excludes the root even on a cycle. Missing type/predicate/term inputs block
the plan rather than assert empty reachability. This is the argument
chain adjacency slice, not the full dialectic materialization, path proof,
or line-invariant policy.

Two plans: direct recomputes keyed joins inside each tracked root walk;
split maintains witness partitions by argument, projected adjacency by
claim, and root closures from adjacency lookups. A changed witness set
need not invalidate a closure if the distinct pair set is unchanged.
Both use Python and existing Reader contracts, no hidden shared cache.

## Verification

Compare complete reachability to a separate raw-revision cross-product
and fixed-point oracle in all three physical formats. In split, also
compare complete witnesses and pair tuples. Test shared roots, cycles,
duplicate support across distinct arguments, rejection of one and then
last witness, asserted/derived alternative support, empty adjacency,
withdraw/restore and schema blocking, veto, reopen and plan mismatch.
A discriminating assertion: one rejected witness with another surviving
must reevaluate at least six roots in direct, zero closure partitions
in split, and exactly one witness partition in split. This compares
evaluated partition counts, not runtime or end-to-end resource savings.
A later measured experiment should vary sharing and topology and measure
commit latency, dependency churn and extra maintained state before
choosing a native compilation strategy.

Results pending Actions. No changes to native query definitions, storage
or journal; no claim that REQ-028 has been satisfied.
