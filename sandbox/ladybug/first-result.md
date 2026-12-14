# First baseline result (#175)

[Run 49232176239](https://github.com/dmarx/luria-substrate/actions/runs/49232176239)
passed at 37d6ac97. Luria exported 14,031 documents, 251,318 field values,
26,222 edge rows, 206,779 citations and 634 journal entries. All exported
edge endpoints were local in this snapshot. Graph import retained all
document/body/frontmatter, edge and field rows exactly. Citations and
journals were not projected. Exact independent query parity across
warmup and ten paired rounds: 348 argument pairs, 109 premise triples,
41 undercut triples and 265 ranked leads. Warmup times are not estimates
of warm medians. The original backlog digests differed because numeric
priority was serialized as int vs float despite numeric tuple equality;
normalize numeric values in the next run. Artifact 16725379789 holds
raw measurements. No conclusion about engine superiority or incremental
maintenance.

Follow-up: indexed SQL control plus status-only edit, restoration and
rollback on the real graph. Keep original export unchanged. Measure
transaction and on-demand query cost separately. Sparse cost is a
component of the full trace, not independently timed. No native
semantic authoring, assertion support edits or historical review parity
yet. Next native projection B/D is still required.
