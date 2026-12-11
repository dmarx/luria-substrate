---
number: 8
title: Native Nucleation benchmark pilot
status: Current
slug: native-nucleation-benchmark
section: integration
---

# GUIDE-008: Native Nucleation benchmark pilot

Issue [#19](https://github.com/dmarx/luria-substrate/issues/19) measures the
native import plan on a bounded Nucleation sample. The benchmark uses the
same source evidence, translated fields, native assertions and FTS content
in JSON, compact and interned storage. It uses the default cache in the main
matrix and repeats the expanded tier with the interned cache disabled.

## Sample and omissions

Both nested tiers come from Nucleation
[`44ca87077b4f7766f425fb6334bf59cd4f77aa4b`](https://github.com/dmarx/Nucleation/tree/44ca87077b4f7766f425fb6334bf59cd4f77aa4b).
The benchmark records the exact codes and per-document strata in every raw
row. Deliberate selection favors contrast across schemes, size, relation
density and metadata. The tiers are unsuitable for estimating corpus averages.

| Tier | Selection | Sample range | Induced graph |
|---|---|---|---|
| Core | 8 documents across 7 schemes, including the issue [#16](https://github.com/dmarx/luria-substrate/issues/16) sample, a short CASE and the long SYNTHESIS-050 | 847–76,483 source bytes and 0–101 normalized reference rows per document | 2 direct assertions, 3 held tuples, 103 outside-sample rows |
| Expanded | 24 documents across 12 schemes. Adds short and long examples, the three issue [#18](https://github.com/dmarx/luria-substrate/issues/18) documents, and argument, claim, distinction, term and theory schemes | 847–76,483 source bytes and 0–101 normalized reference rows per document | 7 direct assertions, 13 held tuples, 161 outside-sample rows |

Observed cases include rejected and proposed standing, former codes, lists
and long metadata. Neither tier exercises explicit null metadata, invalid or
unresolved target cases, snapshot reconciliation, or ontology edits. Those
cases remain outside these measurements. The pinned reader sees 14,008
documents, of which 14,000 and 13,984 respectively stay outside the native
import. The reader traverses the source universe to classify local references.
We did not create a native full-corpus database.

## Workloads and correctness checks

- Fresh process and disposable SQLite database per measurement. Source
  reading is timed separately. Import time includes native staging, commit,
  and candidate verification. Fresh process timings may benefit from the
  operating system's file cache.
- Point reads pair an object read with body realization. The first pass
  reads all sampled documents. Warm runs repeat the first four sorted
  codes and the entire tier, with five batches per working set.
- FTS runs five queries for a common source token. The benchmark checks
  all returned composition IDs and spans against a separate scan of the
  exact imported body. Ten additional queries measure a selective token
  introduced by the churn workload.
- Churn replaces a short suffix on the longest selected document six
  times through a separate writer connection. The first two writes occur
  while the reader holds a snapshot. The checks require its old body and
  search state to stay stable, then require the new body and complete
  edited-token hit to become visible after release. One assertion is
  withdrawn and restored. Complete held tuples are compared to independent
  Clingo results after both operations.
- Automatic WAL checkpointing is disabled on the writer. The benchmark
  checkpoints after import and at the end of churn and records cumulative
  WAL sizes between those checkpoints. Reopen time includes opening the
  final database and reading the edited composition.
- Source recovery and logical digests are checked after reopen. Compare
  the initial and final logical digests across every worker in each tier.
  These cover authoritative history and maintained logical collections.
  The Clingo comparison concerns held relations. These runs make no
  claim over the full lint suite.

## Reproduce

Use Linux with Python 3.11+ and a SQLite build with FTS5. Install the pinned
reader `6a9d836918445dae08bdeeaad90b2daa9b8c6bb8` in an isolated environment.

```sh
python -m pip install 'luria @ git+https://github.com/dmarx/luria.git@6a9d836918445dae08bdeeaad90b2daa9b8c6bb8'
```

From the substrate checkout, set `source_tree` to a clean Nucleation
checkout at the pinned ref. Run serially. Each worker has a 90-second wall
limit, 2 GiB virtual memory limit and 256 MiB limit per output file. The
document sample and number of operations are fixed. The subprocess exits
on a failed check. Partial output is insufficient for comparison.

```bash
set -eu
test "$(git -C "$source_tree" rev-parse HEAD)" = 44ca87077b4f7766f425fb6334bf59cd4f77aa4b
test -z "$(git -C "$source_tree" status --porcelain)"
run() (
  ulimit -v 2097152
  ulimit -f 262144
  export LURIA_INTERNED_CACHE=$3
  timeout 90s python -m luria_substrate.nucleation_native_benchmark \
    "$source_tree" --tier "$1" --storage "$2"
)
for tier in core expanded; do
  for order in 'json compact interned' 'compact interned json' 'interned json compact'; do
    for format in $order; do
      run "$tier" "$format" 1
    done
  done
done > /tmp/native-nucleation.jsonl
for repetition in 1 2 3; do
  run expanded interned 0
done >> /tmp/native-nucleation.jsonl
```

Check the completed matrix and digest parity:

```sh
python - /tmp/native-nucleation.jsonl <<'PY'
from collections import Counter
import json
from pathlib import Path
import sys

rows = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
groups = Counter((r["tier"], r["storage"], r["reads"]["cache"] is not None) for r in rows)
expected = {(t, f, f == "interned"): 3 for t in ("core", "expanded")
            for f in ("json", "compact", "interned")}
expected["expanded", "interned", False] = 3
assert groups == expected
for tier in ("core", "expanded"):
    outputs = {(r["source_digest"], r["initial_digest"], r["final_digest"],
                json.dumps(r["held_rows"])) for r in rows if r["tier"] == tier}
    assert len(outputs) == 1, (tier, outputs)
PY
```

## Results

The [21 raw measurements](../../docs/native-nucleation-benchmark-results.jsonl) came
from an x86-64 Cloud VM on an AMD EPYC 9V45 with a four-CPU cgroup quota and
32 GiB cgroup memory limit. The workers ran on Linux 6.18.64 with Python
3.12.14, SQLite 3.53.1, Luria 2.0.0 from the pinned commit, Clingo 5.8.3, and
PyYAML 6.0.4. All seven cells have three process repetitions. Values with
brackets show the median and observed minimum–maximum. Edit and warm read
latencies first take the median of the operations in each worker.

| Tier | Storage | Import, s | All-document warm read, ms | Edit commit, ms | Initial DB, MiB | Import WAL, MiB | Churn WAL, MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| 8 | JSON | 0.63 [0.62–0.66] | 0.91 [0.89–0.95] | 41.56 [41.09–41.95] | 23.5 | 23.6 | 8.44 |
| 8 | Compact | 0.63 [0.63–0.64] | 0.93 [0.92–1.03] | 44.86 [44.76–45.33] | 6.3 | 6.3 | 5.02 |
| 8 | Interned | 0.57 [0.57–0.59] | 0.51 [0.50–0.69] | 27.89 [27.29–28.12] | 4.4 | 4.4 | 4.89 |
| 24 | JSON | 1.34 [1.32–1.44] | 2.96 [2.96–3.00] | 77.85 [77.61–78.47] | 49.2 | 49.5 | 8.77 |
| 24 | Compact | 1.39 [1.38–1.41] | 3.04 [3.03–3.04] | 85.15 [84.50–85.56] | 13.1 | 13.1 | 5.14 |
| 24 | Interned | 1.29 [1.27–1.32] | 1.70 [1.66–1.71] | 49.68 [47.36–49.74] | 9.0 | 9.0 | 4.93 |
| 24 | Interned, cache off | 2.08 [2.04–2.16] | 5.16 [5.02–5.23] | 106.62 [103.11–112.18] | 9.0 | 9.0 | 4.94 |

| Expanded tier | Four-document warm read, ms | Common-token FTS, ms | Selective FTS, ms | Reopen and realize, ms |
|---|---:|---:|---:|---:|
| JSON | 0.32 [0.32–0.33] | 14.13 [13.98–14.42] | 0.29 [0.28–0.30] | 1.25 [1.21–1.34] |
| Compact | 0.34 [0.32–0.34] | 14.48 [14.10–14.49] | 0.30 [0.30–0.30] | 1.48 [1.42–1.89] |
| Interned | 0.19 [0.19–0.21] | 13.02 [12.51–13.11] | 0.26 [0.25–0.27] | 1.74 [1.72–1.84] |
| Interned, cache off | 0.60 [0.59–0.61] | 16.86 [16.47–17.46] | 0.33 [0.33–0.35] | 1.71 [1.65–1.73] |

The raw rows agree on the source, initial logical and final logical digests
for each tier. The pinned import compared 211 and 526 normalized field rows,
and the common-token FTS check matched all 598 and 2,502 spans respectively.
Each edit evaluated 26 native operator partitions, including zero held
partitions. The assertion withdrawal and restoration still matched Clingo.
The source-reading stage took 3.34–4.13 seconds and process peak RSS stayed
around 282–283 MiB across the matrix. Peak RSS includes source reading and
cannot isolate the memory cost of individual storage formats.

Interned storage reduced the expanded checkpointed database by about 82%
relative to JSON. The six edits and two assertion operations grew the main
file by about 0.72 MiB in JSON, 0.91 MiB in compact and 0.77 MiB in interned
storage. Each pooled run added 94 tuple rows and each interned run added 50
atom rows. The expanded read workload occupied about 0.56 MiB of the 8 MiB
decoded cache and 0.03 MiB of the 4 MiB token cache. Both working sets fit
comfortably. The benchmark gives evidence for the cache in that regime,
while leaving eviction pressure, longer churn, corpus-scale maintenance and
independent writer contention for subsequent work. JSON remains the default.
