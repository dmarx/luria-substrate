---
number: 5
title: Luria integration experiment
status: Current
slug: luria-integration
section: integration
---

# GUIDE-005: Luria integration experiment

The optional adapter uses Luria's own fact extraction and parsed pattern AST.
It does not read Markdown with a new parser. Reference comparisons execute
the actual upstream relations.lp, invariants.lp and pattern_rules.program
with Clingo. Tested upstream pin: 6a9d836918445dae08bdeeaad90b2daa9b8c6bb8.

Install the integration dependency:

    python -m pip install "luria @ git+https://github.com/dmarx/luria.git@6a9d836918445dae08bdeeaad90b2daa9b8c6bb8"

Then import an isolated, unchanged checkout:

    python -m luria_substrate.import_luria /path/to/project /path/to/index.db --compare

Edit the project, then repeat the command using the same index. The adapter
reconciles normalized facts and maintains the derived collections atomically.
Without --compare it does not invoke Clingo. With --compare it compares
complete output sets, including positional pattern bindings, named rows,
projected edges and intermediate nodes, held relationships, component
membership, and relation/edge/line findings. A discrepancy rejects the
transaction and reports counts plus example tuples.

Scope:
- Typed reference resolution and converse union follow relations.lp exactly.
  Missing targets remain input facts, but are not held edges.
- Patterns use indexed walks, node property tests and WHERE NOT, including
  repeated variables and bounded/saturated walk length. This is not a general
  Cypher implementation. The upstream parser is the syntax authority.
- Chain invariants use linear connectivity traversal per affected chain,
  rather than an all-pairs reachability relation.
- Schema facts are data; parsed pattern definition changes invalidate the
  plan manifest and currently require a new database.
- This is NOT full lint parity: citations, acknowledgement selection,
  reliance, configuration and contract findings, chain cycle findings,
  views and enforcement are outside the adapter.
- Imports still extract a full fact snapshot and reconcile it against the
  current database. No changed-file ingestion, trusted CI checkpoint
  transport, or real Nucleation benchmark is implemented yet.
- Clingo comparison on large corpora can be expensive; run it deliberately
  for an isolated reference baseline. No performance claims yet.
- The database is a disposable projection for this phase, not the
  authoritative knowledge record. Use a separate path from the corpus.

The integration test suite requires Luria and Clingo; the standalone kernel
suite remains dependency-free. The separate parity CI workflow installs the
pinned upstream commit, then runs both. Randomized tests compare against the
actual upstream rules after each batch, including schema and document
mutations, and reopen the persistent database between batches.
