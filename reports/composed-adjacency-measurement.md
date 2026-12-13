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
physical plan from this experiment alone. ## Observed results

[Actions run 49071063659](https://github.com/dmarx/luria-substrate/actions/runs/49071063659)
completed successfully; [raw samples and state snapshots](https://github.com/dmarx/luria-substrate/actions/runs/49071063659/artifacts/16658565399).
All paired reachability digests and independent exact row comparisons
passed after every edit. Five measured pairs per shape, excluding warmup.

Redundant witness rejection (median commit milliseconds; ratios are
median within-pair split/direct, not ratio of pooled medians):

| Shared roots | Tail depth | Direct | Split | Paired ratio | Direct/split closure partitions |
|---:|---:|---:|---:|---:|---:|
| 1 | 4 | 4.45 | 3.52 | 0.806 | 2 / 0 |
| 8 | 4 | 9.12 | 3.57 | 0.391 | 9 / 0 |
| 32 | 4 | 25.07 | 3.69 | 0.147 | 33 / 0 |
| 32 | 12 | 46.10 | 3.78 | 0.082 | 33 / 0 |

At 32 roots/depth 12, last-witness rejection was 37.34 / 25.63 ms
(direct/split), restore 58.81 / 39.10, tail extension 70.38 / 38.17,
and tail retraction 54.62 / 23.91. Those edits changed adjacency and
both plans recomputed the affected closures. The larger graph's
redundant-reject paired ratio ranged 0.079–0.085. On the smallest graph,
last rejection was essentially tied (3.93 / 3.99 ms); unrelated edits
were essentially tied at the three smaller shapes, while the largest
showed lower split latency despite no closures reevaluated. Do not
attribute that last difference to traversal work without profiling.

The evidence supports exposing separate witness, projected pair and
closure maintenance boundaries as a useful option, not making every
query use this plan. The fixed operators here partition witnesses by
argument; a native binding result currently packages rows in one
partition, so this experiment does not establish the performance of
composing saved native bindings. Setup/read/state/resource samples
are retained in the artifact; the report makes no general resource or
storage advantage claim.
