---
number: 17
title: Development roadmap
status: Current
slug: roadmap
section: start
---

# GUIDE-017: Development roadmap

This document maps implementation and evidence. The
[native governance view](../../docs/governance.md) supplies the live decision
standing, and the [issue tracker](https://github.com/dmarx/luria-substrate/issues)
supplies current work status.

## Completed prototype increments

| Increment | Status / entrypoint |
|---|---|
| 1. Transactional keyed incremental kernel | Implemented; kernel.py, graph.py |
| 2. Legacy fact adapter and scoped Clingo parity | Implemented; [integration](../../docs/luria-integration.md) |
| 3. Historical Nucleation replay | Measured at compatibility boundary; [replay](../../docs/replay-benchmark.md) |
| 4. Persistent source contribution cache | Implemented; mixed ingestion benefit; [cache](../../docs/source-cache.md) |
| 5. Native identities, revisions and relations | Implemented; [native record](../../docs/native-record.md) |
| 6. Attributed text, selection, annotation and search | Implemented; [text](../../docs/native-text.md) |
| 7. Reflective ontology and migration obligations | Implemented; [ontology](../../docs/reflective-ontology.md) |
| 8. Incremental realization and capture | Implemented; [realization](../../docs/incremental-realization.md) |
| 9. Explicit plan migration | Implemented; [migration](../../docs/plan-migration.md) |
| Dogfood native collaboration record | Implemented; [project record](../../docs/project-record.md) |
| 10. Native source importer | Eight-document pilot only; [import](../../docs/native-import-pilot.md) |
| Storage detour | Static investigation, operational compact/interned layouts, read-cache ablation; [storage](../../docs/storage-investigation.md), [compact](../../docs/compact-store.md), [interned](../../docs/interned-values.md), [read path](../../docs/read-path.md) |

## Backlog and dependency ordering

| Track | Issue | Dependency / outcome |
|---|---|---|
| Import fidelity | [#16 Field and vocabulary contracts](https://github.com/dmarx/luria-substrate/issues/16) | First; review sample mapping |
| Import fidelity | [#17 Maintained converse projection](https://github.com/dmarx/luria-substrate/issues/17) | Uses the translated predicate contracts |
| History | [#18 Successive snapshot reconciliation](https://github.com/dmarx/luria-substrate/issues/18) | Review identity policy alongside relation projection |
| Phase 11 | [#19 Native Nucleation benchmarks](https://github.com/dmarx/luria-substrate/issues/19) | [Bounded native pilot](../../docs/native-nucleation-benchmark.md); scope and resources reviewed before representative corpus replay |
| Phase 12 | [#20 Governance parity / acceptance matrix](https://github.com/dmarx/luria-substrate/issues/20) | [Scoped rule pilot and acceptance matrix](../../docs/native-governance-pilot.md); owner reviews coverage and costs before replacement |
| Storage | [#21 Churn, reclamation, compression, history](https://github.com/dmarx/luria-substrate/issues/21) | [Bounded churn and reclamation pilot](../../docs/storage-churn.md); production format changes need separate review |
| Phase 14 | [#22 Semantic changesets and checkpoints](https://github.com/dmarx/luria-substrate/issues/22) | [Changeset review and checkpoint pilot](../../docs/semantic-interchange.md); owner reviews conflict policy before expanding |
| Text/realization | [#23 Passage reuse and richer queries](https://github.com/dmarx/luria-substrate/issues/23) | Driven by actual manuscript/prompt/annotation needs |
| Phase 13 | [#24 Agent integration and mutation broker](https://github.com/dmarx/luria-substrate/issues/24) | Prototype using dogfood; enforce external security before giving agents write access |
| Operations | [#25 Recovery and deployment](https://github.com/dmarx/luria-substrate/issues/25) | Before real deployment/cutover; can proceed independently |

Longer-term exploration includes recursive rule evaluation, richer access
subscriptions (range/interval), dynamic connectivity, specialized dependency
indexes, persistent piece trees and NLP annotations, columnar exports and
alternative backends. These are opportunities rather than requirements to
implement all at once. File narrower issues when evidence identifies a
specific need. Do not restart KV-cache optimization.

## Review gates

- Consult [current decision standing](../../docs/governance.md#standing)
  and use `project_record show` to read promotion conditions.
- Current JSON format remains default; compact and interned are opt-in.
  Select based on measured workload, compatibility and memory, not a single
  warm benchmark. See OBS-007–009.
- Preserve current and historical source material and semantic history
  during changes. Compare complete logical results to fresh evaluation
  and an independent oracle where available. Record failures as evidence.
- A native full-corpus benchmark is not full lint parity. A full lint
  replacement and a production/security-ready service are separate gates.

When completing an issue, update the native record with evidence, link the
PR and issue, and revise this roadmap if sequencing materially changes.
