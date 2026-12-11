# Development roadmap

Status at the handoff baseline (2026-12-10; main
`6e2700b88aa1a9a55f71ad1cc8e2dbc37abe4b8b`).
This is a navigation/work-planning document, not a substitute for the native
record's standing and review conditions. Issues track work; native record
entries hold decisions and evidence. No assigned deadlines.

## Completed prototype increments

| Increment | Status / entrypoint |
|---|---|
| 1. Transactional keyed incremental kernel | Implemented; kernel.py, graph.py |
| 2. Legacy fact adapter and scoped Clingo parity | Implemented; [integration](luria-integration.md) |
| 3. Historical Nucleation replay | Measured at compatibility boundary; [replay](replay-benchmark.md) |
| 4. Persistent source contribution cache | Implemented; mixed ingestion benefit; [cache](source-cache.md) |
| 5. Native identities, revisions and relations | Implemented; [native record](native-record.md) |
| 6. Attributed text, selection, annotation and search | Implemented; [text](native-text.md) |
| 7. Reflective ontology and migration obligations | Implemented; [ontology](reflective-ontology.md) |
| 8. Incremental realization and capture | Implemented; [realization](incremental-realization.md) |
| 9. Explicit plan migration | Implemented; [migration](plan-migration.md) |
| Dogfood native collaboration record | Implemented; [project record](project-record.md) |
| 10. Native source importer | Eight-document pilot only; [import](native-import-pilot.md) |
| Storage detour | Static investigation, operational compact/interned layouts, read-cache ablation; [storage](storage-investigation.md), [compact](compact-store.md), [interned](interned-values.md), [read path](read-path.md) |

## Recommended next contribution

Start with [#16: native field/vocabulary/standing translation](https://github.com/dmarx/luria-substrate/issues/16).
The last storage detour delivered significant space savings and recovered
warm interned read overhead in a bounded workload. It is time to obtain
more realistic native data before committing to further storage engineering.
This is a recommended sequence, not an adopted policy or a prohibition on
small storage fixes. Review Q-001 and proposed ADR-009 first.

Use the existing small Luria pilot as a regression fixture, then select
a small heterogeneous Nucleation sample. Make each unsupported contract
and mapping ambiguity explicit. Review that mapping before corpus-wide
translation (GL-003). Do not make an opaque packed metadata field the
permanent replacement for native ontology. Avoid changing source files.

## Backlog and dependency ordering

| Track | Issue | Dependency / outcome |
|---|---|---|
| Import fidelity | [#16 Field and vocabulary contracts](https://github.com/dmarx/luria-substrate/issues/16) | First; review sample mapping |
| Import fidelity | [#17 Maintained converse projection](https://github.com/dmarx/luria-substrate/issues/17) | Coordinate with #16 predicate contracts |
| History | [#18 Successive snapshot reconciliation](https://github.com/dmarx/luria-substrate/issues/18) | Review identity policy; can begin alongside #16/17 |
| Phase 11 | [#19 Native Nucleation benchmarks](https://github.com/dmarx/luria-substrate/issues/19) | [Bounded native pilot](native-nucleation-benchmark.md); scope and resources reviewed before representative corpus replay |
| Phase 12 | [#20 Governance parity / acceptance matrix](https://github.com/dmarx/luria-substrate/issues/20) | [Scoped rule pilot and acceptance matrix](native-governance-pilot.md); owner reviews coverage and costs before replacement |
| Storage | [#21 Churn, reclamation, compression, history](https://github.com/dmarx/luria-substrate/issues/21) | [Bounded churn and reclamation pilot](storage-churn.md); production format changes need separate review |
| Phase 14 | [#22 Semantic changesets and checkpoints](https://github.com/dmarx/luria-substrate/issues/22) | [Changeset review and checkpoint pilot](semantic-interchange.md); owner reviews conflict policy before expanding |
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

- Native record ADR-008, ADR-009 and ADR-010 remain Proposed at baseline;
  Q-001 and Q-002 remain open. Use show to inspect their actual promotion
  conditions. A merged issue implementation is not automatic promotion.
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
