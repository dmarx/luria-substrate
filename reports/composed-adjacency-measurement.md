# Composed adjacency paired measurement (#127 / REQ-036)

Follow-up to merged #141. This experiment measures the existing opt-in
direct and split plans rather than adding a saved query syntax. Both
implement the same Nucleation-inspired argument adjacency and proper
reachability. A full independent revision-scan, cross-product and
fixed-point oracle checks exact witness/pair/closure sets after each
mutation; paired trials also compare exact identity fingerprints.

Synthetic native graphs vary shared roots (1, 8, 32) and tail depth
(4, 12). Each has two supporting arguments and a disconnected control
component. Edits: redundant witness rejection, last rejection, restore,
tail extension/retraction and unrelated status. A new process and SQLite
file per plan/round, alternating arm order, one excluded warm-up per
shape, deterministic IDs. Setup, commit, first keyed read and full read
timed separately; oracle checks and physical state inspection are outside
timed sections. Record evaluated partitions, net row changes, maintained
partition/dependency/contribution counts, closed DB bytes and process peak
RSS. Dependency counts are state snapshots, not dependency-write churn.
Report median and range of paired commit ratios, raw samples, runner
environment and plan digest. Run:
`python -m project.composed_adjacency_benchmark measure 5 results.json`.

The pilot uses default JSON storage and synthetic graphs; it does not
measure large native imports, disk cache effects in isolation, generalized
query planning, or arbitrary recursive maintenance. All claim roots are
maintained. A split plan may cost more for small or topology-heavy
workloads even when it helps witness-only edits. Do not adopt a universal
physical plan from this experiment alone. Results pending Actions.
