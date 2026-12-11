---
number: 1
title: Opt-in compact Store
status: Current
slug: compact-store
section: storage
---

# GUIDE-001: Opt-in compact Store

The first operational physical-format pilot implements whole-tuple and key
indirection, not the later scalar or history compression experiments.
Existing databases and default authoring still use JSON storage.

    from luria_substrate import RealizationRecord
    with RealizationRecord("compact.db", storage="compact") as record:
        tx = record.transaction(actor="editor", reason="introduce material")
        f = tx.fragment("Text.")
        tx.commit()

Supply storage="compact" on reopen. All four built-in native plans and the
generic Store constructor accept this option. Journal also accepts it.
The native importer accepts --storage compact.

    python -m luria_substrate.migration source.db target.db \
        --target realization --storage compact
    python -m luria_substrate.storage_probe target.db --profile-only

Migration accepts either format as input, preserves original commit rows
and authoritative facts, and reconstructs the selected format's complete
derived state and FTS. Omit --storage to preserve source format. A separate
file can also be rebuilt back to JSON. Plan downgrades remain unsupported.

## Physical contract

The logical evaluator manifest is unchanged, but the metadata includes
a distinct physical format and a compact-rows-v1 guard in the old plan
slot, so old readers reject rather than interpret integer handles as
JSON. The actual evaluator manifest is stored separately. Opening with
the wrong physical format or a different plan fails before schema creation.
No in-place upgrades.

The compact Store uses tuple_pool(id, digest, data) and symbol_pool(id, name).
Tuples and lookup keys share the same pool; the digest index is nonunique.
Exact canonical JSON bytes are compared on every uncached digest lookup,
including hash collisions. No physical ID is a semantic identity. Strings
and integers remain distinct. Compact facts, access entries, partitions,
dependencies and contributions use integer foreign keys instead of repeated
payloads. Secondary indexes and contribution ownership remain intact.
No pool allocation on an ordinary read or missing fact removal. Missing
keys *are* allocated when recorded as dependencies, even if no row exists.
All pool writes join the same SQLite transaction as facts, evaluation,
history, validation and FTS.

The scheduler is shared by both formats; only the physical key/row
encoding and retrieval differ. A bounded 4096-entry cache of successfully
resolved <=1024-byte encodings lives inside a compact apply transaction,
then is discarded even on rollback. No negative or cross-transaction
cache. Symbol IDs are fixed for the life of this file. No changes to
commit JSON, text payload encoding, scalar pooling or FTS5 storage.

Pool rows are append-only in this pilot. Retracting a fact or retiring a
partition does not delete the corresponding physical tuple. This prevents
dangling references and stale handles across connections; it also creates
churn amplification. Same-plan copy migration reconstructs the reachable
current pool and retains exact semantic history in the unchanged commit log.
There is no automatic online reclamation, compression, or incremental
compaction. VACUUM alone does not remove unreferenced pool rows.

## Verification and runtime measurement

Tests compare *decoded rows* in fact, access_entry, partition, dependency,
and contribution, and exact commit rows across formats. Randomized graph
transactions compare operator stats and fresh-rebuild results, reopen
through multiple epochs, and test retractions and domain changes.
Forced digest collisions exercise integer/string distinction, negative
dependencies, failed transactions and competing writers. Native journal
replay and captured artifacts exercise ontology, text, search, views and
provenance. Copy migration exercises both directions, stale pool removal,
historical artifacts and plan/format refusal.

    python -m luria_substrate.compact_benchmark --storage compact \
        --workload synthetic --documents 128 --output compact.json

The dedicated workflow compares JSON and compact in separate fresh
processes, using the actual small imported Luria sample, the self-record,
and 128/512 synthetic documents. Runtime measures include cold build,
small local edits, repeated get/realize and FTS searches, WAL file size
after a checkpoint with auto-checkpoint disabled, checkpointed and
VACUUMed file size, and process peak RSS before profiling (Linux KiB).
WAL file size is not measured device writes. Timings are single-host
observations, not performance guarantees. Synthetic texts come from a
finite vocabulary; independently staged edits may allocate different
UUIDs. Dogfood and pilot warm edits are on throwaway database copies.
The workflow does not perform Nucleation-scale import. The older static
layout benchmark modeled only live tuples and is not the same as the
operational append-only pool.

The compact format remains opt-in until representative runtime and storage
tradeoffs, churn, and further physical evolution are understood.

## First operational measurements (2026-12-10)

[Run 48653762128](https://github.com/dmarx/luria-substrate/actions/runs/48653762128) ·
[Per-workload JSON results](https://github.com/dmarx/luria-substrate/actions/runs/48653762128/artifacts/16457988516).
The self-record was at native head 4. Sizes below are measured bytes
after the warm mutations and VACUUM, not estimates from the static probe.

| Workload | JSON | Compact | Reduction |
|---|---:|---:|---:|
| Real 8-document pilot | 3,117,056 | 1,114,112 | 64.3% |
| Self-record | 5,533,696 | 1,953,792 | 64.7% |
| Synthetic 128 | 23,248,896 | 7,335,936 | 68.4% |
| Synthetic 512 | 92,106,752 | 28,622,848 | 68.9% |

The real pilot checkpointed file before warm edits was 2,969,600 versus
892,928 bytes. Unlike the static layout, the operational pool retains
dead tuples. There is no compression or history-reference optimization.

| Workload | Cold commit/import/replay, JSON / compact | Median warm edit, JSON / compact | Median edit WAL bytes, JSON / compact |
|---|---:|---:|---:|
| Pilot | 125.7 / 123.8 ms | 13.34 / 13.18 ms | 673,652 / 218,392 |
| Self-record | 546.5 / 611.2 ms | 37.18 / 39.37 ms | 1,112,432 / 506,792 |
| Synthetic 128 | 1000.0 / 990.5 ms | 53.83 / 58.10 ms | 877,592 / 599,492 |
| Synthetic 512 | 4172.0 / 4227.3 ms | 186.73 / 207.06 ms | 912,612 / 702,492 |

Synthetic 512 point reads plus realization (2560 operations) took
0.470 versus 0.475 s; 20 FTS searches took 1.127 versus 1.173 s.
Process peak RSS before profiling was 57,828 versus 59,368 KiB. The
cold WAL file was 95,546,952 versus 29,198,472 bytes. These are single
host runs with warm caches, fixed execution order and no uncertainty
intervals. Do not infer statistically significant speedups from small
differences. The local edit time includes strict validation and staging;
the self-record build measures journal replay, not just SQLite commit.
The compact representation substantially reduces size and WAL footprint
with similar cold time and some warm-edit/point-read cost. Keep it opt-in
while studying repeated churn, more realistic corpus distributions,
and whether additional physical improvements justify their complexity.

The evidence is recorded as OBS-007; ADR-010 remains Proposed.
