---
number: 16
title: Requirements and acceptance boundaries
status: Current
slug: requirements
section: start
---

# GUIDE-016: Requirements and acceptance boundaries

This is a handoff map of the design intent, not an independent policy store.
The native project record is authoritative for adopted decisions, rationale,
standing, evidence and open questions. Run:

    python -m luria_substrate.project_record context
    python -m luria_substrate.project_record show ADR-008
    python -m luria_substrate.project_record show ADR-009
    python -m luria_substrate.project_record show ADR-010

See [current standing](../../docs/governance.md#standing) for these decisions.
Implementation PRs supply evidence for their promotion conditions.
Requirements below distinguish established contracts from intended extensions.

## Purpose and motivating workload

Luria steers human/agent collaboration through explicit shared knowledge.
The substrate is an embedded native knowledge database for that purpose,
not simply a faster Markdown parser, vector store or generic graph database.
Nucleation and anthology-of-the-sota are motivating records; Luria itself
provides legacy semantics, and substrate's own native record is the first
dogfood consumer.

The long-term goal is to support attributable research and engineering
knowledge, independently evolving ontology and standing, incremental
governance, and reproducible context assembly and manuscripts. Workloads
include relations between ideas, long-form documents with shared passages,
overlapping annotations, repeated agent prompt construction, corrections,
and ontology changes that split/fuse concepts rather than merely rename them.

## Established semantic requirements

| Area | Contract | Record anchors |
|---|---|---|
| Authority | Stable semantic identities distinct from mutable codes and physical handles. Preserve immutable revisions, explicit lifecycle events, actor and rationale. | DP-002, DP-011 |
| Assertions | Relations have independent identity and support; asserted versus derived edges are distinct. Retraction of one support must not remove another. | DP-005, DP-007 |
| Computation | Each committed derived state equals fresh evaluation on identical base facts and definitions; tracked access paths include empty reads. Consolidate net deltas before downstream propagation. | DP-004, DP-009, DP-010 |
| Transactions | Atomic base, history, derived state and search changes; optimistic expected-head lease; candidate validation and rollback. | ADR-003, ADR-004 |
| Ontology | Definitions are versioned knowledge; represent transformations and review obligations without silently reassigning old instances. Standing is not withdrawal; findings are not automatic deletion. | DP-008, ADR-004 |
| Text | Preserve material, attribution, occurrence and revision separately; half-open Unicode code-point selectors, overlapping annotations, historical source maps, search across piece boundaries. | DP-011, ADR-005 |
| Realization | Mutable live views versus immutable captures; source revisions and query membership pinned for actual artifact use; provenance-only changes can affect freshness. | ADR-006 |
| Migration | Explicit verified copy, exact authoritative history retained, derived state rebuilt; old source remains intact until explicit cutover. | ADR-007 |
| Collaboration | Native journal is the Git authority for this project's record; no independently maintained policy copies. Distinguish adoption, evidence and proposals. | ADR-001/002, GL-001/004/005 |

## Desired capabilities still requiring implementation/review

- Import selected legacy corpora faithfully, preserving original bytes and
  parsed authored/interpreted metadata separately from native assertions.
  Compile more of the actual schemes, enum vocabularies, contracts and
  governance; resolve references without inventing targets. Reconcile identity
  across snapshots, code changes, and ambiguous matches. Q-001 / ADR-009.
- Generalize reusable passage identities, stand-off annotation and query/view
  selection where use cases justify it. Keep provenance even when wording is
  identical. The current piece list, pinned selectors and exact-type query
  language are a starting point, not a final editor or query language.
- Provide reliable scoped incremental lint/validation and a measured
  acceptance matrix against independent upstream outputs. User review is
  separate from computed integrity and contract findings. ADR-008.
- Evaluate physical layout and caching using real native workloads and
  representative mutations. Preserve semantics across format changes.
  Compression, packed history and online reclamation are not yet adopted.
  ADR-010, OBS-006–009.
- Portable semantic changesets/checkpoints and explicit three-way conflicts
  for collaboration. Columnar exports may be useful derived views (Arrow/
  Parquet), not an additional authority. Q-002.
- Agent integration: assemble task context and prompts from native reusable
  material, capture exactly what was sent, record tool/model provenance,
  and expose constrained, reviewable mutation proposals through a trusted
  broker. Keep editable context separate from externally enforced immutable
  invocation/transcript evidence. A human must be able to inspect and steer
  changes without reconstructing private agent memory.

## Operational intent and non-goals

Python 3.11+ and SQLite are deliberate current choices. No runtime package
dependencies for native use; FTS5 is required for text plans and dbstat for
physical profiling. Upstream Luria/Clingo are optional import/oracle
dependencies. Prefer existing durability over building a page engine.
The original deployment context is a personal homelab (local inference,
Docker Compose, controlled tools); no container service, remote API,
authenticated actors or enforcement broker ships today.

This API is trusted embedded Python, not an isolation boundary. An agent
with direct filesystem/SQLite/shell access can bypass semantic validation.
Deployment needs external permissions, scoped network and credential
access, separate writer authority and audit controls. MCP/OpenAPI or other
tool transports are integration options, not required architecture.
KV-cache optimization was explicitly dropped from the project scope.
Do not assume a vector database, a new storage engine, or a general
recursive differential engine is necessary.

## Acceptance before replacement

These are proposed evaluation gates derived from Q-001 and ADR-008/009/010,
not an assertion of current readiness or numeric SLA:

1. Review a representative real-source mapping, including unsupported
   declarations, historical and unresolved references; byte recovery and
   exact scoped semantics independently verified.
2. Demonstrate successive native observations/edits without losing history,
   identity, attribution, or required derived results. Test adversarial
   cases, negative reads, concurrent lease failure, rollback and restart.
3. Define a parity matrix for needed lint families, views and failure
   behavior. Compare complete results, not just counts; enumerate gaps.
4. Benchmark pinned native Nucleation workloads (cold import, local edits,
   ontology changes, reopens, search, churn, memory, disk and WAL), with
   repeated measurements and explicit resource limits. Measure the real
   corpus before choosing format defaults or claiming full-scale benefits.
5. Validate backup/restore and migration cutover, then integrate the first
   controlled agent workflow. Owner decides acceptance and promotion.

See [roadmap](../../docs/roadmap.md) for work ordering and [handoff](../../docs/handoff.md) for
entrypoints and baseline evidence. The project has no production SLA or
release commitment at this stage.
