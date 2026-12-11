---
number: 13
title: Read-path profiling and optimization
status: Current
slug: read-path
section: storage
---

# GUIDE-013: Read-path profiling and optimization

PR 14 measured ~2x point-read cost for interned storage versus compact.
The read_profile module separates repeated wall-clock timing, SQL statement
counts, and cProfile function measurements. Run it in a fresh process:

    python -m luria_substrate.read_profile --storage interned \
      --workload synthetic --documents 512 --output read.json

It builds a disposable record, then repeatedly reads and realizes every
coded composition and runs 20 FTS queries. Three wall runs precede the
SQL trace and cProfile passes; neither tracing nor profiling is included
in the wall runs. The profile is warm, not a disk cold-cache experiment.
Counts describe statements on one connection; they are not device reads.
The dedicated CI workflow includes compact, interned, and an ablation
(LURIA_INTERNED_CACHE=0), which disables only the new optimization and
retains the previously implemented small transaction caches and batched
atom decoding. The runtime workflow continues to measure mutation, file
size, WAL and RSS on the existing workloads.

## Cache correctness

No query result or negative lookup is cached. The access and fact tables
are always consulted. Only positive immutable physical handles and
decoded tuple values are reused. An outer read scope can cover one
Store lookup/fact scan or an entire native snapshot. Between read scopes
the committed cache checks SQLite's connection total_changes and
data_version; a changed epoch clears it. Nested native reads reuse the
outer scope. Direct caller-owned SQL transactions do not populate the
committed cache. The native snapshot contract prohibits writes inside
a snapshot; arbitrary SQL mutations to internal physical tables are not
a supported concurrent operation. Native writers are append-only with
respect to pools. An external commit cannot change a previously committed
handle's meaning. Reopening/migration starts with empty caches.

During apply, independent transaction-local caches of decoded tuples,
logical tuple handles and scalar handles (including large structured
values) avoid repeated encoding and reconstruction. They are discarded
on both commit and rollback, so a rolled-back allocation cannot leak a
handle into later reads. The old small atom caches remain. The optimized
token path validates exact string/integer types before consulting Python
equality; surrogate-pair normalization remains in the scalar codec.

The two committed caches have approximate accounted budgets of 4 MiB
(keys/handles) and 8 MiB (decoded tuples). New transaction-local caches
have 4 MiB, 8 MiB and 4 MiB budgets respectively. Entries larger than a
budget are not retained. Weights use Python object sizes plus per-entry
overhead, not measured allocator RSS. These are per-connection budgets;
they do not bound memory required for query results or transaction inputs.
No persistent cache state or on-disk format change. Only interned uses
the new caching policy. JSON remains default.

Tests cover repeated reads with SQL tracing, exact logical equivalence
with optimization disabled, snapshot isolation under another native
writer, absence becoming presence, candidate veto, manually rolled-back
handle reuse, corruption after a cached read, type validation, and
bounded eviction.

## Measured results

[Baseline profile](https://github.com/dmarx/luria-substrate/actions/runs/48660836443/artifacts/16463285232) ·
[Cache ablation](https://github.com/dmarx/luria-substrate/actions/runs/48661300056/artifacts/16461124748) ·
[Operational benchmark](https://github.com/dmarx/luria-substrate/actions/runs/48661190580/artifacts/16462399607).

Baseline profiling found atom lookup and reconstruction among the
dominant interned costs. The following table uses the median of three
wall runs within the cache-ablation job (native self-record head 6).

| Workload/operation | Compact | Interned, cache disabled | Interned, optimized |
|---|---:|---:|---:|
| Self-record point/realize pass | 10.78 ms | 24.67 ms | 8.51 ms |
| Self-record 20 searches | 1.74 ms | 3.49 ms | 1.38 ms |
| Synthetic 512 point/realize pass | 198.38 ms | 435.53 ms | 143.52 ms |
| Synthetic 512 20 searches | 665.33 ms | 881.78 ms | 574.18 ms |
| Synthetic 512 warm atom selects, point pass | 0 | 30,920 | 0 |
| Synthetic 512 warm tuple-pool selects, point pass | 10,320 | 10,320 | 0 |
| Synthetic 512 peak RSS (KiB) | 58,768 | 63,728 | 74,516 |

The optimized warm trace still issued 12,880 other SELECTs and 5,120
data_version statements for the point workload, in addition to snapshot
transaction control. Zero atom selects is evidence of reuse under this
working set, not a guarantee for arbitrary larger working sets. Accounted
committed cache occupancy was 7,436,583 bytes on synthetic 512.

A separate operational run on the identical implementation (before the
test-only correction for one mutation per identity) measured:

| Synthetic 512 metric | Compact | Interned, optimized |
|---|---:|---:|
| Cold commit | 3.458 s | 3.522 s |
| Median local edit | 169.9 ms | 109.6 ms |
| Repeated point/realize | 332.3 ms | 271.3 ms |
| 20 searches | 915.3 ms | 737.8 ms |
| Vacuumed bytes | 28,622,848 | 20,418,560 |
| Peak RSS (KiB) | 58,684 | 75,424 |

These are single-run operational observations, not the same measurements
as the three-pass warm ablation. The two committed caches may remain in
memory while apply uses its independent transaction caches. The weights
are approximate; total RSS includes SQLite, Python, source data and query
outputs. Repeated external writes invalidate the committed cache, and
large workloads may exceed its working set. Benchmark those regimes
before changing defaults. The implementation has no Nucleation-scale
native benchmark, online pool reclamation, compression or packed history.
OBS-009 records the results; ADR-010 is still Proposed.
