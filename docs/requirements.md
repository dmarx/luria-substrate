# Requirements and acceptance boundaries

The current document is native **DOC-REQUIREMENTS**. [Browse the documentation](https://dmarx.github.io/luria-substrate/documentation.html), or inspect its text, review status and dependencies locally:

    python -m luria_substrate.project_record document DOC-REQUIREMENTS

The [historical version](https://github.com/dmarx/luria-substrate/blob/bcaac636f4286db4492f571d9ac8d6dc770353db/docs/requirements.md) remains available in Git. See [documentation and publication](documentation-publication.md).

## Addressable goals and requirements

The existing goal and requirement compositions are project-local native
knowledge, not library concepts. Discover their authored material, including general commitments, with
`python -m luria_substrate.project_record publish PUB-GOALS-REQUIREMENTS --stdout`.
Use ordinary `Journal` / `RealizationRecord` APIs to inspect standing,
acceptance-criteria properties, origin and motivated-by-goal edges. The
special-purpose requirement command has been retired; no independent
computed satisfaction status is stored on the requirement.

An assessment is an authored native annotation of type
`REQUIREMENT-ASSESSMENT`, on layer `requirement-assessment-layer`, anchored to
an exact requirement revision. Use `assessment-outcome` with one term from
`assessment-outcomes`, a rationale and explicit `reasons` revision pins in
the annotation value, and matching `assessment-evidence` edges. Add an
`assesses-requirement` edge for identity-level discovery. These are authoring
conventions; the existing generic review query detects pin/edge mismatch and
stale anchors, but does not verify that a claim is true or that the anchor
and discovery edge identify the same requirement.

```python
from luria_substrate.journal import Journal
with Journal("record/transactions") as j:
    r = j.record
    for code in ("ASSESSMENTS-ALL", "ASSESSMENTS-FRESH", "ASSESSMENTS-REVIEW"):
        print(code, r.query_result(r.resolve(code)))
```

No assessment means not assessed, not unsatisfied. An inconclusive assessment
records an evidence audit without establishing overall satisfaction or failure;
partial means some fulfillment is demonstrated and a gap is known. These
outcomes are authored judgments, not an automatically calculated score.
A current anchor and
current evidence pins do not prove satisfaction. A stale or blocked
assessment is a review candidate; do not infer a fallback verdict from
older or competing annotations. The three queries select live annotations;
withdrawn assessments and earlier revisions remain in native history.
When withdrawing an assessment, explicitly withdraw its live relation
assertions in the same transaction. Native withdrawal does not cascade;
leaving those assertions live produces ontology findings for retired sources.
No new requirement-specific runtime enforcement, latest-result reducer,
or automatic promotion. Native field contracts enforce list-of-string
criteria and outcome vocabulary; nonempty criteria and semantic adequacy
remain authoring review concerns. Existing DOC-REQUIREMENTS remains a
separate reviewed document.

The recovery of historical handoff requirements in native transaction 101
preserves the established contract versus proposed acceptance-gate distinction.
The original handoff requirements and roadmap remain pinned source material,
not a parallel policy store. Use the native publication above or the data
dictionary member pages for GOAL, REQUIREMENT and COMMITMENT. Consult native
standing, acceptance criteria and origins before planning work; absence of
an assessment is not a judgment of satisfaction. The existing reviewed prose
documents remain explanatory; no wholesale prose rewrite or task prioritization
is implied by this recovery.

## Literal commitment motivation

`motivated-by-commitment` relates a REQUIREMENT to a literal COMMITMENT
undertaking, not every kind of governing knowledge. It identifies a direct
motivation, not dependency, priority, adoption or satisfaction. The existing
`motivated-by-goal` relation remains independent. Native queries
REQUIREMENTS-COMMITMENT-LINKED and REQUIREMENTS-COMMITMENT-UNLINKED
partition the current requirement material by whether it has a live target
under this predicate. An unlinked result does not establish that the
requirement is unjustified. Inspect its origin, goal and governing context
before proposing a new undertaking. Do not introduce placeholder commitments
merely to obtain complete link coverage. See OBS-050 for the initial audit.
