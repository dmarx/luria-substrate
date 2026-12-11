# Native documentation and publication pilot

Implements the first bounded slice of issues #43 and #44 without changing the
native evaluator plan or physical format. The document composition owns
authored material, its publication-view field refers to a native versioned
view, and its reliance-view field refers to a separate native view following
the document and distinct direct composition premises. The review view's
concatenated text is not published as documentation; its manifest is the
review baseline. Capture freshness is maintained by the existing plan.
A designated review capture is selected by its review-view UUID and base
commit; ordinary captures do not implicitly establish review. The latest
review capture is immutable. A review requires an explicit actor, reason
and expected head. This is a trusted local workflow, not authentication.

A change in document or premise revision (including metadata-only edits),
or in reliance membership, invalidates the baseline. Retired/withdrawn
premises or blocked views produce blocked status. An unrelated edit does
not invalidate it. A blocked publication view does not emit partial text;
a readable but stale document remains visible with review warnings.
Reviewing unchanged prose creates a new capture, not a new document revision.
Review statuses are not policy standings. This first direct-dependency
model is conservative; no transitive semantic inference, passage-level
review, automatic rewrite, or general external-source drift detection.

The site and text bundle use the same coherent journal source, text
selection and deterministic output manifest/writer. Text is generated once
from the selected document and shared with HTML and agent context.
Native views serve as versioned selection specifications. Templates remain
trusted packaged code. Context includes a separate non-governing
documentation section, not an automatic promotion of authored guidance.

The manifest binds the source head, journal digest, source ref, renderer
identifier, native view manifests, documentation review state and output
digests. The HTML bundle adds template/asset digests. The manifest does not
hash itself. A template edit changes presentation identity without
acknowledging semantic review. The source ref defaults to main for local
runs; CI pins it to a Git commit. This is not a cryptographic signature,
nor a recovery checkpoint. Native semantic changesets, checkpoints and
SQLite materialization remain distinct interfaces; Arrow/Parquet (#42)
and general publication specifications are follow-up adapters.

The original roadmap remains available in the pre-migration Git revision.
The current roadmap is native DOC-ROADMAP; docs/roadmap.md is a pointer.
The initial review is the author's explicit assessment of the selected
premises, not the owner's adoption of a new policy.
