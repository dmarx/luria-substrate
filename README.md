# Luria substrate

Experimental embedded kernel for Luria's versioned, incrementally maintained
knowledge model. This is a first vertical slice, not a replacement for Luria.

## The project's own record

Substrate now dogfoods its native record for steering collaboration. Start with `python -m luria_substrate.project_record context`; use `list`, `show`, `search`, and `check` to inspect the record. See [the contributor guide](docs/project-record.md) for native semantic transactions, provenance and publication.

## Run

Python 3.11+; no runtime dependencies. From the checkout:

    python -m unittest discover -s tests -v
    python -m luria_substrate.demo

## What works in this prototype

* SQLite-backed base and derived tuple collections, equality-key access paths,
  persistent tracked reads (including empty lookups), reverse dependencies.
* Atomic batches of fact insertions and retractions, expected-head checks,
  actor/reason metadata and replay of resolved base deltas.
* Key domains for creation/deletion of operator partitions; deterministic
  dependency-ordered evaluation; distinct union of partition contributions.
* Transaction-local validation callback; errors roll back base facts,
  derived facts, contributions, and dependencies together.
* Nucleation-inspired argument derivation, support witnesses, inverted-premise
  findings, and linear-time chain connectivity/common-line checks.
* Incremental-versus-fresh randomized regression tests, rollback, restart,
  missing-key, redundant-support and batch replacement tests.

The graph adapter assumes normalized input facts. It does not implement Luria's
reference contracts, converse normalization, full pattern syntax, or Clingo
semantics. The connectivity operator rebuilds one chain when its inputs change;
it does not implement dynamic connectivity. Argument support and projected
edges are independently maintained for clarity in this first slice.

## Optional Luria integration

The second vertical slice imports Luria's normalized facts, maintains typed/converse relations, evaluates parsed graph patterns, and checks chain invariants. See [the integration guide](docs/luria-integration.md) for installation, usage, parity coverage and limitations.

## Historical replay and cached ingestion

See [historical replay](docs/replay-benchmark.md) and [incremental source ingestion](docs/source-cache.md) for the real Nucleation workload, optional persistent source contributions, and parity checks.

## Native knowledge record

Phase 5 adds a native authoring API with stable object identities, immutable revisions, typed ontology objects, independent relation assertions and semantic transactions. See [the native record guide](docs/native-record.md). Native records use a separate database plan from the Markdown adapter.

## Native attributed text

Phase 6 adds an opt-in native text plan: immutable attributed fragments, versioned piece-list compositions, overlapping revision-pinned annotations, exact source maps and atomic FTS5 search. See [the text guide](docs/native-text.md).

## Reflective ontology

Phase 7 adds an opt-in ontology plan with versioned contracts, explicit vocabulary membership, standing transitions, revision-pinned conceptual transformations, and maintained migration obligations. See [the ontology guide](docs/reflective-ontology.md).

## Incremental realization

Phase 8 adds an opt-in native realization plan: shared parameterized query bindings, nested pinned/floating views, immutable searchable captures, exact source manifests and maintained freshness. See [the realization guide](docs/incremental-realization.md).

## Native plan migration

Phase 9 supports explicit copy-and-upgrade between built-in native plans while preserving authoritative history. See [the migration guide](docs/plan-migration.md).

## Native import pilot

A bounded source-to-native import preserves source bytes, interpreted metadata and typed references, and compares the induced held relation set against upstream Clingo. See [the pilot guide](docs/native-import-pilot.md).

## Storage investigation

`python -m luria_substrate.storage_probe knowledge.db` measures physical SQLite pages and compares disposable compact layouts without changing the database. See [measured results and proposed engineering sequence](docs/storage-investigation.md).

## Compact storage (opt-in)

Use `RealizationRecord(path, storage="compact")` or `python -m luria_substrate.migration source.db target.db --storage compact` to use integer physical tuple handles without changing the logical plan. See [compact Store](docs/compact-store.md).

## Interned values (opt-in)

`RealizationRecord(path, storage="interned")` adds typed scalar IDs and lossless structured string sharing to compact storage. See [interned values](docs/interned-values.md).

## Read-path profiling

The interned format uses bounded immutable-value caches without caching query results. See [read-path design and measurements](docs/read-path.md); reproduce the cache-disabled comparison with `LURIA_INTERNED_CACHE=0`.

## Architecture and correctness contract

A collection has a name and fixed tuple arity. Values are strings or integers;
user ontology terms can be represented by stable IDs. An access path projects
indexed columns into an equality key. Its entire matching set is observable,
including an empty set. Operator code must obtain all data through its declared
Reader access paths and must be deterministic and side-effect-free.

Operators are declared in topological order, each with one output collection.
An optional domain query determines its partition keys. A singleton operator
has key (). A base change updates all corresponding access entries and
invalidates readers of changed keys. Domain changes create and retire
partitions. Recalculation replaces the partition's read set and contributions.
Only net changes to the distinct union propagate to downstream operators, after
all dirty partitions of a producer have been evaluated.

The intended invariant is that every committed derived collection equals a
fresh evaluation on the same base facts and operator definitions. The tests
exercise this but are not a proof. Operator implementations are trusted Python
code, not a sandbox. Callers must bump Operator.version when semantics change;
incompatible manifests are refused, not automatically migrated.

SQLite transactions cover both authoritative facts and required computational
state. There is one linear commit sequence. Historical base states can be
reconstructed by replay; historical derived state is not retained. The initial
empty database has no materialized computations until its first apply call.
Store is a single-threaded connection API; use separate connections for other
readers. Multi-call reads outside a transaction are not guaranteed to share a
snapshot. A validation callback must be read-only.

## Why not a general Datalog engine yet?

The first experiment is whether persistent keyed recomputation can replace
routine whole-corpus evaluation. Recursive operators, dynamic connectivity,
range/interval subscriptions and general differential execution are future
work. A specialized operator can conservatively rebuild its own result without
rebuilding the whole dependency graph.

The current implementation prioritizes correctness and inspectability over
throughput: JSON tuple keys, row-level SQL, explicit index entries and domain
scans when membership changes. No performance claim is made for Nucleation
until real commit traces are benchmarked against Luria.

## Next milestones

1. Extend the Luria ingestion and Clingo comparison slice to additional lint subsystems.
2. Replay actual Nucleation Git changes with durable checkpoints; measure
   parse/ground/solve time, affected partitions, index size and cold starts.
3. Improve affected-key discovery and component maintenance where profiling
   warrants it. Add a compiler for existing graph patterns.
4. Add stable identities, immutable object revisions, semantic operations,
   ontology transformations and migration obligations.
5. Add attributed immutable text fragments, persistent placements, overlapping
   selections, realization source maps, and FTS5 search over realized text.
6. Add trusted validation manifests and portable baseline snapshots for CI.

See the existing Luria and Nucleation repositories for domain semantics.
