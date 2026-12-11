---
number: 21
title: Physical storage investigation
status: Current
slug: storage-investigation
section: storage
---

# GUIDE-021: Physical storage investigation

The kernel's public contract is logical tuples. Its current physical
implementation stores canonical JSON strings in every fact row, access
entry, partition contribution, contribution support index and relevant
dependency key. Native current revisions and textual projections introduce
additional copies in different tuple shapes; the commit log repeats base
deltas in JSON. FTS5 also retains original content and inverted indexes.

Run the diagnostic on any current native DB (Python SQLite needs dbstat):

    python -m luria_substrate.storage_probe knowledge.db

It reads one consistent source snapshot and creates disposable scratch
copies. Page accounting uses SQLite dbstat, including overflow pages,
unused space, and indexes. Reported page counts separate freelist and
unattributed pages from named b-trees; WAL file bytes are reported
separately. Logical byte counts describe UTF-8 JSON occurrences, not
physical pages or the cost of compression.

Compare four alternative physical layouts against the same VACUUMed
baseline:

- row_ids: unique complete tuple/key BLOBs addressed by integer IDs;
  integer symbols for collection/path/operator names.
- scalar_ids: exact scalar interning (strings and integers remain distinct)
  plus varint tuples of scalar IDs, shared by physical rows and keys.
- compressed_scalars: the same with zlib level 3 for sufficiently large
  atoms when smaller. Small strings remain uncompressed.
- compressed_history: also express each ordered commit delta as
  collection-symbol/tuple-ID pairs. Preserve actor, reason and revision.
  Reconstruct and compare the original commit strings (including order).

The experiments retain the same logical tables, reverse dependency and
support indexes, and FTS5 shadow tables. They include dictionary lookup
indexes in measured size. Full decoded row sets and commit rows are
compared, as are stored FTS tables. The test suite deliberately deletes
an access entry to establish that the verification detects a counterfeit.
All layouts are VACUUMed before size comparison to avoid conflating
fragmentation and representation. The production database is never altered.

These are **static physical prototypes**, not a replacement Store, a
migration, or a throughput benchmark. The candidate plan is marked
incompatible. The Python builder uses memory dictionaries and does not
model online intern lookup, concurrent writers, garbage collection,
query latency, WAL volume or incremental update costs. Production would
need collision handling, transaction-local identity allocation, retention
and refcount/mark-sweep policy, atomic writes, and parity under mutations
and restart. The packed history experiment relies on the current commit
JSON formatting and verifies exact reconstruction. Other SQLite schemas
are outside the supported diagnostic.

Run a fixed-seed synthetic scaling experiment, optionally with the real
pilot database artifact:

    python -m luria_substrate.storage_benchmark \
      --pilot native-pilot.db --sizes 32 128 512 --output storage-report.json

This also measures the empty RealizationRecord (fixed overhead) and the
project's native journal. Synthetic bodies are independently sampled from
a fixed vocabulary, carry duplicated metadata and graph relations, and
receive small local edits; they are not estimates of Nucleation's text
entropy or workload. The initial real pilot artifact is pinned to run 48647567305; subsequent workflow runs regenerate the same source sample at its pinned upstream commit.
No production format decision is implied by the smallest static file.

## Initial measured results (2026-12-10)

