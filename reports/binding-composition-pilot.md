# Composition over addressable native query bindings (#127 / #134)

The fixed argument graph experiment (#141, #145) shows that a separate
identity projection can preserve downstream closure partitions when
witnesses or provenance change. This follow-up uses actual live native
row-query bindings as inputs rather than recreating each join inside
a traversal operator.

## Explicit interface and maintenance boundary

Each input names a binding and two required identity-column names.
Their declared exact structural types must equal the configured root
type. Reordering named columns is compatible; missing or wrongly typed
columns block even an empty result. A missing or blocked source blocks
the entire composition, rather than contributing an empty relation.
Diagnostics and source query/binding revision references remain
inspectable. A successful source retains its complete original witness
rows, including revision references and projected intermediate identities.

One input partition materializes the source manifest and witness rows
from the native query-result relation. A second projects identity pairs
per input; the kernel publishes their distinct union. A closure per
root consumes only pair adjacency plus global readiness. This is an
explicit projection from revision-specific rows to identity adjacency,
not a claim that witness revisions are irrelevant to all consumers.
A revision-only edit, loss of redundant witness, or loss of one input's
support must not reevaluate unchanged closures. When the source
interface is incompatible, pair and closure output is empty *and*
the status is blocked. No caller should treat those rows as an
affirmatively empty answer without checking status.

## Boundaries and next design questions

This is an opt-in project-owned fixed DAG over saved v6 bindings,
not native authoring of a composed query, arbitrary output schemas,
recursive definitions, or an optimizer. It deliberately does not
depend on the unmerged v7 anti-join pilot. Source definitions remain
authored in the native record; composition configuration is currently
in the versioned physical plan, not a first-class native definition.
The built-in query operator packages each binding's entire result in
one row: one changed witness can reevaluate that source partition.
Consequently the fixed per-argument benchmarks do not establish the
performance of this binding-based composition.

Tests compare exact raw revision-scan pair and closure sets and witness
identity/revision rows across three storage formats. Include compatible
column reorder, incompatible empty source, bound type change, source
withdraw/restore, redundant and last support, revision-only updates,
rollback/reopen and plan mismatch. Results pending Actions.

A native design should separate declared interface (names and types),
semantic relation identity (including explicit identity projection),
live definition revision and evaluation plan identity. It must reject
ill-founded dependency graphs and define what constitutes compatible
interface evolution, rather than treating an empty row set as proof of
compatibility. #134 should consider whether the current commitments
cover this requirement before adopting additional scope. No new
commitment standing or satisfaction assessment is implied.
