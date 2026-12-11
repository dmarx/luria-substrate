# Working with the substrate record

The project's own record is native: types, standings, compositions, source
objects, typed assertions and maintained views in RealizationRecord. There
is no luria.yaml, Markdown-first record, generated policy copy or dependency
on the old Luria executable.

Start at the repository root:

    python -m luria_substrate.project_record publish PUB-RECORD --stdout
    python -m luria_substrate.project_record list
    python -m luria_substrate.project_record show DP-004
    python -m luria_substrate.project_record search '"counterfeit"'
    python -m luria_substrate.project_record check

The context is a native live view over Active principles, guidelines and
decisions; the open-proposals view is separate. Observations are evidence,
not governing instructions. Look up codes with list and show, including
their typed origin/evidence/reliance edges. The owner and explicit task
instructions remain authoritative; a record proposal does not grant
permissions or authorize a change of scope.

## Authority and transport

The versioned native command journal in record/transactions/ is the
Git-portable authority for this project. Each numbered file is a native
transaction envelope, with fixed allocated UUIDs, actor, reason, expected
head, parent SHA-256 and staged commands. The commands are replayed through
the same native transaction resolution, validation and incremental
maintenance as ordinary RealizationRecord authoring. It is not a second
schema of documents, and there is no importer from this record into
Markdown Luria. This is a small, project-oriented precursor to general
semantic interchange. The file format is explicit and human-reviewable
(one command per line); use the API to author it, not ad hoc JSON surgery.
The project record's first transaction includes the ontology itself.

A local database can be created for exploration:

    python -m luria_substrate.project_record materialize /tmp/substrate-record.db

Open that database with RealizationRecord for native queries, search and
history. It is a disposable materialization: direct edits to it do not
publish changes to Git. There is no dual authority. Each CLI invocation
currently replays the small journal in memory; no Nucleation-scale
performance claim is made. The native record itself may later acquire a
more scalable transport.

## File knowledge with the work

For a proposed guideline:

    python -m luria_substrate.project_record propose GUIDELINE GL-006 \
      --title "Describe the new norm" \
      --body /tmp/rationale.txt \
      --actor "your name or agent identity" \
      --reason "Why this contribution files it" \
      --when "Owner reviews the worked example" \
      --origin LU-DP-005

Use unused codes; identities are assigned independently of codes. The CLI
does not automatically promote proposals. For evidence or reliance use
--evidence and --depends-on with existing local codes. For new source
references and more complex operations, use native transactions directly:

    from luria_substrate.journal import Journal
    from luria_substrate.project_record import check, resolve
    from luria_substrate import Placement

    with Journal("record/transactions", validate=check) as journal:
        r = journal.record
        tx = r.transaction(actor="collaborator", reason="Record a proposed decision")
        text = "\n## Example decision\n\nDescribe the choice and alternative.\n"
        f = tx.fragment(text)
        d = tx.composition([Placement.slice(f, 0, len(text))], code="ADR-EXAMPLE",
            type_id=resolve(r, "DECISION"), standing=resolve(r, "Proposed"),
            properties={resolve(r, "promotion-condition"): "Explicit owner review"})
        tx.relate(d, resolve(r, "origin"), resolve(r, "LU-DP-005"))
        journal.append(tx)

Do not call tx.commit() separately: Journal.append validates the serialized
commands, commits them to the working record and publishes the next
transaction file without overwriting an existing one. Review the Git diff.
The journal deliberately rejects concurrent append/rewrite conflicts;
rebase the semantic contribution on the new head rather than resolving
JSON conflicts mechanically. The hash chain detects accidental changes
to prior entries when replaying a later one, not malicious rewrites or
authentication. Git review and the owner's approval supply authority.
For reviewed changeset application and portable checkpoints, see [the interchange pilot](semantic-interchange.md).

To correct an existing rationale use revise_composition with new attributed
material and an explanatory transaction reason; keep the identity if the
choice is unchanged. For a changed choice, file a successor and explicitly
supersede the old decision, preserving its history. For owner-approved
promotion, revise the standing term in a separate native transaction.
All modifications, including policy changes, belong in the reviewable PR.
Do not automatically promote a proposal just because its implementation
or tests landed.

## What the checks enforce

