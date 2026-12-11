---
number: 11
title: Native computation-plan migration
status: Current
slug: plan-migration
section: native
---

# GUIDE-011: Native computation-plan migration

Phase 9 adds an explicit copy-and-upgrade path between the built-in native
plans. Use it to add text, ontology or realization capabilities without
recreating identities, revisions or semantic events.

    python -m luria_substrate.migration knowledge.db upgraded.db \
        --target realization --expected-head 42

Or from Python:

    from luria_substrate.migration import migrate
    report = migrate("knowledge.db", "upgraded.db", target="realization")

Targets are native, text, ontology, and realization, in increasing order.
Same-plan reconstruction is supported; downgrades are not. Only exact
installed built-in plan manifests are accepted. Custom extension plans,
unknown versions, Markdown compatibility databases and arbitrary schema
migrations are explicitly outside this API.

## Publication and identity

The original database remains the authority until the user elects to
switch. Migration reads one coherent SQLite snapshot in read-only mode,
including its WAL if present. SQLite may manage normal read-side sidecars.
No semantic mutations are made to the original. It may continue to advance;
the destination is an independent branch-like copy of the captured head,
not a synchronization mechanism. Quiesce writers when making a cutover.
--expected-head rejects a source snapshot other than the specified head.

The destination is built in a temporary sibling directory. Its base
collections and exact commit rows are copied, not re-authored. The current
base tuples must agree with replay of the resolved commit log; append-only
history, contiguous revision numbering and event keys are checked. This is
a structural consistency check, not a complete semantic or security audit.

All access entries, derived tuples, partition contributions, and read
dependencies are reconstructed from the base facts using the target plan.
The text index and its watermark are rebuilt from the current native
projections in the same target transaction. The optional Python validate
callback sees the full candidate and can veto by raising an exception.
Like existing validators, it is trusted and must not mutate the candidate.
A migration does not add a knowledge commit; it preserves head, actors,
reasons, event identities and revision numbers. The migration trail lives
in metadata separately from semantic history and includes a digest of
the authoritative fact set and exact log rows.

The candidate is checkpointed, checked with SQLite integrity_check, closed,
and published with a same-filesystem hard link that cannot replace an
existing destination. A failed validation/build leaves no destination;
the original is unchanged. Existing files and SQLite sidecars cause
explicit rejection. Reserve the destination basename for the migration;
do not concurrently open it as a database. This requires a filesystem
supporting hard links. It is not an in-place upgrade or a power-loss
guarantee for directory-entry publication. Process termination can leave
a temporary directory, but not a partially built published database.
Keep the source as a backup until the target is verified.

## Report and limitations

The CLI reports source/target plan, captured head, commit and base-fact
counts, authoritative digest, derived counts, database file size and
elapsed time. These are diagnostics, not an authentication certificate.
Same-plan rebuild can repair derived/index state, but authoritative
inconsistencies are rejected, never silently repaired.

This implementation materializes the authoritative fact set and log in
memory and rebuilds all target computations; it is deliberately an
offline-style maintenance operation, not incremental plan evolution.
No real-corpus migration performance has been measured. Historical
derived states are not reconstructed. User-defined operators, plan
version evolution, source-to-native imports and semantic ontology
migrations remain distinct future work.
