# Requirements and acceptance boundaries

The current document is native **DOC-REQUIREMENTS**. [Browse the documentation](https://dmarx.github.io/luria-substrate/documentation.html), or inspect its text, review status and dependencies locally:

    python -m luria_substrate.project_record document DOC-REQUIREMENTS

The [historical version](https://github.com/dmarx/luria-substrate/blob/bcaac636f4286db4492f571d9ac8d6dc770353db/docs/requirements.md) remains available in Git. See [documentation and publication](documentation-publication.md).

## Addressable requirements pilot

Inspect a native requirement with `python -m luria_substrate.project_record
requirement REQ-001`. Commitment standing and satisfaction are independent.
The inquiry preserves every assessment identity, including withdrawn ones,
and orders assessments by their original publication commit, not subsequent
code edits or wall-clock timestamps. A newest withdrawn/stale assessment or
conflicting same-commit verdicts gives `questionable`, never an implicit
fallback to an older positive result. No assessment gives `not-assessed`;
otherwise a current unambiguous latest assessment gives its asserted outcome.
Assessment provenance includes original introducing actor, reason, native
recording time (unknown for legacy history), exact pins and rationale.
An assessment's typed identity, payload and authored composition are not
rewritable; append a new assessment instead. A withdrawn assessment remains
historically visible. The inquiry is a bounded read-time revision scan, not
an incremental query index or automatic inference of satisfaction. Changes to
external context not represented in the pinned revisions are outside the
freshness guarantee. Existing native documents remain authoritative prose.
