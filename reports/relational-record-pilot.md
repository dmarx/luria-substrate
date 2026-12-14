# Relational knowledge record: independent replay experiment

**Pilot, not a proposed replacement yet.** The experiment uses the native
journal at head 127 (Git 9ec678caaf147fa4e20f800e3269ad236cb091f9) as the common input and
[FancyDoc bf38871](https://github.com/dmarx/fancydoc/tree/bf38871ba6cbe5fa833b94ebb4416b72812db3f8) for
attributed material operations. Its purpose is to investigate what remains
after removing the generic incremental tuple storage and scheduling layer.

## Design

The project-only prototype reads the existing journal through its envelope
and hash-chain reader, then independently applies the command history to
ordinary SQLite tables. It does not instantiate the native Record or
Transaction to compute its state. It treats the journal as trusted and
previously validated; it is not a general authoring or validation API.
No journal authority changes. No runtime dependency for ordinary Substrate.

- Identity and immutable revision tables, explicit heads, commits and events.
- Revision columns for code, type, standing, lifecycle and relation endpoints.
- JSON for remaining authored properties and extension payloads, not a generic
  tuple pool. Fragments and placement descriptors have separate normalized
  storage; revision membership references immutable descriptors. No duplicate
  fragment body in revision payload.
- Ordinary SQL indexes and on-demand projections, distinct assertion edges,
  typed membership and recursive reachability with absence tests.
- FancyDoc resolves the same original UUIDs, revisions and placements into
  attributed sequences. The adapter directly implements its read protocol;
  it does not require a second store or a second transaction authority.

## Discriminating comparison

The dedicated workflow exercises duplicate assertion support, withdrawal,
restoration, code swaps, cycles, historical retrieval and rollback after a
new fragment write. The frozen project comparison independently replays
both implementations; compares every object's full history, selected
historical lookups, material text and source correspondence, eight current
projections, all represented type/standing combinations, and a bounded
decision-reachability/evidence-gap query against independent graph expansion.
It also verifies a file-backed relational reopen.

Two position-reversed in-memory replay timings are diagnostic. The native
implementation eagerly maintains much more than the relational experiment;
replay speed differences cannot establish equal-capability superiority.
File size is only reported for the relational store, not a matched storage
benchmark. The experiment does not measure full Nucleation scale.

## Observed results

[Dedicated CI run 49367169117](https://github.com/dmarx/luria-substrate/actions/runs/49367169117)
on the implementation commit 131223bccb2f2e95c4725811b0b8524ebde0b1e3 passed both synthetic
counterexample fixtures and all three complete comparisons (two in-memory
replays and a file-backed relational reopen). The [raw result](relational-record-pilot-results.json)
records the exact counts and timings.

| Compared observable | Count |
|---|---:|
| Native identities | 1779 |
| Historical revisions | 1910 |
| Fragment and composition revisions | 525 |
| Unicode code points | 2515050 |
| Exact source spans | 2598 |
| Rows across eight current projections | 5601 |
| Type/standing membership checks | 54 |
| Decision roots | 13 |
| Evidence-gap pairs | 23 |

All compared values agreed. The reopened relational DB was
4210688 bytes. Native replay took
8.714 and 8.825 seconds;
relational replay took 0.239 and 0.230
seconds in reversed order on the same worker. Both in-memory timings include
journal envelope reading and materialization, not the comparison, final
project policy check, or file-backed replay. The roughly 36–38x time ratio
is an observed difference between unequal-capability implementations,
**not a matched-capability speedup**. It motivates isolating costs of required
validation, findings, views, indexing and eager maintenance in future
matched experiments. It does not establish that all those costs are avoidable.

## Limits

No general ontology constraint evaluation, migration obligations, query
language interpreter, live view/capture evaluator, maintained findings,
FTS, publication, reconciliation, durable writer protocol or project policy
enforcement in the prototype. Authored definitions and historical capture
payloads survive replay; preserving their data does not implement their
behavior. The direct relational reader provides no host snapshot API or
security boundary. The schema and replay path are experimental. No proposed
replacement, new production backend, or requirement-fulfillment assessment.

The experiment's report and tests are in this PR; native evidence registration
must follow on the actual current journal head, since outstanding PRs #179
and #180 are both based on head 127. Do not mechanically merge native JSON
or fabricate a new journal entry before observing verification results.
