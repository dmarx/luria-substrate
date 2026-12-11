# Structured publication pilot (#42 / #47)

Install the optional adapter and export both formats from the native journal:

    python -m pip install '.[columnar]'
    python -m luria_substrate.project_record publish PUB-RECORD --format arrow --format parquet --output /tmp/record-columnar
    python -m luria_substrate.project_record verify-publication /tmp/record-columnar

The bundle includes the same Markdown/context outputs as the text publisher,
a manifest and separate Arrow IPC files and Zstd Parquet files. The common
writer accepts exact UTF-8 or arbitrary bytes, checks the staged file set and
checksums, and publishes a fresh directory. SHA-256 is consistency, not
authentication. The manifest does not hash itself. A versioned trusted
PublicationSpec declares renderer, selection scope and fidelity; native
text view definitions still select text. A fully record-defined renderer
registry, historical publication selection and streaming file production
are follow-up. No change to the native evaluator or physical store.

## Schema and fidelity

Identity, revision, object_head, event and commit are logical history.
Revision payload_json is the exact native canonical JSON. UUIDs are canonical
strings, not compact physical IDs. Event before_revision null means creation.
Commit journal_digest binds each transaction when the source is a journal.
Current, property, relation, classification, standing and successor expose
current native facts. Properties store canonical JSON and value kind to
preserve arbitrary integer precision, explicit null versus absent field,
heterogeneous ordered arrays, duplicates and nested objects. Missing fields
have no row. Relations are assertion rows, not derived closure.

Fragment (historical text and attribution), placement (historical ordered
occurrences and offsets), annotation (revision-pinned selection), capture
(manifest and base), capture_freshness, view, query, document, dependency and
inclusion preserve the declared native projections. Offsets are half-open
Unicode code points. Historical body can be reconstructed by ordered slicing
of the original fragment; empty compositions have no placement rows and
are still present in revision. Document text/metadata are current
realizations, not historical live-view recomputation. Schema metadata pins
head, journal digest, table name and schema version.

| Scope | Fidelity |
|---|---|
| Native logical identities, revisions, head pointers, events and actor/reason | Exact logical rows; verified by independent reader |
| Typed current relations, properties, standing, text/attribution | Explicit derived projections; historical values retained in revision payload |
| Native capture and publication provenance | Exact capture manifest; current view and document projections |
| Journal command envelopes, exact source transaction bytes, validation replay | Not included; use checkpoint |
| Physical SQLite, derived indexes/FTS, arbitrary operator plans | Not included; use native materialization/rebuild |

The columnar bundle is **not** a recovery bundle or authority. No import into
authoritative state is provided. It has no authentication, incremental
partitioning, evolution negotiation, streaming or full-corpus performance
claim. Arrow IPC is for typed process exchange; Parquet is for persisted
analytical scans. Both use the same logical schema. Exact encoded bytes are
reproducible only for fixed input and renderer/library versions.

## Independent analytical use

In Python with DuckDB:

    import duckdb
    con = duckdb.connect()
    con.read_parquet('/tmp/record-columnar/revision.parquet').create_view('revision')
    con.read_parquet('/tmp/record-columnar/identity.parquet').create_view('identity')
    print(con.execute('SELECT kind, count(*) FROM revision JOIN identity USING(id) GROUP BY kind').fetchall())

Open Arrow IPC with pyarrow.ipc.open_file and register the resulting table
with DuckDB. Tests read all tables through both formats and compare all rows,
perform independent joins, reconstruct historical text and distinguish
missing/null and nested values. The benchmark compares selection/encoding,
decoding, file size and a grouped history join on the native API, Arrow,
Parquet and a logical SQLite projection. The SQLite projection is **not**
the native physical database. First query and repeated warm timings are
not machine-cold I/O. RSS is process high water including all engines.
Run each worker with a wall limit, three fresh-process repetitions per tier:

    timeout 120s python -m luria_substrate.columnar_benchmark
    timeout 120s python -m luria_substrate.columnar_benchmark --synthetic 128
    timeout 120s python -m luria_substrate.columnar_benchmark --synthetic 512

Synthetic tiers are native generated compositions and bounded metadata churn,
not Nucleation. The project source is pinned by journal digest. Raw benchmark
results and interpretation follow.

## Observed results

[CI run 48720593972](https://github.com/dmarx/luria-substrate/actions/runs/48720593972)
completed four tests, a verified 49-file mixed-format output (plus manifest),
and nine fresh-process workers. The [raw JSONL](columnar-benchmark-results.jsonl)
retains all observed values and logical digests. Each tier's three runs
agreed on its complete logical digest. Project head 29, journal digest
412862b0f68c37fb6db525893afa6fe0adc7b2e713c635567c6e3fb45bb44407.
Linux x86-64, AMD EPYC 7763, Python 3.12.16, SQLite 3.46.1,
PyArrow 19.0.1, DuckDB 1.2.2 (one query thread). Medians of three workers;
MiB = bytes/2^20, rounded. Sizes sum only the analytical tables, not text
outputs or manifest. The native query runs through the embedded logical
API; SQLite is a separate logical extract with no added indexes.

| Workload | Identities / revisions | Selection ms | Arrow MiB | Parquet MiB | SQLite extract MiB |
|---|---:|---:|---:|---:|---:|
| Project | 444 / 449 | 86.71 | 0.952 | 0.224 | 1.031 |
| Synthetic 128 compositions | 257 / 289 | 10.36 | 0.299 | 0.046 | 0.355 |
| Synthetic 512 compositions | 1025 / 1057 | 38.58 | 1.055 | 0.069 | 1.078 |

| Workload | Arrow encode / decode ms | Parquet encode / decode ms | SQLite extract load ms | Native / Arrow / Parquet / SQLite warm join ms |
|---|---:|---:|---:|---:|
| Project | 1.12 / 0.55 | 9.00 / 14.15 | 12.65 | 3.22 / 1.73 / 1.46 / 0.40 |
| Synthetic 128 | 0.68 / 0.49 | 5.44 / 11.19 | 8.95 | 1.87 / 1.69 / 1.38 / 0.23 |
| Synthetic 512 | 1.20 / 0.43 | 7.33 / 13.08 | 20.51 | 6.96 / 1.87 / 1.61 / 0.91 |

Parquet was about 76% smaller than uncompressed Arrow IPC for the project,
and 93% smaller for the highly repetitive synthetic-512 workload. The latter
is not a realistic compression estimate. Arrow serialized and decoded much
faster in these bounded runs; the simple two-table join was fastest on the
SQLite extract. Native selection dominates project export latency. Typed
table construction was 3.60 ms for the project (after import), and whole
worker peak RSS was 173860 KiB (~170 MiB), including all engines, not
per-format memory. First-query times and distributions are in raw rows;
file write time, independent source replay time, and machine-cold I/O are
not included in serialization timings. This is evidence for analytical
interoperability and complementary use, not for switching storage engines.
Keep Arrow as optional process exchange and Parquet as an optional persisted
projection. Measure real corpus-scale workload (#19) before generalizing
performance. No new format adoption or policy standing is implied.
