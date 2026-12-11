# Structured publication

Export a coherent native journal snapshot into optional Arrow IPC or Parquet logical tables, alongside the Markdown and agent context outputs.

    python -m pip install '.[columnar]'
    python -m luria_substrate.project_record publish PUB-RECORD --format arrow --format parquet --output /tmp/record-columnar
    python -m luria_substrate.project_record verify-publication /tmp/record-columnar

Use a fresh destination. The bundle manifest identifies its source head and journal digest, renderer, schema version, logical digest and exact output hashes. The columnar files are derived read-only projections, not a recovery format or a second knowledge authority. The native journal remains authoritative; checkpoints retain their distinct recovery guarantees.

For the tested schema, fidelity boundaries, independent DuckDB examples, reproduction commands and measured results, see the [structured publication report](../reports/columnar-publication.md). See also the [raw benchmark measurements](../reports/columnar-benchmark-results.jsonl).

## Scoped analytical output

    python -m luria_substrate.project_record publish PUB-INTERCHANGE --format text --format parquet --output /tmp/interchange

The native scope selects the same governing, evidence and document material
as the text output. Scoped tables use selected_* names, and explicitly
export selected revisions and occurrence provenance, not all history or
all current relations. Source offsets refer to each unwrapped view, not
the assembled context. References in exact payloads may point outside the
selection. This is a derived projection, not a graph-closed package,
recovery format, or confidentiality/access-control filter.
