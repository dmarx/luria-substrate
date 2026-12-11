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