The project policy checks the current record (and each newly proposed candidate), not retroactively every historical commit. It checks native contract findings, a readable heading and
code for live entries, promotion conditions for Proposed/Deferred entries,
an origin or evidence assertion for governing entries, and no Active
governing entry relying on a non-Active premise via depends-on.
The CI test deliberately attempts a malformed proposal without a promotion
condition and another without a source relation; both must fail. A successful but empty governing view also fails because its membership disagrees with the active entries. Tests
also exercise native replay, a frozen searchable capture, semantic
promotion changing view membership, and concurrent journal conflicts.
These checks establish only the stated structural/operational properties,
not whether a policy is wise, a source actually supports its claim, or a
human has approved it. Source locators are pinned for upstream doctrine;
CI links point to the run being discussed. The bootstrap adapts material
locally and does not purport to import every upstream item or confer its
standing automatically.

This is intentionally a pilot before the native corpus importer. Known
limits include full replay at startup, sequential Git publication,
manually reviewed semantic adoption, no automated source drift fetching,
no general operator-plan version migration in the journal transport,
and no authenticated actor identity. The collaboration record is meant
to expose these limits and steer what changes next.

## Native documentation

The roadmap is now a native document (DOC-ROADMAP). Its publication view
follows the authored composition; a distinct reliance view follows the
composition and its direct premises. An immutable review capture pins the
review view. Changing a premise or its standing changes native freshness
even if the document text is identical. Review is explicit, not automatic:

    python -m luria_substrate.project_record document DOC-ROADMAP
    python -m luria_substrate.project_record review-document DOC-ROADMAP --actor REVIEWER --reason "Reviewed current premises" --expected-head HEAD
    python -m luria_substrate.project_record publish PUB-RECORD --format text --output /tmp/record-text

Substitute the inspected head for HEAD. The reviewer must actually check the
prose and premises; this operation is not policy adoption. See
[documentation and publication](documentation-publication.md).

## Reusable passages

Inspect or review a passage with the same document/review-document commands.
Passages have independently reviewable bodies and source dependencies. Review
included passages before their parents; parent review is a separate explicit
capture. See the documentation index for direct and reverse dependencies.

## Purpose-specific publication

Native publication specifications identify purpose, evidence view, explicit
reviewable documents, trusted renderer versions and a UTF-8 byte budget.
The governing view is always included, separately from selected evidence and
non-governing documentation. No arbitrary executable templates or silent
truncation. The full context remains available without a profile.

    python -m luria_substrate.project_record publications
    python -m luria_substrate.project_record publish PUB-CONTRIBUTOR --stdout
    python -m luria_substrate.project_record publish PUB-INTERCHANGE --stdout
    python -m luria_substrate.project_record publish PUB-INTERCHANGE --output /tmp/interchange-context
    python -m luria_substrate.project_record verify-publication /tmp/interchange-context

The bundle pins the specification revision, view/source manifests, evidence
revisions and selected document review states, logical selection digest,
renderer and exact output digests. A byte budget is a size bound, not a token
limit. Blocked selection fails; stale readable documentation is explicitly
marked. Specs are ordinary native typed entities revised via semantic
transactions. See [documentation and publication](documentation-publication.md).

The same publish command serves every read-only output. All publication codes, including PUB-RECORD, resolve to native specifications. PUB-RECORD selects the whole project and defaults to text; each native specification declares allowed and default renderers. Repeat --format to combine formats in one verified directory. For example:

    python -m luria_substrate.project_record publish PUB-RECORD --format html --format parquet --output /tmp/mixed

Whole-record directory output includes companion Markdown/context even when selecting HTML or columnar formats. Stdout emits a single text or scoped standalone HTML artifact; it does not persist a manifest. Directory output always includes a manifest. Recovery checkpoints, semantic mutation and database materialization are distinct operations.

The context byte budget is an authored positive integer, not a hardcoded
project-wide ceiling. Choose it for the intended consumer; runtime resource
limits and model token budgets are separate concerns.

Presentation configuration lives at the repository root. The local
project_record CLI supplies project-specific validation and record/site
adapters from project/; it is a checkout collaboration entrypoint, not a
portable project policy installed with the kernel. Other projects use the
library publication API with their own validation and presentation inputs.
See [publication configuration](publication-configuration.md).
