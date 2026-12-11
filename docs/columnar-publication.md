# Structured publication pilot (#42 / #47)

Install the optional adapter and export both formats from the native journal:

    python -m pip install '.[columnar]'
    python -m luria_substrate.project_record export-columnar /tmp/record-columnar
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
results and interpretation will be recorded after the experiment.
