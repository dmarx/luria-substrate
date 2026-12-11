---
number: 4
title: Interned values (opt-in)
status: Current
slug: interned-values
section: storage
---

# GUIDE-004: Interned values (opt-in)

This is the second operational physical layout, layered on the compact
integer-handle scheduler. It keeps the exact logical tuples, plan, JSON
commit rows and FTS5. Use:

    from luria_substrate import RealizationRecord
    with RealizationRecord("record.db", storage="interned") as record:
        ...

    python -m luria_substrate.migration compact.db interned.db --storage interned
    python -m luria_substrate.storage_probe interned.db --profile-only

The separate physical marker interned-values-v1 fails closed for older
readers. The JSON and compact formats continue to work, and JSON remains
the default. Copy migration supports all three formats, independently of
plan upgrades.

## Typed values and lexical structure

Tuple BLOBs are sequences of positive varint atom IDs. A unique index
on this short sequence identifies a tuple. Atom kinds distinguish
arbitrary-precision integer decimal bytes, raw UTF-8 strings (including
surrogates via surrogatepass, with explicit surrogate pairs normalized
as in the original JSON tuple codec), and structured strings. The atom digest
index is nonunique: exact kind and bytes determine equality. No hash or
physical ID is a semantic UUID.

Structured strings are deliberately not a semantic JSON type. For a
valid JSON object or array expressed as a logical string, the codec may
replace long, canonically escaped JSON string tokens with references to
raw text atoms. Every other byte (field ordering, whitespace, numeric
spelling, duplicate keys and noncanonical escapes) is retained in a
literal skeleton. A token qualifies only when the raw decoded UTF-8 leaf
is at least 128 bytes and re-escaping with Python's ensure_ascii=True
recovers exactly that token. This allows the same text to occur inside
a revision envelope and independently as a text projection without
storing the whole text twice. Authors, placements and revisions are
still independent logical records. A leaf is not recursively interpreted:
a string containing JSON may have a raw leaf atom and a separate
structured top-level atom. Small metadata is not decomposed recursively.

No allocation on ordinary reads or missing removals; dependencies on
empty keys still allocate handles during maintenance. Atom and tuple
writes join the enclosing transaction. Bounded transaction-local caches
are cleared on rollback and success. Multirow lookups decode bounded
batches of 128 tuples and retrieve their distinct atom handles together. Like compact, pools are append-only,
and a copy rebuild is the current reclamation mechanism. Packed references
inside BLOBs are checked on decode, not SQL foreign keys. No compression,
packed history, external-content FTS or online garbage collection yet.

## Checks and measurements

Exact decoded maintenance tables and commit rows are compared across
formats; tests exercise arbitrary integers, string/integer distinction,
Unicode and unusual JSON spelling, actual shared raw leaves, forced
digest collisions, empty keys, stale writers, rollback, corrupted atom
references, randomized mutation against full evaluation, native captures
and bidirectional copy migrations. The existing runtime benchmark
accepts --storage interned and compares all three operational formats on
the same pinned upstream sample, self-record and synthetic workloads.
Measurements are single-host observations, not Nucleation-scale evidence.

## Operational comparison (2026-12-10)

[Run 48659718019](https://github.com/dmarx/luria-substrate/actions/runs/48659718019) ·
[Full per-workload JSON results](https://github.com/dmarx/luria-substrate/actions/runs/48659718019/artifacts/16462353243).
Same pinned upstream sample and synthetic generator as the compact runtime
benchmark, with the self-record at native head 5. File sizes after warm
edits and VACUUM:

| Workload | JSON bytes | Compact bytes | Interned bytes | Reduction vs compact |
|---|---:|---:|---:|---:|
| Real pilot | 3,112,960 | 1,114,112 | 778,240 | 30.1% |
| Self-record | 5,836,800 | 2,031,616 | 1,433,600 | 29.4% |
| Synthetic 128 | 23,257,088 | 7,335,936 | 5,283,840 | 28.0% |
| Synthetic 512 | 92,131,328 | 28,622,848 | 20,418,560 | 28.7% |

Synthetic 512 runtime and resource comparison:

| Metric | JSON | Compact | Interned |
|---|---:|---:|---:|
| Cold commit (s) | 3.260 | 2.947 | 4.494 |
| Median local edit (ms) | 146.6 | 161.9 | 181.2 |
| 2,560 get/realize operations (s) | 0.321 | 0.288 | 0.606 |
| 20 FTS searches (s) | 0.921 | 0.860 | 1.190 |
| Cold WAL file (bytes) | 95,629,352 | 29,202,592 | 20,954,352 |
| Peak RSS (KiB) | 58,056 | 58,972 | 64,296 |

These measurements are single-host observations with fixed execution order.
The interned format saves significant space but takes ~52% longer for
cold commits and ~110% longer for repeated point reads than compact in
this workload. Batched reads were added after the initial run
48659360179, whose interned 512 median edit took 266.5 ms; the later run
measured 181.2 ms, but timing comparisons across runs cannot isolate
the effect of batching. No threshold or universal speed claim follows.

Keep all formats opt-in except the existing JSON default. Profile
repeated small-key atom lookups, reconstruction of large payloads and
the search/realization call chain before adding another layer of
compression. Compression and packed history remain separate possible
physical changes; avoid making size alone the adoption criterion.
OBS-008 records the evidence and ADR-010 remains Proposed.
