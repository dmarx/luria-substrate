---
number: 20
title: Storage churn and offline reclamation pilot
status: Current
slug: storage-churn
section: storage
---

# GUIDE-020: Storage churn and offline reclamation pilot

This issue [#21](https://github.com/dmarx/luria-substrate/issues/21) experiment
compares the existing same-plan copy rebuild with a physical reachability
sweep on a private SQLite backup. It also measures bounded compression and
commit tuple references independently on disposable layouts.

## What the sweep keeps

Roots are every tuple handle referenced by facts, access entries, partition
keys, tracked reads and contributions. Even a read with an empty result can
keep a key alive. The sweep checks that the actual tuple foreign-key columns
match its known roots before collecting anything. Interned tuples keep all
their atoms and the raw leaf atoms of reachable structured strings. Compact
tuples, atoms and structured leaves have their expected digests checked.
Handle identity and exact values determine reachability, so hash collisions
cannot merge roots. Symbol IDs survive.

Current formats store commit history as canonical text with semantic tuples.
The sweep leaves all commit rows intact, including deletions and previous
object heads. Captures, historical revisions and FTS state survive in the
backup. The verification compares complete decoded tables, ordered commit
rows, search text and observed capture/search behavior. The sweep runs in
one transaction. A veto, bad digest or foreign-key failure rolls it back.
Tests exercise hash collisions, rollback, corrupted roots, a dependency on
an empty result and a write after reopening the swept copy.

The pilot deletes handles only on a private scratch backup. It can reuse
physical IDs on a later write, so the prototype assumes no Store cache has
ever opened that backup. It does not publish a swept database as a
reclamation command. Same-plan [copy migration](../../docs/plan-migration.md) remains
the supported mechanism and preserves the source. The sweep retains the
existing physical indexes and dependencies, while copy rebuild reconstructs
them independently. A future live reclamation plan needs a review of active
readers, handle reuse and cache invalidation.

## Workload and reproduction

Use the six pinned Nucleation codes from the [import pilot](../../docs/native-import-pilot.md)
at `44ca87077b4f7766f425fb6334bf59cd4f77aa4b`, and the same pinned reader
`6a9d836918445dae08bdeeaad90b2daa9b8c6bb8`. The worker imports the sample,
creates a live view and captures its initial text. It applies 48 commits,
each replacing a short text suffix while alternating withdrawal and
restoration of one independent assertion. It checkpoints after each group
of 12 writes and measures cumulative WAL within the group. The final
composition, stale capture, and complete logical state are verified on
reopen, copy rebuild and the swept backup. Ten warm iterations read and
realize the edited composition in each resulting database.

The raw report includes a digest of the unchanged history and logical
tables within each run. Comparing independently generated runs normalizes
only the fresh capture-placement IDs, which are allocated by the native
capture API. Within a run the verifier compares all values and exact commit
rows without normalization.

From the substrate checkout, set `source_tree` to the pinned clean
Nucleation checkout with the pinned Luria reader installed in the active
Python environment. Run serially. Each worker has a 120-second wall limit,
2 GiB virtual memory limit and 256 MiB limit per file.

```bash
set -eu
test "$(git -C "$source_tree" rev-parse HEAD)" = 44ca87077b4f7766f425fb6334bf59cd4f77aa4b
test -z "$(git -C "$source_tree" status --porcelain)"
for order in 'json compact interned' 'compact interned json' 'interned json compact'; do
  for format in $order; do
    (ulimit -v 2097152; ulimit -f 262144
     export LURIA_INTERNED_CACHE=1
     timeout 120s python -m luria_substrate.storage_churn \
       "$source_tree" --storage "$format" --rounds 48)
  done
done > /tmp/storage-churn.jsonl
```

Require three completed rows per format and matching `source_digest` and
`comparison_digest` across the matrix before drawing comparisons.

## Separate layout experiments

The JSON worker builds a two-by-two matrix of disposable scalar-ID
layouts. One axis compresses eligible scalar values with zlib level 3.
The compressed representation is accepted only when it saves more than
eight bytes. Values can enter the codec from 128 bytes to 1 MiB inclusive.
Decoding refuses oversized, truncated or trailing data and checks digests.
The other axis stores ordered commit deltas as immutable symbol and tuple
references into the experiment's pools. Its verifier expands every row
back to canonical commit text and compares the ordered log byte for byte.
All four layouts retain exact logical tuples, dependencies and stored
FTS state. They do not implement writes or replace the live database format.

## Results

The [nine raw runs](../../docs/storage-churn-results.jsonl) used Linux 6.18.64,
Python 3.12.14 and SQLite 3.53.1 on an AMD EPYC 9V45 Cloud VM with a
four-CPU and 32 GiB cgroup allowance. All nine matched the source and
cross-run comparison digests. Each retained 51 commits. Byte-for-byte
commit parity and exact decoded state held within each copy comparison.

| Format | Baseline MiB | After churn MiB | Import s | Median edit+relation commit ms | Peak churn WAL MiB |
|---|---:|---:|---:|---:|---:|
| JSON | 13.76 | 16.21 | 0.34 | 26.41 | 16.27 |
| Compact | 3.66 | 6.21 | 0.33 | 28.00 | 8.46 |
| Interned | 2.55 | 3.71 | 0.31 | 18.83 | 8.00 |

Values are medians of three workers per format. Peak WAL is the largest
observed WAL within a worker's 12-commit checkpoint intervals. Peak process
RSS before the static experiments stayed around 282 MiB in every format
and includes reading the upstream corpus. The JSON static experiments
have a separate final RSS field in the raw results.

| Format and copy | Final MiB | Operation s | Reopen and realize ms | Warm object+text ms |
|---|---:|---:|---:|---:|
| JSON rebuild | 15.96 | 0.39 [0.38–0.40] | 0.86 | 0.11 |
| Compact rebuild | 4.50 | 0.47 [0.45–0.47] | 0.96 | 0.11 |
| Compact sweep | 4.43 | 0.33 [0.32–0.33] | 0.86 | 0.11 |
| Interned rebuild | 3.24 | 0.78 [0.77–0.80] | 1.21 | 0.07 |
| Interned sweep | 3.14 | 0.33 [0.33–0.33] | 1.28 | 0.06 |

Sweep time includes backup, sweep and VACUUM. Rebuild time includes
source replay verification and publication. Both have additional
benchmark parity checks after the timed operation. Sweep WAL before
VACUUM was about 0.50 MiB compact and 0.35 MiB interned. After VACUUM
the corresponding WALs reached about 4.94 and 3.50 MiB. Rebuild-internal
WAL was outside this comparison.

Both pooled formats grew from 4,894 to 5,855 tuple handles. The sweep
removed 288, leaving exactly the 5,567 that the rebuild produced.
Interned atoms grew from 1,815 to 2,206. The sweep removed 144 and left the
same 2,062 as the rebuild. The larger surviving pool reflects the
reachable committed history and state. A policy based on restoring
initial pool size would discard reachable data.

| Disposable scalar-ID layout | Canonical JSON log | Packed log |
|---|---:|---:|
| Raw atoms | 3.50 MiB | 2.58 MiB |
| Bounded compressed atoms | 2.81 MiB | 1.89 MiB |

Layout sizes are medians after VACUUM. Packing reduced the static
footprint by about 0.92 MiB in either compression mode. Compression
reduced it by about 0.69 MiB with either log representation. The layout
build-and-verify passes took about 0.22–0.24 seconds. These experiments
leave incremental write latency, WAL and live codec behavior unmeasured.
Keep compression and commit packing separate for future evaluation.
The benchmark leaves production defaults in place.
