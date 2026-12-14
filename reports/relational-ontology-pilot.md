# On-demand reflective ontology experiment

Experiment: compare the normalized relational pilot with the native ontology
projections at every committed prefix of the frozen head-127 journal.

## Design and scope

A single SQL statement reads a coherent candidate/current snapshot of
identity, standing, type, lifecycle, properties, endpoints and authored
definitions. A small pure evaluation constructs all nine native ontology
projection shapes: definition, liveness, vocabulary membership, assignments,
contract findings, transformation participants, migration sources, migration
decisions and revision-pinned migration obligations. No generic query
language, cache, maintenance subscriptions or operator plan.

Definitions and assignments remain inspectable when their contracts are
retired or invalid. A migration review is not a finding waiver. The optional
candidate policy checks standing transitions as event constraints and can
reject current findings in strict mode. It runs within the existing SQL
write transaction, so vetoes roll back semantic and material changes together.
Default trusted replay remains permissive. This is not a general authoring
validator: malformed definition shapes, structural reference integrity,
capture provenance and migration decision authorization are outside the
experimental policy. Native history remains authoritative.

## Verification method

Compare all nine projections after each of 127 native commits, not just
the final (clean) project state. Synthetic fixtures specify expected
nonempty findings and obligations, changing absent dependencies, retired
contracts, overlapping assignment axes, reviewed and reopened obligations,
event constraints and rejection after material writes. Native maintained
results provide a comparison oracle; explicit expectations distinguish
counterfeits even when the project history contains no findings.

Measure on-demand evaluation and native cached projection reads separately.
The work differs; no fair end-to-end speedup claim. The one-pass timings
are diagnostic, not replicated performance evidence. No new native
transaction or default runtime dependency; observations must be registered
against the actual integrated journal head after verification.

## Observed results

[Dedicated run 49368422041](https://github.com/dmarx/luria-substrate/actions/runs/49368422041) on 3a75d99b5989843a970ba8c64420203a6e6642a7 passed two relational and four ontology synthetic tests, the baseline replay comparison, and all 1143 exact projection comparisons across 127 native prefixes (144,109 rows counted across prefixes). See [raw results](relational-ontology-pilot-results.json).

The final state has 68 authored definitions, 703 assignments, 1764 live objects, 6 transformation participant rows and 14 vocabulary membership rows. There were no findings or migration obligations at any project prefix; the four synthetic fixtures are essential nonempty counterexample coverage, not evidence of real-project nonempty workload performance.

| Diagnostic | Median per prefix | Sum over 127 prefixes |
|---|---:|---:|
| Native read of nine maintained projections | 1.568 ms | 0.230 s |
| Fresh on-demand evaluation of nine projections | 5.347 ms | 0.791 s |
| Relational replay with transition policy (excluding on-demand projection evaluation) | 6.253 ms | 0.950 s |

These sequential timings are not paired repeated measurements of equal work: native query reads exclude maintenance at commit, while the on-demand evaluator computes its entire nine-projection result. They establish a bounded cost observation and motivate a matched end-to-end maintenance-policy experiment with nonempty findings and realistic access patterns. Strict finding veto is separately tested, not included in replay timings. No claim that incremental maintenance is unnecessary at larger scale.
