# Research and evaluation reports

This directory contains empirical investigations, pilot findings, benchmarks
and the raw measurements supporting them. These are historical evidence,
not necessarily current operating instructions, adopted decisions or promises
of production readiness. Use [documentation](../docs/README.md) for the
maintained guides and the [native project record](../docs/project-record.md)
for authoritative decisions, standing, evidence and review conditions.

| Report | Supporting data |
|---|---|
| [Historical normalized replay](replay-benchmark.md) | Reproduction commands and pinned sources in report |
| [Native import and reconciliation pilot](native-import-pilot.md) | Pinned source inputs and comparisons in report |
| [Native governance pilot](native-governance-pilot.md) | Acceptance matrix and measured scope in report |
| [Native Nucleation benchmark](native-nucleation-benchmark.md) | [JSONL measurements](native-nucleation-benchmark-results.jsonl) |
| [Physical storage investigation](storage-investigation.md) | Measured results in report |
| [Read-path profiling](read-path.md) | Measurements and reproduction in report |
| [Storage churn and offline reclamation](storage-churn.md) | [JSONL measurements](storage-churn-results.jsonl) |
| [Structured publication: Arrow and Parquet](columnar-publication.md) | [JSONL measurements](columnar-benchmark-results.jsonl) |

## Conventions

Keep reproducible commands, source revisions/digests, versions, assumptions,
limits and raw observations with the report. File substantive observations
in the native record. Do not silently rewrite historical results when
implementation or policy changes; append a dated correction or publish a
new report. Usage and design guides belong in docs; reports may contain
reproduction commands without becoming the usage guide.

Older journal entries and issues may mention the original docs paths.
The Markdown forwarding pages preserve those navigational links. Raw
measurement files now live here under their original basenames, with
unchanged Git blob contents. The [pre-move tree](https://github.com/dmarx/luria-substrate/tree/633a3d7679768950e6b901b0a68ae12e97099c42/docs)
preserves the old paths and exact historical evidence; immutable journal
transactions have not been edited.
