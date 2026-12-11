---
number: 19
title: Incremental source ingestion
status: Current
slug: source-cache
section: integration
---

# GUIDE-019: Incremental source ingestion

Phase 4 adds a disposable persistent SQLite source cache in front of the
existing normalized fact projection. It deliberately separates source
identity from the derived graph's transaction history.

    python -m luria_substrate.import_luria /path/to/Nucleation index.db \
      --source-cache source.db --verify-source --compare

Subsequent invocations may omit the expensive verification flags. Keep the
cache and projection in separate files outside the source tree. Use a stable,
isolated checkout; this does not provide concurrent filesystem snapshot
isolation. The original full upstream reader remains the default.

There are two cache layers:

* Parsed source: exact SHA-256 of bytes and installed evaluator fingerprint.
  YAML metadata is stored in a typed JSON encoding, never pickle. Body offsets
  and declared number preserve the upstream reader's semantics.
* Per-source fact contributions: source content, scheme, relative placement,
  configuration, global alias/sourced vocabulary mappings, and referenced
  document dependencies for one-hop derived fields. Missing targets are
  explicitly part of the key. A fresh enumeration unions contributions, so
  deleted documents and duplicate contributions are handled without relying
  on a single source owner for a fact.

The adapter uses scoped hooks into the pinned Luria parser/numbering APIs
and reproduces the small upstream per-document fact loop. It is deliberately
single-threaded. A change to installed upstream Python source, Python/PyYAML
version or the cache implementation invalidates reuse. Configuration changes
conservatively invalidate contributions; changed pattern plans still require
a new projection. Alias and sourced vocabulary mapping changes invalidate all
contributions. Cross-document derived fields invalidate only consumers whose
resolved source bytes/absence change. Exotic YAML values outside the cache
encoding fail explicitly; rerun without the source cache.

This is not yet a Git-blob-indexed changed-file reader. It hashes all source
bytes on each run, including unchanged files, to avoid trusting mtimes or
Git cleanliness. It still scans source membership, reconstructs global
mappings and unions normalized facts. It avoids repeated YAML parsing and
fact extraction on cache hits. The cache accumulates content-addressed entries;
there is no eviction or compaction yet. Delete it to rebuild. Cached entries
are not trusted CI validation certificates; use --verify-source for independent
full fact equality, and --compare for Clingo parity.

The replay harness accepts --cached-ingest, gives warm and cold runs their
own source caches, reports source cache counters and bytes, and verifies the
final cached snapshot against the original upstream reader before comparing
with Clingo. The workflow replays the same pinned Nucleation revisions as
phase 3, enabling a direct (single-sample) comparison.

Phase 3 baseline (GitHub Actions run 48624140038): 14,008 documents,
97,454 base facts, 45,152 held relations. Warm ingestion 5.45/5.47 s;
warm reconcile/maintain 0.33/0.91 s; cold reconcile/maintain 10.30/9.99 s.
Both cold/warm digest comparisons and final Clingo parity passed; the
Clingo oracle took 3.61 s. These are scoped graph results, not full lint.
