# Semantic changeset and checkpoint pilot

Issue [#22](https://github.com/dmarx/luria-substrate/issues/22) adds a
bounded interchange for the native journal's logical authoring commands.
It keeps sequential journal publication and uses the existing native
candidate validators. Q-002 remains open for owner review.

## Changesets

A version 1 changeset contains one published transaction's exact UTF-8
entry, its original base head and parent digest, and a SHA-256 checksum
over the canonical envelope. There are no SQLite handles, derived
indexes or cache data in the bundle. The receiving journal must share
the exact base prefix. An empty journal shares the empty base.
Hashes detect accidental changes and bind review to the source and
target histories. Actor and reviewer names are caller-supplied.

Review replays the incoming transaction at its common base in a
disposable native record. It compares the incoming result with the base
and the current destination. The conflict report includes affected
command and subject IDs, plus the relevant revisions where available.

| Conflict | Review condition |
|---|---|
| Same object or ontology edit | Both branches revised the identity |
| Withdrawal | The destination withdrew an incoming object or a referenced identity |
| Identity or code collision | An incoming UUID or public code is already claimed independently |
| Changed reference | An incoming result names a base identity that has changed locally |
| Capture base | The destination advanced beyond the base pinned by an incoming capture |

Reference detection conservatively reads whole UUID strings in the
resulting command payload, including property keys. This can flag a
literal UUID that names an existing object. The pilot treats that as a
review case and leaves field-level merges and general dependency
inference open. A retained command cannot silently attach to a
local identity from an omitted incoming creation.

## Review and apply

Run from the substrate checkout. Create source and destination journals
with a common prefix, then publish each branch's native edits through
the normal journal API.

```sh
python -m luria_substrate.interchange export /path/to/source/transactions 2 > change.json
python -m luria_substrate.interchange review /path/to/dest/transactions change.json
```

An empty conflict list permits an ordinary application with the reviewed
target head and digest. For conflicts, supply a JSON object keyed by
incoming command UUID. Each value is either

```json
{"action":"keep-local","reason":"Retain the destination's revised contract"}
```

or

```json
{
  "action": "replace",
  "reason": "Use an unused public code for the incoming identity",
  "command": {
    "id": "895f641a-87b0-4da3-98c4-47de2f3344ad",
    "operation": "revise",
    "kind": null,
    "data": {"code": "REVIEWED"}
  }
}
```

A replacement uses the same command identity. The candidate must pass
native validation. Changes to other commands require a newly authored
changeset. If a capture's base advanced, retain the original source
capture in its checkpoint or stage a new capture against the current
base as a distinct reviewed operation.

```sh
python -m luria_substrate.interchange apply /path/to/dest/transactions change.json \
  --actor REVIEWER --expected-head REVIEWED_HEAD --expected-digest REVIEWED_DIGEST \
  --resolutions resolutions.json
```

Omit `--resolutions` for a conflict-free apply. Use `none` for the digest
of an empty destination journal. Pass `--project-policy` when working on
the substrate collaboration record. For embedded use, pass the
destination validator to `Journal`.

A successful apply appends one transaction with the retained or replaced
commands and an immutable receipt. The receipt preserves the exact
original entry, source actor and reason, reviewed destination, detected
conflicts, resolution rationale and reviewer. An all-keep-local decision
still records a receipt. A repeat of a received bundle produces no
additional entry. A concurrent append or validation veto prevents
publication. This is trusted local interchange. Authorization and
authentication belong to an external workflow.

## Portable checkpoint

A checkpoint carries an exact journal prefix. It includes the terminal
digest and a checksum over the envelope. Restore verifies each original
parent link and replays through ordinary native authoring before atomically
publishing a new materialization.

```sh
python -m luria_substrate.interchange checkpoint record/transactions > checkpoint.json
python -m luria_substrate.interchange materialize checkpoint.json /tmp/substrate-checkpoint.db \
  --storage compact --project-policy
```

The checkpoint is a full replay bundle and carries all source text in the
prefix. It neither shortens replay nor authenticates publishers.
The subsequent [Arrow and Parquet publication](columnar-publication.md)
exposes read-only tables such as
`identity(id, kind)`, `revision(id, number, commit, payload)` and
`event(commit, id, operation, before, after)` with the source journal
head and digest in export metadata. These tables are derived logical
projections; the reviewable command history remains authoritative. This checkpoint pilot has a different
contract from analytical publication, which does not claim recovery or
round-trip authoring compatibility. See the [system diagrams](architecture.md#4-realization-review-and-publication).

The pilot restored the 15-entry project journal into compact storage
with exact facts at every revision and exact ordered commit rows.
Tests also reproduce captured text and its manifest after later edits,
exercise independent branches and explicit conflict choices, and verify
tamper rejection, stale leases, rollback and restart.


## Divergent-history reconciliation protocol (#87)

A journal reconciliation is not a complete contribution integration. A Git
branch may also change the interpreter of journal commands, tests, migrations,
configuration, documentation, and other material outside the native journal.
Green checks on an incomplete recovery are not evidence of complete integration.

For a reviewed divergent contribution:

1. Pin source and destination Git commits, journal heads and digests. Preserve
   both original histories and establish the exact common journal prefix.
2. Inventory the **entire source contribution** relative to its common Git
   ancestor, separately from the journal inventory. Classify each changed path
   (including additions, deletions, renames, tests, documentation, configuration,
   and generated artifacts). Compare the ancestor, incoming and current
   destination blobs. Record whether each change is already present, can be
   recovered exactly, needs semantic reconciliation, or is intentionally
   excluded with a reason. Do not equate matching public labels with matching
   native identities. A Git common ancestor and journal common ancestor are
   distinct checks.
3. Reconcile interpreter compatibility before replay. Recover reviewed code
   deltas without overwriting intervening changes; investigate overlaps and
   validate migration and historical interpretation. If the original source
   history cannot replay under the combined implementation, report that
   limitation rather than silently changing its commands.
4. Review each divergent native transaction against its actual source parent.
   Record a disposition for every incoming command, explicit identity/code and
   revision mappings where needed, and exact original bytes with provenance.
   Preserve destination history. Do not silently transplant historical
   captures, approvals or revision pins onto a different base.
5. Dry-run the reviewed application on a disposable destination copy. Check
   source-byte preservation, destination-prefix preservation, command
   accounting, replay, findings, obligations and applicable project policy.
   Inspect and review changed documentation reliance; keep source review
   captures as historical evidence.
6. **Repeat the whole-contribution audit against the final candidate tree.**
   Confirm every incoming non-journal path is accounted for, including tests
   that did not execute because they had not been recovered. Adapt tests and
   prose references to reconciled identities and labels where necessary;
   preserve their semantic assertions. Record exact recoveries, adaptations,
   omissions and rationales. Verify the final combined test suite and PR-level
   CI before integration. Only close the source contribution as superseded
   after its dispositions and the integration commit are recorded.

### Bounded #72 case

The source was #72 at 8eb76fd and the destination main at 5c01d4b, with
common Git ancestor 41a5f03 and native common head 55. Initial replay exposed
missing v3 relational-query interpretation. The recovered implementation
enabled a reviewed dry-run of eight incoming transactions (80 commands).
Destination transactions 1–71 were preserved, transactions 72–79 record
the reconciliation, and OBS-039 plus fresh review captures occupy 80–82.

The final non-journal audit found 16 changed paths in #72. Four implementation
and query-test files had already been recovered exactly. Eleven remaining
paths (architecture and navigation, publication/realization/ontology/interchange
documentation, explanatory dictionary tests, and the independent relational
query suite) were recovered by exact blob identity; existing destination
versions matched the common Git ancestor. The remaining style-guide test file
was adapted to GL-013/014/015 and expanded to cover all fifteen active
guidelines while preserving the reliance assertions. See the
[recovery commit f1e4705](https://github.com/dmarx/luria-substrate/commit/f1e470594c78da698eefe32f406a940c1eb26aee).
The audit itself is necessary evidence: the earlier green branch checks
did not exercise the missing independent relational-query suite.

The read-only inventory (luria_substrate.reconciliation) and the pinned
case-specific application (project.reconcile_72) are not a general automatic
merge engine. The whole-contribution audit remains a reviewed procedure,
not yet a mechanically enforced completeness gate. The source and
destination histories remain available independently.

### Stable-identity fork and ancestry pilot

`fork_history(source, destination, transaction_id=..., expected_digest=...)`
creates a new journal from the exact reviewed prefix. The source ID selects
an occurrence in that source lineage; the digest pins its representation.
The empty prefix is selected with both values null. Existing destinations
are refused. The prefix is replayed before publication; independent appends
do not change the source. This is not a DAG-native commit operation.

`inventory(local, source, reviewed_translations=...)` can recognize a shared
prefix across reviewed representation translations. Each pair is ordered
(local digest, source digest); it must be independently reviewed before use
(for the project migration, consult the verified crosswalk). Equality of UUIDs
alone is insufficient. Commands, actor, reason, original parent identity and
native recording time must agree; a v1-to-v2 translation must name the exact
original digest. Unreviewed translations and same-ID counterfeits fail closed.
The inventory exposes both common representation digests and the common UUID,
and each suffix entry's original time, identity and parent. This is a read-only
first increment, not a general multi-transaction application mechanism.

### Bounded sequential application (#87)

The sequential pilot operates on a disposable candidate created by
`fork_history`, not on either original source. In contrast to the static
inventory, `review_transaction(candidate_journal, source_directory, revision)`
replays the source independently, looks up the actual source parent, and
compares against the advancing destination. The sealed review pins both
histories. Previous source suffix entries must have validated receipts before
later entries may be reviewed. Original native timestamps are never ordering
keys. An exact common transaction is already represented; an exact receipt
is already accounted. Receipt translation across representation changes is
not automatic.

`apply_transaction(candidate_journal, source_directory, review, actor=...,
resolutions=..., recorded_at=...)` rechecks the full review and destination
lease. The initial supported subset is intentionally narrow: creation of
untyped, property-free entities and code-only revisions of such entities.
Clean commands may be retained; conflicts require explicit reasons and either
`{"action":"omit","reason":"..."}` or a supported
`{"action":"replace-code","code":"NEW","reason":"..."}`. Arbitrary properties,
ontology edits, relations, captures, annotations and revision-bearing payloads
are unsupported and may only be explicitly omitted in this pilot. A later
command cannot silently reuse an omitted incoming creation. No claim of
complete semantic reconciliation follows from an accounted omission.

The native append includes a receipt at a deterministic address based on
the source transaction UUID. It contains exact source bytes, original time,
source and integration provenance, review checksum and every command's
resolution; receipt lookup verifies its binding to the integration entry.
Integration receives its own transaction identity and recording time. A fresh
review of a receipted source is idempotent. The old review is stale after any
append, including successful application. Each step is atomic at the journal
append boundary; the complete sequence is not a multi-step atomic merge.
Original inputs remain available; the caller reviews the candidate before
integration. This is trusted local review, not authentication of reviewer names
or protection against malicious direct authoring of an entire lineage.

### Counterfactual lineage experiment

Run `python -m project.lineage_counterfactual /tmp/new-lineage-experiment`
to create the original, omission and substitution journals plus an outcome
report. The original intervention creates a plain entity; the dependent edit
changes its code, while another creation is independent. Outcome questions
are fixed before alternative authoring: existence and current code for three
named identities. Both alternatives stop at a conflicting descendant and reject
unreviewed application without changing the journal. The omission arm explicitly
omits that descendant; the substitution arm explicitly adapts it. Only after
those dispositions is the independent descendant reviewed and applied.
The report separates blocked intermediate states from accounted final outcomes,
includes all source-to-integration receipts, and checks reopen and source bytes.
These are synthetic, bounded alternatives, not estimates of real causal effects.

The receipt audit additionally binds redundant source provenance fields to the
validated original entry, preserves the full sealed review, checks disposition
rationales and restricts replacement commands to code-only changes. Earlier
receipts must occur in increasing destination integration order. These checks
reject malformed or internally inconsistent receipts; they do not authenticate
a malicious author capable of constructing an entirely consistent alternate
history. The pilot has not published a stable receipt interchange format.

### Bounded adoption disposition

The real divergent history was reconciled using the earlier manual pilot, not
by the new restricted application API. PR #93 accounted for eight source
transactions / 80 commands and retained four historical review captures
without repinning. Its final non-journal audit is described above. PR #96
superseded #71 by recovering all eight changed non-journal paths (seven exact
blobs and one documentation adaptation), with independent review-query tests.
#82 and #84 were merged before this pilot. No further replay of those already
integrated contributions is required. See the source PRs and their review/CI
records for the original evidence.

The new synthetic pilot provides separately measured evidence of stable-ID
forks, reviewed representation translation, sequential source-parent review,
leases, explicit omissions, immutable receipts, and blocked versus accounted
counterfactual outcomes. The receipt-hardening rerun 48950549035 passed five
reconciliation, seven interchange and one counterfactual test plus the
standalone experiment. Its outcome/receipt report is retained at
`reports/lineage-counterfactual-pilot.json`; the associated Actions artifact
contains the full three disposable journals (subject to retention). UUIDs and
integration recording times are newly generated on each experiment, so the
outcomes and invariants, not cross-run journal bytes, are the repeatability
claim.

Adopt only the bounded pilot API after final CI. General typed translation of
relations, ontology, properties, captures, annotations, protocol pins and
revision-bearing references, complete executable multi-step merge plans, and
cross-representation receipt translation are follow-up work. No automatic
last-writer-wins, universal semantic equivalence, or causal conclusions. The
fork helper expects a private new destination; it does not promise atomic
directory publication or concurrency with unrelated external writers.
