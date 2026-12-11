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
Review statuses are not policy standings. The initial direct-dependency
model was extended to composed, independently reviewed passages and
span-level justification (below). It remains conservative: no transitive
semantic inference, automatic rewrite or general external-source drift
detection. See the [system diagrams](architecture.md#4-realization-review-and-publication).

The site and text bundle use the same coherent journal source, text
selection and deterministic output manifest/writer. Text is generated once
from the selected document and shared with HTML and agent context.
Native views serve as versioned selection specifications. Templates are
trusted presentation inputs mapped by project configuration (see below).
Context includes a separate non-governing documentation section, not an automatic promotion of authored guidance.

The manifest binds the source head, journal digest, source ref, renderer
identifier, native view manifests, documentation review state and output
digests. The HTML bundle adds template/asset digests. The manifest does not
hash itself. A template edit changes presentation identity without
acknowledging semantic review. The source ref defaults to main for local
runs; CI pins it to a Git commit. This is not a cryptographic signature,
nor a recovery checkpoint. Native semantic changesets, checkpoints and
SQLite materialization remain distinct interfaces. Arrow/Parquet and
native publication specifications are implemented derived adapters (see
below).

The original roadmap remains available in the pre-migration Git revision.
The current roadmap is native DOC-ROADMAP; docs/roadmap.md is a pointer.
The initial review is the author's explicit assessment of the selected
premises, not the owner's adoption of a new policy.

## Composable reviewed passages

A DOCUMENTATION-PASSAGE is an ordinary native composition with its own
publication and reliance views and immutable review captures. Parents follow
the passage's publication view, not its bare body. A composed review view
follows its own publication view and the included passage reliance views.
Thus the native maintained capture digest covers transitively visited
revisions and query membership. The additional DAG review check refuses
parent review until all included passages are fresh. Re-reviewing a child
never implicitly re-reviews a parent. Pinned material stays historical.
Live query selections may include ordinary material (not reviewable artifacts
in this bounded pilot). Publication manifest source maps preserve each
nested occurrence. No new kernel plan, persistent piece tree or implicit
annotation reanchor. Reverse dependency navigation is derived from the same
explicit graph. Requirements and handoff are now composed native documents;
the original files are historical Git revisions, not a second authority.

## Native scoped publication specifications

The publication-definition JSON field of a PUBLICATION-SPECIFICATION entity
records a version, purpose, evidence view, ordered document identities,
allowlisted renderer versions and max_bytes. The mandatory working context
is not configurable away; evidence/questions and documentation are visibly
non-governing. Evidence follows or pins ordinary observation/question
compositions, or selects them using a native query binding. No nested
arbitrary evidence views or bare document bodies. The selected documents
retain their review warnings. Renderer versions select trusted code, not
record-authored Python or templates. The shared bundle writer verifies
exact text/HTML bytes. The logical selection digest excludes unrelated head
movement but includes exact dependencies and specification revision.

The first profiles target new contributors and interchange research. Full
record context and whole-record exports are retained as distinct outputs.
Pinned evidence is supported; full historical-head publication, arbitrary
structured selection, streaming, token budgeting and access control remain
separate work. See the commands in [project-record.md](project-record.md).

Version 2 publication definitions explicitly declare scope (record, context,
views or ontology),
allowed renderer versions, and defaults. Version 1 scoped definitions retain
historical interpretation on replay. PUB-RECORD is a native version 2 entity;
no special-case public code selects the whole record. PUB-INTERCHANGE now
also permits optional scoped Arrow and Parquet outputs, defaulting to text
and HTML as before. The scoped binary schema includes exact selected revisions,
section-specific source occurrences, selected document metadata, reliance
and evidence membership, and the exact context text. It does not include
all history or imply referential closure. Its size budget applies to the
realized context text, not the binary bundle. This is not an access-control
or redaction boundary. See [columnar publication](columnar-publication.md).

A context specification's `max_bytes` is an author-chosen positive integer.
There is no project-wide hardcoded upper bound. It is a bound on realized
UTF-8 text, not a memory quota, token budget or security control.

A view-only specification (`scope: views`) selects ordered, titled native
views without automatically adding agent context. Its text renderer emits
Markdown; its HTML renderer displays the same selection. PUB-STYLE-GUIDE
uses this for separate Active and Proposed standing sections. The whole
record bundle includes the derived guide and its specification/view
provenance; the site exposes entry links. The view selection is not itself
an authority or promotion operation.

## Publication versus transport boundaries

Native preview/capture and publication both realize selected knowledge, but
capture is an immutable native composition created in a semantic transaction
at its committed base. A publication is a derived read-only artifact with
source, selection, renderer, fidelity and output hashes. The exact-byte
bundle contract supports text, HTML, Arrow IPC and Parquet; text stdout
has no persisted manifest. Historical evidence can be selected with pins;
a live view is not a frozen historical realization. Replaying a whole
historical journal prefix under an explicitly chosen renderer version is
separate from selecting pinned material in a current record.

Changesets carry reviewed semantic commands, conflict/common-base semantics
and application receipts. Checkpoints preserve exact transaction history
and replay guarantees. SQLite materialization installs the native plan and
rebuilds derived state. These are stronger mutation/recovery contracts, not
merely renderer choices. Do not route them through the read-only publication
interface or imply recoverability from analytical tables. Streaming/staged
large-output rendering should be evaluated against representative corpus
workloads (#19), not assumed necessary from small pilot results.

## Span-level justification

A JUSTIFICATION-ANNOTATION is a native annotation on a specific authored
body revision, with half-open code-point intervals, rationale, and explicit
premise revision pins. justified-by edges point to the same premise identities
for graph traversal. These are claims of semantic support, not source authorship
or proof of correctness. The pinned revisions and the live edges have different
roles: changing a premise does not rewrite the historical justification.

The document's existing reliance view must include each span premise. The
published document metadata and Markdown/HTML report exact anchored quotations,
rationale, pinned versus current premise revisions and anchor/reliance status.
A stale anchor or premise flags review; blocked justification blocks document
review. Reanchor explicitly using the annotation review API; to revalidate the
premises explicitly revise the annotation value with newly reviewed pins and
rationale, and update graph edges/reliance view if the premise set changes.
Reviewing a document alone cannot revalidate a stale span justification.
An annotation-only rationale edit does not create a new document capture;
its own revision and transaction record the change, and the publication manifest
changes. No implicit semantic approval or global maintained inbox. This pilot
anchors authored body spans, not arbitrary generated HTML offsets or transcluded
occurrence paths. Use the native source maps to locate the underlying material.

## External presentation configuration

Native publication specifications describe semantic scope; presentation
bindings are external trusted inputs. A project may select templates and
output names independently of the native spec. The checkout's project
adapter supplies its own governing-context convention and site layout;
standalone view-only and ontology publications can be delivered by the reusable
library without that project adapter or validator. Template and asset
hashes plus effective configuration have a separate presentation digest.
Changing them is not a semantic review or a new native revision. See
[publication configuration](publication-configuration.md).
