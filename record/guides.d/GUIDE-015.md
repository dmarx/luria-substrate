---
number: 15
title: Historical replay benchmark
status: Current
slug: replay-benchmark
section: integration
---

# GUIDE-015: Historical replay benchmark

The replay measures the current prototype at the normalized-fact boundary.
It is not a full-lint benchmark. It never edits the source checkout: a
temporary detached worktree is used and removed at exit. Every revision is
handled by a fresh subprocess against a persistent scratch database.
"Warm" thus means reopened durable computational state, not an in-memory
cache. Cold comparison is a fresh database with the same upstream snapshot.

Install the upstream Luria version from the [integration guide](../../docs/luria-integration.md).
Example:

    python -m luria_substrate.benchmark replay /path/to/Nucleation \
      88621cacc1d283791edf5ba3a5b65c4880e48170 \
      809c864e3e82d3cf094194df274c1c0caa4fbf2c \
      44ca87077b4f7766f425fb6334bf59cd4f77aa4b \
      --cold --compare last --output replay.jsonl

Revisions must be distinct and ordered by ancestry; fetch their history before
running. The pinned sequence is from December 9–10, 2026: closing twelve
simulation leads, reopening three leads, and the generated-view commit on main.
The pattern definitions match across these revisions. A changed pattern plan
is deliberately rejected; automatic plan migration is not implemented.

The output is JSON Lines, exclusively created to avoid overwriting existing
reports. Each maintenance record includes input and output cardinalities,
per-operator partition counts, normalized fact and derived collection digests,
ingestion, open, reconciliation/maintenance, output counting and close timings,
database file size and subprocess peak RSS (Linux/macOS). Each cold/warm pair
must have the same input and output digests. The optional upstream Clingo oracle
is timed separately; --compare all tests every warm snapshot, --compare last
tests the final one. A mismatch is a failed benchmark. Unlike import_luria
--compare, this benchmark checks a disposable already-committed database.

The timeout is per subprocess, including ingestion and any requested oracle.
A timeout or failure retains completed records, uploads the partial report
in CI and fails the run. The oracle may be expensive, especially on large
connected components. No speedup should be inferred from maintenance alone:
ingestion still scans the corpus, and comparisons cover only supported
relations, patterns and invariants. Warm/cold timings are sequential,
single-sample and may be affected by OS caches. Repeated runs are needed for
stable latency estimates; don't treat these as homelab measurements.

The Nucleation replay workflow uses public pinned revisions and does not
write to Nucleation. It uploads the JSONL report as an artifact.