Source: [storage investigation run 48649804465](https://github.com/dmarx/luria-substrate/actions/runs/48649804465).
[Full JSON report](https://github.com/dmarx/luria-substrate/actions/runs/48649804465/artifacts/16458116393).
The first run used the real native Luria sample artifact from run
48647567305 and the self-record at native head 2 (247 identities).
Sizes below are bytes, after VACUUM, with the same 4096-byte page size.
All four layouts passed exact decoded table and ordered commit comparison
on each workload. This table is a durable excerpt; the artifact contains
per-object page allocations and logical counts.

| Workload | Baseline | Row IDs | Scalar IDs | Compressed scalars | Compressed history |
|---|---:|---:|---:|---:|---:|
| Empty | 81,920 | 94,208 | 102,400 | 102,400 | 102,400 |
| Self-record | 4,431,872 | 1,331,200 | 987,136 | 913,408 | 753,664 |
| Real 8-document pilot | 2,809,856 | 884,736 | 704,512 | 589,824 | 479,232 |
| Synthetic 32 | 6,041,600 | 1,945,600 | 1,622,016 | 1,495,040 | 1,241,088 |
| Synthetic 128 | 23,248,896 | 7,266,304 | 5,963,776 | 5,488,640 | 4,526,080 |
| Synthetic 512 | 92,094,464 | 28,553,216 | 23,269,376 | 21,381,120 | 17,580,032 |

The real pilot occupied 2,969,600 bytes before VACUUM; its 159,744-byte
difference is not the primary issue. Empty native realization overhead
is only 81,920 bytes. Whole-row interning alone reduces the vacuumed
pilot by 68.5%; the combined layout reduces it by 82.9% (5.86x smaller).
Synthetic 512 reductions are 69.0% and 80.9% respectively. The self-record
has substantial dependency overhead despite smaller text: its dependency
table and reverse index consume 868,352 bytes each.

The pilot's access entries (815,104 bytes), fact table (512,000 bytes),
contributions (380,928 bytes), and contribution support index (380,928
bytes) alone account for 74.3% of its vacuumed file. Their overflow pages
alone account for 1,576,960 bytes. Across the five generic kernel tables,
1,283,430 bytes of encoded tuple occurrences collapse to 353,303 bytes
of distinct encoded tuples; JSON-encoded scalar occurrences are
1,265,809 bytes versus 201,380 bytes of distinct values. These are
logical byte totals, excluding index copies and physical overhead, not
additional savings to sum with the measured layouts. FTS content and
FTS index data consume 94,208 and 49,152 bytes respectively. The combined
layout retains FTS entirely.

## Proposed engineering sequence

1. Introduce a compact physical storage format behind the existing logical
   Store API. Intern tuples and access/partition keys, and use narrow
   integer symbols and row IDs throughout access, dependency and support
   indexes. Keep the first production experiment compatible with the
   existing logical commit log and evaluator plan. Separate the physical
   format version from the plan version; use explicit copy-and-upgrade.
   Hashes are lookup accelerators, not equality or authority: compare
   exact bytes, handle digest collisions, and never expose physical IDs
   as semantic identities.
2. Measure scalar interning and long-value compression on top of that.
   Consider raw UTF-8/UUID and typed value encodings instead of nested
   JSON; do not coalesce text occurrences or attribution identities.
   Prefer bounded per-value decompression and cache hot payloads only
   when measurements warrant it. The extra pool and indirection may
   hurt point-read latency, especially for short graph-only rows.
3. Refactor history representation only with explicit migration and
   replay parity. A stable base tuple pool may let commits refer to
   immutable tuples once instead of serializing the payload again.
   Do not garbage-collect any value reachable from historical commits,
   captured artifacts, current facts or maintenance contributions.
   Physical retention and semantic history must be separate policies.
4. Revisit remaining derived duplication once the dominant cost is gone.
   FTS5 external-content indexing may avoid storing text_search_content
   twice, but highlighting, exact code-point selections, phrase matches,
   current-only indexing and rollback must remain correct. A single
   support counter cannot replace partition contribution identity without
   preserving retraction semantics. Sparse dependencies or more
   specialized indexes are candidates only after profiling.

Before making a production format the default, run differential tests
for full logical results and history, mutation/retraction, multiple
supports, empty reads, reopen, stale heads and rejected candidates; measure
cold import, warm edit, reads, search, rebuild, migration, peak RSS and
WAL volume. Static size results do not prove any of those runtime
properties. In particular, the existing native plan's full JSON
revision envelope and the current small synthetic vocabulary both
influence compression; the measured ratios are not a capacity forecast
for Nucleation. The next benchmark should measure the real corpus after
native import coverage is sufficient.
