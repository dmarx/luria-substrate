# Human-facing project record

The project journal is the sole authority. The publisher replays it with the
project validator and renders a static, read-only site: overview, review queue,
active governing entries, searchable record, and transaction history. Entry
permalinks use UUIDs; public codes and headings are navigation labels.
Historical revision text, material authors, source transactions, outgoing
relations and backlinks are inspectable. The review and governing pages use
the existing maintained native views, not a second classification policy.

## Preview locally

From the checkout, Python 3.11+:

    python -m luria_substrate.project_record publish PUB-RECORD --format html --output /tmp/substrate-site
    python -m http.server 8000 --directory /tmp/substrate-site

Open http://localhost:8000. Build into a new directory each time; the
publisher refuses to overwrite a previous output. Supply --source-ref with
a full Git commit SHA for pinned transaction links. Default main links
follow the branch. No generated files are committed.

## Publication

The Human record publication workflow builds a downloadable artifact on
PRs and main. To deploy on main, the repository owner selects Settings →
Pages → Build and deployment → Source → GitHub Actions. The deploy job
uses the github-pages environment and the official deployment action.
The expected public URL is https://dmarx.github.io/luria-substrate/.
Until Pages is enabled and the deployment succeeds, use the artifact or
local preview. The entire published record is public; do not put secrets
in the native public project journal.

## Change the layout

The publisher uses Python's standard-library `string.Template` with strict
substitution and automatic HTML escaping in `luria_substrate/publication_templates.py`.
Edit the standalone HTML templates and CSS/JS under
`luria_substrate/publication_templates/`; no changes to journal semantics are
needed for presentation changes. `base.html` is the common shell; the view
and component templates compose explicit, already-escaped HTML fragments.
Only renderer-generated markup is trusted; all record values are escaped.
Template and asset files are included in the installed package. There is no
new runtime dependency or executable template content in the record.

## Boundaries

No server, new runtime dependency, third-party scripts or database writer.
Search is local browser substring search, not FTS5. The safe renderer handles
a limited Markdown subset; exact original revision text remains available.
Feedback opens a GitHub issue with stable identity, revision, head and digest;
it is not approval or an automatic semantic mutation. Historical standing
labels use their recorded revision's commit. Transaction history links to
the actual journal entries, not a generated narrative. No new policy is
adopted by publication. Future work includes accessible visual testing,
richer queries, annotations and governed feedback.

See issue #39. Tests verify actual native view membership, reproducible
output, revision links, source preservation and unsafe markup escaping.

## Native documentation and shared output contract

The site includes documentation review status, Markdown exports and the
same agent context as the CLI. A versioned bundle manifest records view
manifests, document review baselines, source head/digest, template asset
hashes and SHA-256/byte length of every output except the manifest itself.
See [documentation and publication](documentation-publication.md).

## Style guide

The site publishes `style-guide.html` and `style-guide.md` from the native
PUB-STYLE-GUIDE specification. Active rules appear separately from proposed
rules; the page links to the original native entry identities. Read locally
with:

    python -m luria_substrate.project_record publish PUB-STYLE-GUIDE --stdout

Change the native rule or its style-guide classification, not a generated
page. No generated guide is committed. The native DOC-STYLE-GUIDE explains
the design and exposes its span-level justification. Read it with:

    python -m luria_substrate.project_record document DOC-STYLE-GUIDE
