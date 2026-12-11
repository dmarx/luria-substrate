# Pilot gap review: issues #16–#22

Reviewed 2026-12-11 against main `6c452236f4aa1e5c00c24a5e4344f993bd6934c0`.
Pilots for issues #16–#22 merged as PRs #27–#33. All seven issues remain
open, and each ends at an owner review. This page compares each issue's
acceptance criteria with the evidence its pilot recorded. It also lists
the decision that would close or advance the issue.

This is a review aid and a work-planning document. The native record holds
standing and evidence (`python -m luria_substrate.project_record show CODE`).
The assessments below are one collaborator's reading and have not been
reviewed by the owner.

## What was re-verified for this review

- The standalone suite and the optional integration suite ran on main with
  the pinned reader `luria @ 6a9d836918445dae08bdeeaad90b2daa9b8c6bb8` and
  Clingo installed. 107 tests ran and passed, with none skipped. That
  matches the count reported in PR #33.
- The Nucleation sample pilots were not re-run. They need a pinned
  Nucleation checkout. The figures below come from the recorded
  observations (OBS-011–OBS-017) and their linked raw results.

## Summary

| Issue | Criteria status | Blocking item | Suggested disposition |
|---|---|---|---|
| [#16](https://github.com/dmarx/luria-substrate/issues/16) Field and vocabulary contracts | Met for the six- and eight-document samples, with unsupported cases reported | Owner review of the mapping and the unsupported cases | Review, then close. Carry the unsupported families into #20 |
| [#17](https://github.com/dmarx/luria-substrate/issues/17) Converse projection | Met at fixture and small-sample scale | None stated in the issue | Close. Carry corpus-scale cost into #19 |
| [#18](https://github.com/dmarx/luria-substrate/issues/18) Snapshot reconciliation | Met for one pinned rename pair; the mapping was independently checked against GitHub rename records | Owner review of the identity mapping | Review, then close. File the remaining open cases separately |
| [#19](https://github.com/dmarx/luria-substrate/issues/19) Native Nucleation benchmark | Partly met: measurement discipline is in place, but there is no representative replay yet | Owner review of sample fidelity and resource limits | Keep open. This is the next scaling step |
| [#20](https://github.com/dmarx/luria-substrate/issues/20) Governance parity matrix | Met for the scoped field families; most rule families are partial or unsupported | Owner acceptance of the matrix as the replacement scope | Keep open until the scope is accepted and the next families are chosen |
| [#21](https://github.com/dmarx/luria-substrate/issues/21) Churn and reclamation | Met for the bounded workload; production defaults unchanged | None beyond a separate default decision | Close. ADR-010 waits on #19 |
| [#22](https://github.com/dmarx/luria-substrate/issues/22) Changesets and checkpoints | Partly met: one-entry merge only | Owner review of the conflict policy (Q-002) | Keep open, or close with multi-entry merge as a follow-up |

## Per-issue detail

### #16 Field, vocabulary and standing translation (OBS-011)

**Established.** On the six pinned Nucleation documents and the eight-document
Luria sample:
- exact byte recovery (39,139 bytes);
- all 81 and 83 normalized field rows match;
- conditional readings match;
- held rows match Clingo;
- a counterfeit readback vetoes the import;
- a configured alias fixture passes.

**Gaps against criteria.**
- Native enforcement does not support LEAD priority bounds and defaults or
  LIT field groups. These are reported rather than invented.
- The pinned reader exposes no allowed-transition contract, so native
  transition policy is left unset.
- Explicit null metadata does not occur in the real samples. The
  fixtures cover it: `tests/test_native_import.py` has a multivalued
  vocabulary field with a duplicate (`choices: [two, one, two]`), an
  explicit `rank: null`, and empty or absent frontmatter. The #20
  adversarial fixture adds absent and null fields.

**Decision needed.** Is the mapping and its unsupported list acceptable?
ADR-009 was adopted after this pilot, which suggests most of this review
happened. Its promotion condition still asks for agreement on the
identity and field-contract reconciliation strategy before a Nucleation
sweep. This review informs Q-001.

### #17 Maintained typed and converse projection (OBS-012)

**Established.** The ImportRecord plan maintains direct and converse rows
per assertion. Empty receiver lookups are tracked. The mutation fixture
compares complete held sets against Clingo and against fresh rebuilds
after each of these changes:
- declaration removal and restoration;
- duplicate support;
- retraction;
- public-code edits;
- an endpoint restriction.

Assertion identity survives, and no targets are fabricated.

**Gaps.** Alias re-resolution from a changed source moved to #18, which
covers it. Corpus-scale maintenance cost is unmeasured and belongs in #19.

**Decision needed.** Close #17.

### #18 Successive snapshot reconciliation (OBS-013)

**Established.**
- Two pinned Nucleation snapshots were compared. Three temporary-to-permanent
  renames were checked against GitHub's rename records and the files'
  `formerly` keys.
- Identity is preserved and original bytes are recovered after reopen.
- Held rows match Clingo per snapshot.
- Retry is idempotent at head 2.
- Ambiguous or incomplete mappings, a stale lease and reused source refs
  are rejected.
- Reuse, split, merge and supersession are each exercised explicitly.

**Gaps.**
- The importer only works on a database it owns, with a ledger created by
  this version.
- Reconciling independently authored native edits is open.
- Migrating older ledgers is open.
- Corpus-scale cost is unmeasured.

The criterion "independently reviewed identity mappings" is met by the
external rename records only if owner review is not also required.

**Decision needed.** Review the three-rename mapping, then close. File
"reconcile against independent native edits" as a separate issue if it is
still wanted.

### #19 Native Nucleation benchmark and representative replay (OBS-014)

**Established.**
- 21 fresh-process runs on nested 8- and 24-document tiers compared JSON,
  compact and interned storage.
- Source and logical digests agree.
- Clingo verified the held sets before and after edits.
- FTS spans match an independent scan.
- A counterfeit source digest is rejected.
- Hardware, versions, raw JSONL and resource limits are recorded.

**Gaps against the issue's scope.**
- No representative or full-corpus replay has been run. 13,984 of 14,008
  documents remain outside the native import.
- Cache eviction pressure, longer churn, ontology edits, reconciliation
  latency, null metadata and unresolved targets are unmeasured.
- Peak RSS includes upstream parsing.

**Decision needed.** Approve the sample fidelity and resource limits,
then choose the next bounded scaling step. This issue is the
measurement path toward the ADR-008 and ADR-010 promotion conditions.

### #20 Governance rule coverage and replacement matrix (OBS-015)

**Established.**
- Conditional requiredness and prohibition, plus integer shape, type and
  bounds, are maintained as findings.
- Missing inputs produce explicit unknown rows.
- An opt-in candidate veto works.
- The complete scoped upstream finding sets match on both samples. Both
  sets are empty.
- The adversarial fixture matches six nonempty upstream rows.
- A document edit evaluated one document; a scheme edit evaluated three.

**Gaps.** The acceptance matrix in
[the governance pilot](native-governance-pilot.md) marks most families as
partial or unsupported:
- vocabulary admissibility;
- groups;
- unique fields;
- derived values;
- relation invariants;
- chains;
- patterns;
- prose and view checks.

Upstream bare-reference checking and view rendering exceeded 45 s each, so
their costs are not yet inventoried.

**Decision needed.** Accept, or amend, the matrix as the definition of the
replacement gate. That is the first half of ADR-008's promotion
condition. Then pick the next rule families, ideally by measured upstream
cost.

### #21 Churn and reclamation (OBS-016)

**Established.**
- Nine runs of 48 edits each were measured.
- Copy rebuild and the offline reachability sweep both preserve exact
  state, FTS text and ordered history.
- Captures and empty tracked reads survive.
- Collision, corruption and veto fixtures pass.
- The static compression and packed-history layouts reconstruct exact
  commit text.

**Gaps.**
- There is no online reclamation policy.
- Runtime codec cost and packed-history reachability are unmeasured.

Copy rebuild remains the supported path, and no default changed. That
matches the issue's "separate owner decision for default promotion".

**Decision needed.** Close #21. ADR-010's promotion condition requires
representative benchmarks, so it waits on #19.

### #22 Portable changesets and checkpoints (OBS-017)

**Established.**
- Applying a one-entry changeset is tested end to end:
  - it is bound to an exact base digest;
  - three-way review detects object, ontology, code, withdrawal,
    reference and capture-base conflicts;
  - each conflict needs an explicit keep-local or replace decision;
  - an immutable receipt records the decision;
  - publication is leased on head and digest.
- A checkpoint restore reproduces facts at every historical head.
- Tamper, veto, restart and capture fixtures pass.

**Gaps.**
- "Two independent branches merge without lost intent" holds only for
  one-entry changesets. Multi-entry merge is open.
- Same-object resolution is never automatic, which is by design.
- Checkpoints carry a full replay; nothing accelerates them.

**Decision needed.** Review the conflict policy under Q-002. Its
promotion condition, a three-way merge with a conflicting ontology or
revision case, appears to be demonstrated at one-entry granularity.

There is now a live test case. The pinned PRs
[#35](https://github.com/dmarx/luria-substrate/pull/35) and
[#36](https://github.com/dmarx/luria-substrate/pull/36) append journal
entries 17 onward. Any journal append on main will force them to rebase
or go through a changeset review.

## Suggested order of owner decisions

1. **Close #17 and #21.** Neither states a further gate.
2. **Review the #16 and #18 mappings and their unsupported cases.** This
   settles Q-001's translation report and ADR-009's remaining
   reconciliation strategy, and it unblocks scaling.
3. **Accept or amend the #20 matrix.** This fixes what "replacement"
   must cover under ADR-008.
4. **Approve the #19 sample and limits, then scale in bounded steps.**
   The resulting measurements feed both ADR-008 and ADR-010.
5. **Review the Q-002 conflict policy (#22).** Decide whether multi-entry
   merge is needed before the pinned documentation PRs return.

## Notes on this review

- No journal entry is filed for this review. A journal append now would
  conflict with the pinned PRs' entry 17, and the review records no
  decision. File observations once the owner decides.
- Every open issue's Collaboration section names
  `luria_substrate.project_record`. That path is correct on main and
  would change only if #36 merges.
