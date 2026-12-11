---
number: 6
title: Native governance pilot and acceptance matrix
status: Current
slug: native-governance-pilot
section: integration
---

# GUIDE-006: Native governance pilot and acceptance matrix

This issue [#20](https://github.com/dmarx/luria-substrate/issues/20) increment
maintains selected imported field-contract findings. The scope uses
[ADR-008](../../docs/project-record.md) as a proposed acceptance gate. Owner review
and representative replay remain open.

## Rule behavior

The opt-in `GovernanceRecord` compiles imported field contracts per scheme
and maintains findings per composition. The supported rules are conditional
requiredness and prohibition, and integer scalar shape, type and inclusive
bounds. Required integer fields also report a missing value. A condition
reads a declared default when the pinned reader does. It does not write a
default into the document.

The rules use preserved interpreted metadata and current native standing.
Edits to a separate native field assignment leave the imported interpretation
available as evidence. An authored null and an absent field remain
distinguishable in source recovery. Either can leave a conditional obligation
unfulfilled. A missing or unreadable interpreted mapping yields
`unknown-interpretation`. A status-dependent rule yields `unknown-standing`
when no live scheme term represents a supplied source standing. A genuinely
absent source standing is a known empty reading. Unknown rows are linked to
the affected document and can be rejected by the same candidate policy as
findings.

The type compiler reads field declarations through tracked field properties.
Each composition reads the compiled contract and its interpreted property
through tracked lookups. Missing input is observable. Supplying a missing
property can retire its finding. A scheme definition change invalidates its
members' evaluations. The import keeps original bytes, source metadata and
reference evidence even when a legacy rule reports an issue.

Structural validation already rejects malformed native operations. Use
`record.governance_findings()` for the separate legacy finding rows.
The default import records them. Callers can explicitly pass
`validate=require_governance_clean` to a transaction or an import to veto
a candidate with findings or unknowns. Native `strict=True` continues to
apply the native ontology policy. Human judgment remains necessary for
changes to scope, waivers, standing policy and promotion.

## Acceptance matrix

| Family | Classification in this pilot | Evidence or remaining comparison |
|---|---|---|
| Native identity, revision and text integrity | Structural rejection | Existing native suites, candidate rollback and exact source-byte recovery |
| Conditional requiredness and prohibition | Finding or explicit unknown | Complete normalized rows from upstream `contract.violations`; exercise absent and null fields, default-triggered obligations and standing qualifiers |
| Integer cardinality, type and bounds | Finding | Complete normalized integer rows; reject the counterfeit list, boolean and out-of-range value in the adversarial fixture |
| References and converses | Maintained projection with explicit source-resolution states | Exact held tuples against Clingo. The full reference lint, required prose explanation and remote verification remain separate |
| Vocabulary admissibility, unconditional nonblank obligations, group rules, unique fields and derived-value lint | Partial native constraints or unsupported legacy rules | Review full finding rows before making these families a replacement gate |
| Relation invariants, chains, patterns and reliance | Partial compatibility evidence | Compare complete rows and relevant exception policies in the native plan. Compatibility tests exercise selected relations, patterns and chains |
| Repository layout, prose citations, anchors, rendered view consistency and history conventions | Source or rendered-output checks | Inventory dependency and invalidation behavior. Generated views and prose checks remain outside this pilot |
| Waivers, replay acceptance and promotion | Discretionary owner review | Review unsupported outputs and measured costs before replacement or adoption of ADR-008 |

The oracle calls the pinned upstream evaluator and maps its scoped diagnostics
to `(code, field, rule)`. It compares complete sets for those categories.
Prose, diagnostic ordering and categories outside the table remain with
upstream. The adversarial fixture independently expects all six rows and
fails if any guard is missing. It demonstrates candidate rollback, one
reevaluation on a document edit, three on a scheme edit, and exact finding
reconstruction after reopen and copy rebuild.

## Cost inventory

A single read-only timing per family on the pinned Nucleation checkout
used Python 3.12.14, fresh processes, a 45-second wall limit and the issue
[#19 Cloud machine](https://github.com/dmarx/luria-substrate/issues/19). Config loading occurred before each timer. These are
individual check timings. A complete lint run may share caches and rendered
outputs.

| Upstream operation | Observed time | Pilot implication |
|---|---:|---|
| `lint.check_contracts` | 3.24 s | Whole-record pass. Selected rules have an available oracle and local document or scheme inputs |
| `lint.check_frontmatter` | 4.34 s | Source parsing and authoring conventions remain on the legacy side |
| `lint.check_unique_fields` | 0.57 s | Cross-document reads require an explicit index design and adversarial duplicates |
| `lint.check_bare_refs` | 45 s timeout | Expensive prose pass. Profile separately with citation scan and link/anchor dependencies |
| `lint.builder.outputs(skip_broken_views=True)` | 45 s timeout | Shared view rendering is a distinct workload. Characterize dependent views before translation |

The two timeouts have no completed measurement. The scoped contract rules
come first because equivalent local inputs, independent output checks and
tracked absence are already available. Prose scans and rendering merit
further profiling. These timings do not estimate end-to-end savings.

## Run the pilot

Install the pinned Luria reader and use the source commands in the
[import guide](../../docs/native-import-pilot.md). Add `--governance` to the import
command. The CLI compares the exact scoped upstream findings before
publishing the SQLite file. Reconciliation uses the same flag for a
governance database. The regular import plan remains available.
For an existing database, use explicit copy migration:

```sh
python -m luria_substrate.migration old.db governed.db --target governance
```

Open the output with
`from luria_substrate.import_governance import GovernanceRecord`.
Migration reconstructs maintained findings from native history. It does
not rerun the upstream oracle without the source checkout.

The eight pinned Luria documents matched with zero scoped findings on
eight conditional readings. The [24-document Nucleation tier](../../docs/native-nucleation-benchmark.md)
matched with zero scoped findings on 26 conditional readings.
The synthetic fixture exercises the nonempty findings and unknowns. The
pinned checks also retained exact source bytes and matched all three Luria
and 13 Nucleation held tuples. No full native corpus lint was run.
