# Physical storage investigation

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
entropy or workload. The real pilot artifact is pinned to run 48647567305.
No production format decision is implied by the smallest static file.
