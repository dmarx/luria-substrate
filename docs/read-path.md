# Read-path profiling and optimization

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
