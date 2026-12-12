# SQLite query pilot for maintained review views

[Issue #121](https://github.com/dmarx/luria-substrate/issues/121) asks how much
query evaluation Substrate should delegate to SQLite. **Share the evidence
check per premise when many decisions rely on it. Keep the Python evaluator
as the default for this workload.** SQLite can express both the traversal and
the absence test, but the main gain came from choosing the right unit of work.

For a synthetic evidence edit shared by all 13 decisions in the project
projection, the median kernel commit took 7.47 ms with a Python traversal per
decision. Splitting the traversal from the evidence check brought the median
to 1.63 ms with either Python or SQL. The paired split SQL / split Python ratio
was 1.06 with quartiles 0.90–1.13. For topology edits affecting all roots,
split SQL took 7.79 ms versus 6.12 ms for split Python. Costs include
dependency updates, indexing and commit. These are projection-level experiments
on one worker. They do not predict the latency of authoring a native transaction.

## What ran

The [pilot](../project/sqlite_pilot.py) installs optional kernel operators.
No new stored query syntax or required dependency was introduced.

* **Expression control.** Compile the exact version 2 ordered union of composition
  types used by QUERY-COMMITMENTS. Bind a JSON list of UUIDs to a fixed SQL
  statement. Validate the definition and parameters first. Read the binding and
  query revisions, preserve identity tie breaking and reject unsupported shapes.
  Replaying the first 109 transactions into this extended record matched the
  existing result including both definition pins and all 32 ordered members.
  This is one bounded lowering. The dynamic selector in
  [#119](https://github.com/dmarx/luria-substrate/issues/119) remains separate.
  The [reachability control](query-reachability.md) compares the worklist and
  recursive CTE for that case.
* **Review workload.** For each live instance of the configured root type,
  follow distinct direct assertions of one predicate through live endpoints.
  Exclude the root even on cycles. Return reachable IDs with their revisions
  when no live direct evidence target exists. A withdrawn schema input blocks
  existing roots. Withdrawing a root removes its partition. The kernel groups
  by premise, tracking the count and sorted IDs of **distinct affected roots**.
  Those IDs witness the count. Paths, individual assertion histories and
  judgments about evidence quality are outside this result contract.
* **Common boundary.** The benchmark uses standard-library sqlite3. Each
  evaluation has a fresh Reader and local cache. SQL works on a private
  connection with parameterized values. No record-authored SQL runs against
  the Store. The earlier [delegation probe](delegated-queries.md) also covers
  APSW virtual tables and Clingo. They are optional controls.

| Plan | Unit of invalidation |
|---|---|
| python | One root, worklist traversal and evidence checks through tracked keys |
| bulk | One partition for all roots. Copy all current objects and distinct edges into indexed scratch tables once per evaluation |
| keyed | One root, recursive UNION and NOT EXISTS over tracked JSON table functions |
| split | SQL reachability per root, then one SQL evidence check per distinct reachable premise across roots |
| split_python | Same partitions and access paths as split, with a Python worklist and existence test |

The first four-arm comparison suggested a speedup for split SQL. It changed
two factors at once. We added split_python and reran all five plans. Only the
matched five-arm run appears below. Split plans also use a narrower liveness
index during traversal. The experiment isolates backend choice within each
layout, but does not separate every layout optimization.

## Reading the measurements

[Raw JSONL](sqlite-pilot-results.jsonl) records source fingerprints, versions,
individual trials, operator counts, domain reads and EXPLAIN QUERY PLAN.
[The driver](../project/sqlite_benchmark.py) launches a fresh process and
file-backed JSON Store per trial. Each corpus has ten paired trials per plan
in two reversed, position-balanced blocks. An additional untimed pass per plan
instruments domain discovery. Each trial runs 16 commits. For one root and then
all roots, connect a fresh synthetic premise, add evidence, retract evidence,
then disconnect it. Repeat with one and all views requested after each commit.
All views are maintained eagerly. Demand order is fixed, so read fractions
describe workload size and cannot establish a lazy scheduling benefit.

* **Project.** Head 109, 1,386 current identities, 633 distinct edges, 13
  DECISION roots, 23 original decision–premise pairs using depends-on and evidence.
* **Nucleation.** [Expanded #19 sample](native-nucleation-benchmark.md), 24
  documents across 12 schemes, seven direct edges. Two ARG roots follow
  ARG/concludes and test CLAIM/grounds for a live target. One original gap.
  This is a sparse relational analogy, not a claim about upstream governance.
  The source digest and native held relations were checked against the pinned
  reader and Clingo. Synthetic edges exercise fan-out without altering either
  source journal.

The timer starts after extracting the logical inputs. Setup includes creating
the Store, loading its four input collections and computing the first results.
The timed commits change asserted-edge tuples directly. The separate native
mutation tests cover assertion support, history and rollback. Every sample
compares ordered rows, counts and witness IDs with an independent set expansion
outside the timer. The first read follows commit and the repeat follows it
immediately. Neither is a cold filesystem read.

The first table for each corpus shows median commit **milliseconds**. For
each trial take the median of insertion and retraction with both read fractions.
Then take the median and inclusive quartiles of within-pair time ratios.
**Split SQL is relative to split Python. All other ratios are relative to
single-stage Python.** One and all refer to roots sharing the synthetic premise.

The second table shows median setup, first / repeat read latency by requested
view count, process peak RSS including the fixture and verification, closed DB
size and pre-close WAL file size. File sizes are not bytes written. Evaluations
sum operator invocations over 16 edits, excluding removals. Scans / rows count
kernel domain enumeration only, excluding ordinary evaluator lookups.

### Project

| Plan | Topology, one | Topology, all | Evidence, one | Evidence, all |
|---|---:|---:|---:|---:|
| python | 2.05 | 7.26 | 1.92 | 7.47 |
| bulk | 20.98 · 10.21× [9.60–11.62] | 21.53 · 3.15× [2.76–3.23] | 20.75 · 10.61× [10.23–11.48] | 21.43 · 2.89× [2.66–3.00] |
| keyed | 2.39 · 1.20× [0.99–1.36] | 10.12 · 1.39× [1.32–1.49] | 2.29 · 1.18× [1.03–1.32] | 10.07 · 1.35× [1.20–1.47] |
| split | 2.36 · 1.14× [1.06–1.24] | 7.79 · 1.29× [1.24–1.34] | 1.12 · 1.03× [0.93–1.08] | 1.63 · 1.06× [0.90–1.13] |
| split_python | 2.00 · 0.99× [0.94–1.11] | 6.12 · 0.89× [0.78–0.91] | 1.09 · 0.54× [0.50–0.60] | 1.63 · 0.22× [0.18–0.24] |

| Plan | Setup ms | Read one µs | Read all µs | Peak MiB | DB MiB | WAL MiB | Evaluations | Scans / rows |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| python | 152 | 61 / 25 | 288 / 245 | 34.8 | 7.19 | 7.22 | 120 | 16 / 424 |
| bulk | 200 | 65 / 27 | 314 / 251 | 36.5 | 9.36 | 9.43 | 24 | 16 / 424 |
| keyed | 160 | 62 / 25 | 299 / 250 | 35.0 | 7.20 | 7.22 | 120 | 16 / 424 |
| split | 153 | 56 / 25 | 292 / 249 | 35.2 | 7.22 | 7.27 | 76 | 24 / 932 |
| split_python | 152 | 64 / 26 | 306 / 249 | 34.8 | 7.22 | 7.26 | 76 | 24 / 932 |

### Nucleation

| Plan | Topology, one | Topology, all | Evidence, one | Evidence, all |
|---|---:|---:|---:|---:|
| python | 1.01 | 1.27 | 1.10 | 1.25 |
| bulk | 20.79 · 20.62× [18.87–22.16] | 20.50 · 15.98× [15.24–17.13] | 21.06 · 19.07× [18.33–19.90] | 21.01 · 16.29× [15.91–17.31] |
| keyed | 1.35 · 1.26× [1.01–1.69] | 1.80 · 1.40× [1.19–1.57] | 1.31 · 1.23× [1.08–1.44] | 1.86 · 1.45× [1.42–1.66] |
| split | 1.36 · 1.23× [1.14–1.48] | 1.61 · 1.40× [1.18–1.44] | 1.01 · 1.32× [1.26–1.41] | 0.89 · 1.09× [0.92–1.24] |
| split_python | 0.97 · 1.01× [0.89–1.08] | 1.23 · 0.96× [0.85–1.12] | 0.72 · 0.67× [0.60–0.75] | 0.88 · 0.66× [0.57–0.77] |

| Plan | Setup ms | Read one µs | Read all µs | Peak MiB | DB MiB | WAL MiB | Evaluations | Scans / rows |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| python | 158 | 46 / 18 | 62 / 34 | 34.3 | 7.13 | 7.20 | 32 | 16 / 28 |
| bulk | 194 | 56 / 21 | 84 / 39 | 36.1 | 9.51 | 9.59 | 24 | 16 / 28 |
| keyed | 154 | 46 / 18 | 64 / 34 | 34.4 | 7.13 | 7.20 | 32 | 16 / 28 |
| split | 148 | 47 / 18 | 65 / 35 | 34.4 | 7.13 | 7.20 | 32 | 24 / 50 |
| split_python | 146 | 45 / 18 | 62 / 33 | 34.4 | 7.13 | 7.20 | 32 | 24 / 50 |

## Consequences for the architecture

* With 13 roots sharing the premise, an evidence insertion wakes one split
  evidence partition and zero traversal partitions. The single-stage keyed
  plans wake 13 roots. Split plans enumerate 932 domain rows across the
  project trace versus 424 for single-stage plans. Investigate that cost with
  #75 before generalizing the split to large or rapidly changing domains.
* SQLite's plan used the scratch edge primary key for both recursion and the
  correlated absence test. The keyed query used JSON virtual table scans.
  Bulk staging still took about 21 ms per edit even on the sparse sample.
  Compare persistent indexed logical projections before drawing conclusions
  about direct relational execution in SQLite. Those projections would
  require their own maintenance and recovery budget.
* Keep fixed SQL templates available for experiments with genuinely complicated
  joins. The measured queries do not justify exposing arbitrary SQL to authors.
  Direct SQL needs a separate design for deterministic ordering, scope,
  resource limits, compatible replay and the trust boundary. The current
  evidence favors a small worklist for subtype reachability.
* [DBSP](https://arxiv.org/abs/2203.16684) describes incremental maintenance
  of recursion, joins and grouping through changes to input streams. For these
  evidence edits, the existing kernel already avoids traversal after splitting.
  DBSP would be worth testing if topology-driven recomputation dominates on a
  larger graph. Measure state recovery, deletions and atomic visibility before
  implementing custom recursive deltas. No DBSP or Salsa comparison ran here.

## Guardrails and replay

The [tests](../tests/test_sqlite_pilot.py) exercise all five review plans on
native JSON, compact and interned records, including a validation veto and
reopen, duplicate support, cycles, diamonds, retirement, restoration,
revision-only edits and a change of witness with an unchanged answer.
They compare against current payloads independently of adjacency and membership
indexes. Compiled union tests check captures and revised bindings.

The shared publication domain helper previously accepted an unknown version
with a type seed, an empty type list, an added expansion field and an
unrecognized unversioned shape in direct calls. The authoring validator
already rejected those examples. The guard now requires a recognized bounded
shape and version independently of current results. The pilot review rows are
outside the restricted publication APIs.

The kernel manifest pins review-v1, plan name and bound IDs. The union
operator pins union-v1 and reads the native definition and binding. Change
the operator version on semantic drift, including changes to helpers. A
different plan must fail on reopen. For this research extension, replay the
original journal into a separate database with the intended plan, compare
results and historical captures and retain the source. No in-place migration
or automatic evaluator drift detection is provided. See #74.

## Reproduction

Use commit `08fdcf3dfdee8c1a99fe1d4fc83a9c37594974e2`. Run from the
checkout in an isolated environment. Set `NUCLEATION` to a clean dmarx/Nucleation
checkout at `44ca87077b4f7766f425fb6334bf59cd4f77aa4b`. The importer is only
needed for preparation. Use Linux for the peak RSS units in this report.

```sh
python -m unittest discover -s tests -p test_sqlite_pilot.py
python -m pip install "luria @ git+https://github.com/dmarx/luria.git@6a9d836918445dae08bdeeaad90b2daa9b8c6bb8"
scratch=$(mktemp -d)
python -m project.sqlite_benchmark prepare "$scratch" "$NUCLEATION" > "$scratch/run.jsonl"
python -m project.sqlite_benchmark measure "$scratch" 2 >> "$scratch/run.jsonl"
python -m project.sqlite_summary "$scratch/run.jsonl"
```

To reproduce the earlier controls, follow the pinned dependencies in
[delegated queries](delegated-queries.md) in a separate environment.
Run `python -m project.reachability_pilot verify` and
`python -m project.delegation_probe`. The latter includes the empty-read
ablation, shared-cache failure, and the 12-key versus two-key edit.
Both verification outputs matched the earlier recorded rows in this run.
