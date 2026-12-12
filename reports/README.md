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
| [Relationship-derived query types](query-reachability.md) | [JSONL measurements](query-reachability-results.jsonl) |
| [Delegated query evaluation and invalidation](delegated-queries.md) | [JSONL measurements](delegated-queries-results.jsonl) |
| [SQLite query pilot](sqlite-pilot.md) | [Paired JSONL measurements](sqlite-pilot-results.jsonl) |

## Conventions

Keep reproducible commands, source revisions/digests, versions, assumptions,
limits and raw observations with the report. File substantive observations
in the native record. Do not silently rewrite historical results when
implementation or policy changes; append a dated correction or publish a
new report. Usage and design guides belong in docs; reports may contain
reproduction commands without becoming the usage guide.

Use commit-pinned links for historical evidence and update current links when
moving or deleting files. Git retains previous paths; do not retain forwarding
pages simply to preserve old links.
