# Nucleation query workload inventory (#125)

Pinned source: [Nucleation 8c02008](https://github.com/dmarx/nucleation/tree/8c02008f6044ffd7e10cb9337726b4428e4ce72a).
Motivation: GOAL-008–010, REQ-026–036 (#124); workstream #135.
This is a project-owned experiment inventory, not a native policy or a claim of
satisfaction, source mapping completeness, or replacement readiness. The native
record owns the commitments. The first comparison runs directly over source
frontmatter and generated upstream pages, without using the substrate
evaluator. Subsequent native implementations must be compared independently.

## Patterns and chains

| Consumer | Logical output and discriminating semantics | Native work |
|---|---|---|
| current_account_on_superseded_claim / current_account_on_superseded_account | (s,c) or (s,p) typed integrates edges, Current vs Superseded; status-only edit | #126 #132 |
| inverted_premise / inverted_ground | (c,p) or (c,t), Active vs Proposed, rests_on vs grounds; report/acknowledgement distinct from match | #126 #132 |
| answered_but_open / answered_but_open_reading | (q,c) or (q,t), reverse answers, Open vs Active | #126 #132 |
| read_but_unreached / read_but_unfetched / read_but_unreviewed | (n,l), Read note vs respective LIT standing, Skimmed excluded | #126 #132 |
| supersedes_claim | (c,p) exact CLAIM endpoints, excludes cross-scheme supersession | #126 #127 |
| argued_from | (c,g,p) witness triple, g not Rejected; (c,p) projection; last eligible witness removal | #126 #127 |
| argued_for / argued_for_undercut | (c,g), (c,g,u); no rejection filter, preserve intermediate ARG and prefix outline, one g can conclude multiple c | #126 #133 |
| lineage | LIT extends/corrects, compared_against siblings, tags invariant | #127 #129 |
| theory | THEORY extends/corrects, tags invariant, standing facet | #127 #129 |
| argument | CLAIM rests_on union projected argued_from, line invariant; preserve ARG witness | #127 |
| revisions / term-revisions | same-scheme supersedes edges, oldest-first outline; revision chains distinct from native immutable revisions | #127 #133 |

## Materializations

| View | Logical selection (not renderer) | Native work |
|---|---|---|
| current-account | Current or Proposed syntheses; integrates nested accounts; primary line, cross-line references; independent component statuses, empty lines | #127 #129 #133 |
| readings-by-line | active THEORY; reverse grounds/reported_in/draws_on plus corroborates/bounds/answers/bears_on; distinct eligible users, first lines, zero-user/zero-line cases, grouped counts | #128 #129 #130 |
| style-guide | in-force vs Proposed ADR tagged style; selected Decision passage with source correspondence | #129 #133 |
| backlog / backlog-index | Open LEAD by method or agent delegation, default 50 priority, urgency rank, code tie, top15/top10, per-method counts | #129 #130 #131 |
| line / work (shared map) | per-vocabulary membership; different retired filtering, transitive reliance, distinct neighbors, implied primary line, exceptions, threshold and sort, nested accounts | #127 #128 #129 #130 #131 #133 |
| works | vocabulary-driven counts by standing and existence of EXEC, including zero groups | #129 #130 |
| dialectic | union direct objection/ARG undercut/THEORY denial, witness notes; roots, rootless cycles, repeated occurrence references; denials section separately | #127 #133 |
| brief / briefs-index | per-term template/role assembly, standing instructions; not a request for arbitrary authored Jinja execution | #133 (scope review) |

## Initial independently checkable workloads

- Source scan of ARG.concludes, CLAIM.undercuts and ARG.rests_on against
  present CLAIM endpoints. Compare complete pair/triple sets with the pinned
  arguments-by-conclusion page (348/41 reported matches). The separate
  argued_from witness rows are an independent expected result for #126, not
  a verified upstream chain parity claim. Real example ARG-026 is Rejected,
  concludes multiple claims and is undercut by CLAIM-232 and CLAIM-233.
  It belongs to the outline but not eligible argued_from steps.
- Rank agent-delegable Open leads by priority/urgency/code, compare exact
  published top 15 and total count (265 reported). This is not complete
  method-group or full-rank upstream parity.
- Readings-by-line first-line attribution: independent raw-field scan and
  headline counts as a diagnostic, not full semantic comparison. Distinguish
  user without a line from no user at all; account for converse
  materialization/legacy normalization before claiming row-level parity.
- Counterexamples: duplicate premises, two arguments supporting one pair,
  rejected argument still visible, last support gone, equal-cardinality
  counterfeit tuple, rank tie/default/boundary, reordered primary line,
  zero users. These are oracle-level fixtures, not yet substrate mutations.

Run with an exact Nucleation checkout and optional PyYAML installed:
`python -m project.nucleation_query_workloads /path/to/nucleation results.json`.
The command records source hashes and exact comparison differences; tests
for the oracle itself run without PyYAML. Keep large evidence artifacts out
of the source tree. No package runtime dependencies added.

## Open design pressure

The outline demonstrates that a projected pair is insufficient to explain
which intermediate argument was matched, and a rejected argument is not
globally invisible. Use consumer-declared eligibility and witness projection,
not a default filter on all traversals. The reading template distinguishes
first line, no line, no user and retired user. Preserve these differences
in #128/#129. Current commitments cover those distinctions; #134 should
investigate discoverable row schemas, typed composition compatibility and
query explanations when the first native relational interface exists.


## Follow-up: complete published grouped rows (#128/#129/#130)

The first run (49066890711) established only reading headline counts. The
follow-up independently compares each published (line, THEORY code,
distinct user count), the full vocabulary count table including zero groups,
and every no-line reading/topic tuple. The source oracle retains exact user
identities separately, since the published page does not list them. For
works, compare every work key, eligible claim count, Active claim count,
all ARG count and existence of EXEC, including zero groups. These counts
have different eligibility rules; a Rejected ARG or Superseded EXEC is not
implicitly removed. A reading can have users but no line, distinct from
no user at all. The scope is the published logical rows, not full upstream
user-identity parity, source mapping or native query verification.

Counterexamples distinguish zero from absent groups, first-line vs any-line
membership, duplicate users/works, the same-count wrong membership row,
and consumer-specific standing. Preserve the source-derived user IDs for
future native fixture comparison. Config and exact template bytes are
hashed in the experiment artifact. Initial follow-up run [49068549983](https://github.com/dmarx/luria-substrate/actions/runs/49068549983)
matched all 1304 published line/reading/user-count tuples, 27 vocabulary
count rows and 33 work-group tuples, with zero missing/extra rows in those
three comparisons. It rejected all 139 unused-topic tuples despite equal
counts and membership identities: `primary_topic` is a declared derived
field (`fields.primary_topic.derive: '{tags[0]}'`), not authored frontmatter.
For example THEORY-1005 tags begin with representation-learning and
THEORY-636 tags begin with agency. The corrected oracle verifies the exact
pinned derivation and selects the first authored tag without populating
an invented primary_topic field. A tag-reorder counterexample distinguishes
derived grouping from any-tag membership. The correction remains subject to
rerun verification. Broader declarative derivations (including fields
derived from referenced documents) are commitment discovery in #134,
not part of this narrow oracle.
