# Ranked native bindings (#131)

A bounded project-owned DAG consumes existing native identity-row
bindings. Selection and sort policy are distinct. Typed scalar
projection, full ordered result and top-k are separate stages.
Each scope declares a binding, identity column, expected structural
type and limit. Missing or incompatible source or sort field blocks
even an empty selection. The input manifest remains revision-addressed.

Key configuration explicitly selects an authored field or code,
declares its comparison domain, missing/wrong-shape fallback,
direction and (for an enum) the ordinal list. The Nucleation backlog
uses numeric priority ascending, fallback 50, urgency high/medium/low
then fallback ordinal 3, code ascending. Jinja's number test includes
bool; the compatibility fixture requests number-or-bool explicitly,
not an implicit native numeric coercion. Exact identities break any
remaining ties. No global priority policy. No implicit ordering of
vocabulary terms. Missing and explicit null remain distinct in the
authored material, even if the selected fallback maps both to the
same sort key.

Tests use the independent source-scan rank_backlog oracle from #125
on a synthetic mutation fixture, with all-open and agent-delegable
native selections. Compare every row, key, position, top-k and exact
identity revision across formats, ties, missing/wrong-shape values,
membership and key edits, crossing/noncrossing top-k, veto/reopen,
schema withdrawal and incompatible plan. This is not another claim
of complete pinned corpus native parity; the original source
comparison verified the pinned published global agent top 15.

## Native composition direction

The experiments #146 and #148 show a shared boundary: declared named
typed input interface, source revision provenance, identity projection,
maintained relation, consumer. A fixed kernel DAG cannot let an operator
read its own output merely because an authored dependency graph is
acyclic at a particular head. Authoring arbitrary live graph topology
should not require rewriting a physical database plan. First consider
a finite acyclic composition expression evaluated per binding over
base native query results, with explicit typed intermediate relations
and whole-expression tracked reads; separately assess named reusable
stages and cross-binding sharing. Another option is bounded explicit
strata in the kernel, at the cost of a declared composition-depth
boundary. Compare actual workload requirements before choosing.
Reject cycles/unavailable dependencies explicitly and distinguish
semantic definition revision, interface compatibility and physical
plan identity. Preserve row provenance independently of identity or
scalar projection. No arbitrary recursive engine or implicit scope
relaxation. Do not bake per-view sorting into renderers.

This contribution tests ordering only. Native authored composition,
general scalar projections, historical capture and the reliance-count
ranking workload still require work. Results pending Actions.
