# Review inbox: native journal consumer trial (#58)

Exercise actual current project record on a disposable journal copy.
Two intentionally narrow review-candidate definitions:
(1) Proposed or Deferred DECISION without an outgoing evidence link
to a live SOURCE; this does not assert absence of all evidence or
insufficient warrant. (2) Proposed or Deferred DECISION with direct
depends-on link to a live DECISION whose standing is not Active.
Withdrawn endpoints are outside both selections; missing standing of
a live premise counts as not Active. Other premise types and indirect
dependencies, span-level review and acknowledgement are outside scope.

Native v8 bounded absence and typed witness rows plus v11 explicit
code ordering; project structured-selection adapter produces exact
same semantic selection as attributed text and machine JSON. Existing
record validator runs for every scratch Journal append. No source
journal changes, new policy, configured site route or generic inbox
implementation. Scope and expected rows explicitly checked by independent
raw revision scan. Test actual source baseline, append disposable
provisional fixture with origin and non-Active premise, add evidence
and change premise standing, withdraw evidence, withdraw/restore
binding, immutable structured capture and journal reopen. Retain
exact result rows, code lists, passage attribution and renderer
manifests in Actions artifact; compare source file hashes after run.

This is a pre-adoption trial, not a replacement of the existing Review
page. If useful, next pilot native authoritative selection definitions
and configured text/HTML publication, separate unavailable reasons
and span justification review. No native assessment or standing change
outside scratch copy. Runtime pending.

## Initial trial failure

[Run 49083174956](https://github.com/dmarx/luria-substrate/actions/runs/49083174956)
passed contributor bootloader and record check (head 117, 1,535 identities,
zero contract findings or migration obligations), authored the trial
bindings and compared the baseline rows/passages successfully. The first
fixture append was rejected because a fixture decision reused the public
code TRIAL-INBOX-PREMISE, already assigned to a query binding.
[Baseline artifact](https://github.com/dmarx/luria-substrate/actions/runs/49083174956/artifacts/16663037071).
Rename fixture codes into a separate namespace; retain unique-code guard,
selection criteria and independent oracle unchanged. [Corrected run 49083709902](https://github.com/dmarx/luria-substrate/actions/runs/49083709902)
passed the entire mutation/reopen oracle and source-byte preservation
check. [Artifact](https://github.com/dmarx/luria-substrate/actions/runs/49083709902/artifacts/16663640889).
Source head 117, digest
1431f4b13afcc255997ca06c30aec08759b4ff0a26eeeb7b763d5f3725e331bd.
Both baseline selections have zero rows. That is a clean scoped
baseline, not evidence of comprehensive justification or a reason to
infer all proposals are ready. Positive scratch controls produced
the expected absent-evidence and non-Active-premise rows, removed
them on evidence addition and premise change, restored evidence
candidates on retraction, distinguished blocked binding from empty,
and preserved captured historical selections across reopen.
The existing source journal was unchanged. This establishes a
bounded consumer integration, not an adopted inbox or comprehensive
review policy. Next include meaningful review categories from the
actual record (span review, stale assessment pins, etc.) with explicit
selection semantics and positive controls; avoid inventing defects
just to populate the page.
