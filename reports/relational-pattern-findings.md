# Relational pattern findings (#132 / REQ-033)

Two separate experiments. The native scoped fixture consumes version 8
row bindings corresponding to each of the nine pinned Nucleation
report patterns. Each named binding has a fixed ordered identity
interface. Raw match identity is (binding, ordered identity tuple);
revision-specific matched rows and definition/binding pins are separate.
Incompatible or unavailable rule bindings are blocked, not clean.

An explicitly selected candidate policy can veto unacknowledged
matches or blocked selected rules. Default evaluation is report-only.
Consumer-local acknowledgement by (binding, first subject) suppresses
disposition, not raw rows. Stale pairs are reported separately. This
is not an implementation of native persisted acknowledgement
provenance, upstream directive syntax, baselines, expiry, or lint
severity mapping. No rule decides epistemic correctness.

Independent raw revision graph comparison in all three physical formats:
all nine patterns and discriminating wrong-standing rows, status and
edge edits, revision-only changes, exact raw matches after acknowledged
commit, candidate veto, incompatible schema, withdrawal and reopen.
The native fixture is synthetic, not a complete native import.

A separate pinned full-corpus source-side runtime compares direct
authored reference matches with the actual upstream Clingo reported
pattern evaluator (reader 6a9d8369). The latter uses interpreted held
relations and converses; disagreement is evidence to investigate, not
a reason to adjust the raw scan silently. Raw pairs, upstream pairs,
differences, unacknowledged diagnostics, acknowledgement count and stale
directives are retained. Verify all nine declared shapes against parsed
configuration. No conflation of raw matches and report dispositions.

Both runtime results pending. Broader native authoring of rule
interfaces/exception policy and native import parity remain open.
