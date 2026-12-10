# Handoff: start here

Baseline inspected 2026-12-10: main
`6e2700b88aa1a9a55f71ad1cc8e2dbc37abe4b8b` (includes PR 15 read-path
optimization). The original eight prototype phases, plan migration,
self-governance, a bounded native importer and physical storage experiments
are implemented. This is still an experimental library, not a production
replacement for Luria.

Read [requirements](requirements.md), [roadmap](roadmap.md), then the
native working context. For the recommended next task see issue
[#16](https://github.com/dmarx/luria-substrate/issues/16).

## 15-minute onboarding

From a fresh checkout (Python 3.11–3.13 tested in CI):

```sh
git clone https://github.com/dmarx/luria-substrate.git
cd luria-substrate
python -m venv .venv
# POSIX shell; on Windows use .venv\Scripts\activate
. .venv/bin/activate
python -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('CREATE VIRTUAL TABLE t USING fts5(body)'); c.execute('SELECT count(*) FROM dbstat'); print(sqlite3.sqlite_version)"
python -m luria_substrate.project_record context
python -m luria_substrate.project_record list
python -m luria_substrate.project_record check
python -m unittest discover -s tests -v
python -m luria_substrate.demo
```

The package runs directly from repository root; optionally install editable
with `python -m pip install -e .`. Native runtime uses the standard library.
If the SQLite probe fails, use a Python build with FTS5 and dbstat (dbstat
is only necessary for profiling tests/tools). Linux is the hosted CI and
benchmark environment. The shell example assumes a POSIX shell.

For optional legacy integration and the independent Clingo oracle:

```sh
python -m pip install "luria @ git+https://github.com/dmarx/luria.git@6a9d836918445dae08bdeeaad90b2daa9b8c6bb8"
python -c "import luria, clingo"
python -m unittest discover -s tests -v
```

Without the optional dependency, upstream integration tests skip; do not
report skipped tests as verified parity. Use the pinned upstream source
revision when reproducing historical comparisons. See
[integration guide](luria-integration.md).

## Native smoke example

Run from the checkout; this example uses a disposable in-memory record,
no source checkout or network.

```python
from luria_substrate import RealizationRecord, Placement, Segment

with RealizationRecord(storage="compact") as record:
    tx = record.transaction(actor="developer", reason="smoke example")
    f = tx.fragment("Keep provenance.", authors=["Example author"])
    c = tx.composition([Placement.slice(f, 0, len("Keep provenance."))],
                       code="EXAMPLE")
    v = tx.view([Segment.follow(c)])
    tx.commit(strict=True)
    assert record.preview(v).text == "Keep provenance."
    tx = record.transaction(actor="developer", reason="freeze example")
    capture = tx.capture(v)
    tx.commit()
    assert record.realize(capture).text == "Keep provenance."
    assert record.freshness(capture) == "fresh"
    assert record.search("provenance", kind="composition")
```

Use `storage="json"` (default), `"compact"` or `"interned"` explicitly
on both create and reopen. Format differs from the computation plan:
Record, TextRecord, OntologyRecord and RealizationRecord have distinct
plans. Existing files are not silently upgraded. See
[copy migration](plan-migration.md), [compact](compact-store.md),
[interned](interned-values.md) and [read-path](read-path.md).

## Repository map

| Location | Responsibility |
|---|---|
| kernel.py, graph.py | Generic tuple engine, dependency scheduler, example graph |
| native.py | Authoritative identity/revision/event model and transaction API |
| text.py | Fragments, compositions, selectors, annotations, source maps and FTS |
| ontology.py | Reflective definitions, findings, transformations and obligations |
| realization.py | Query bindings, nested views, capture and freshness |
| value_pool.py, read_cache.py | Interned physical encoding and bounded caches |
| migration.py | Explicit verified copy across built-in plans and formats |
| luria_adapter.py, import_luria.py, source_cache.py | Legacy normalized-fact compatibility path, not native authoring |
| native_import.py | Bounded source-to-native translator and recovery helpers |
| journal.py, project_record.py | Native semantic journal and self-governance tooling |
| record/transactions/ | Authoritative Git transport for project knowledge |
| tests/ | Standard-library unittest, independent rebuild and optional oracle comparisons |
| benchmark.py, storage_probe.py, storage_benchmark.py, compact_benchmark.py, read_profile.py | Disposable empirical workloads |
| .github/workflows/ | Test matrix, parity, pinned replay and profiling workflows |

Modules above are in `luria_substrate/` unless a separate path is shown.
The [README](../README.md) links detailed usage guides for each layer.

## Work with the project record

```sh
python -m luria_substrate.project_record show Q-001
python -m luria_substrate.project_record show ADR-009
python -m luria_substrate.project_record show OBS-009
python -m luria_substrate.project_record search '"counterfeit"'
python -m luria_substrate.project_record materialize /tmp/substrate-record.db
```

Use a new output path for materialize. Open the disposable database with
RealizationRecord (default JSON). Do not treat edits there as published
project knowledge. Author through Journal.append as described in the
[contributor guide](project-record.md). Never publish competing transaction
files or repair a journal merge by renumbering/hash editing. Rebase intent
against the current head and review. Agent entrypoints are maps, not a
second governing policy file.

Start a branch from current main; inspect relevant record decisions,
issue and tests. For substantive work, file observations and changed
decisions alongside code, with origins/evidence and promotion conditions.
Submit non-draft PR when ready; owner merges. Do not promote proposals
automatically. A caller-supplied actor string is not authenticated.

## Verified baseline and what it means

At the inspected main commit, [standalone CI](https://github.com/dmarx/luria-substrate/actions/runs/48662596600)
and [optional integration CI](https://github.com/dmarx/luria-substrate/actions/runs/48662596516)
both passed. Integration ran 89 tests; standalone reported 89 discovered
tests (optional tests may skip). Project record head 7: 338 identities,
zero contract findings, zero migration obligations.

| Evidence | Scope |
|---|---|
| OBS-001, [historical replay](https://github.com/dmarx/luria-substrate/actions/runs/48624140038) | 14,008 docs, 97,454 normalized facts, scoped parity; warm maintenance 0.33/0.91 s vs cold 10.30/9.99 s; excludes ingestion and full lint |
| OBS-002, [source cache](https://github.com/dmarx/luria-substrate/actions/runs/48625967428) | mixed ingestion benefit; source dependencies can invalidate all contributions |
| OBS-005, [native pilot](https://github.com/dmarx/luria-substrate/actions/runs/48662596516) | eight real documents; byte recovery and induced relation set compared to Clingo; not native corpus parity |
| OBS-006–008, storage guides | static layouts then operational compact/interned formats; synthetic 512 ~92 MB JSON / 28.6 MB compact / 20.4 MB interned |
| OBS-009, [read path](read-path.md) | bounded cache ablation recovered interned warm lookup overhead on measured working sets; increased peak RSS; not a general speed claim |

Historical reports may expire as CI artifacts. The native record and
guides retain summarized evidence, pinned inputs and reproduction commands.
Re-run workloads rather than assuming old timing results describe current
code. Check workflow triggers: dedicated benchmark jobs are branch-scoped
or manually dispatched, unlike ordinary tests. Use their CLI commands
locally for focused changes.

## Safety and common pitfalls

- One native operation per object per transaction; staged references
  resolve against final batch; capture freezes committed base, not staged
  changes. Read snapshots are read-only.
- A kernel plan/format mismatch requires copy migration, not metadata
  editing. Bump operator versions when semantics change. Never mutate
  physical pools directly. JSON and compact/interned data are not
  interchangeable without reconstruction.
- Findings and migration obligations are not implicit withdrawal or
  resolution. Strict commits can reject all current findings. The project
  record adds its own structural publication checks.
- Compact/interned pools retain dead values; same-plan copy rebuild
  reclaims current unreachable physical rows while preserving commit
  history. VACUUM alone does not. Caches are bounded approximate
  per-connection budgets, not a hard RSS limit.
- SQLite source files may have WAL sidecars. Use coherent snapshots or
  SQLite backup; never copy only a live main file as a backup. Migration
  publication requires a fresh destination and hard-link support; quiesce
  writers for cutover. No production recovery policy has been tested.
- Native importer is bounded, empty-database-only, with caller-supplied
  source-ref label. Do not use it as a complete source synchronization
  tool. Legacy compatibility and native databases have different plans.
- No untrusted agent should get unrestricted database, filesystem or
  Python access. The library supplies consistency, not authentication or
  an isolation/security boundary.

## Next developer's first deliverable

Implement a small field/vocabulary translation increment for #16, with
a pinned representative sample, an explicit supported/unsupported mapping
report, exact source preservation checks and regression fixtures. File
the evidence in the native journal and ask the owner to review semantic
choices before broadening the import. The roadmap gives subsequent issues
and their dependencies.
