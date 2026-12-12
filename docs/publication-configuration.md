# Publication configuration

Semantic selection is native; rendering is an independent trusted local
input. The project-specific checkout adapter under `project/` is not
installed as part of the substrate library. The existing project_record
CLI is a checkout entrypoint. It uses root publication.toml unless an
explicit --config path is supplied.

## Format

```toml
version = 1
[templates]
standalone = "templates/context.html"
layout = "templates/base.html"
custom = "templates/custom.html"

[publications.PUB-EXAMPLE]
role = "standalone"
text = "notes.md"
html = "notes.html"

[[site.pages]]
publication = "PUB-EXAMPLE"
role = "custom"
title = "Notes"
output = "notes.html"
markdown = "notes.md"
navigation = "Notes"
```

The standalone binding overrides default output names and HTML template
role for a particular publication. Configured site pages consume a native
view-only specification with text and HTML renderers. The project site
adapter also uses site.title, site.brand, site.repository,
site.transaction_path, site.navigation (output/label rows), assets
(output filename to source file), and layout/component template roles.
A page may supply explanation (native documentation code) and
explanation_label. These are presentation links, not semantic dependencies.
Look at publication.toml for the actual complete site mapping. The style
guide is simply one such page.

Use --template ROLE=PATH to override a mapped role for one invocation.
Resources are relative to the config root; reject absolute paths,
traversal, missing files, unsafe output names and collisions. The site
adapter currently uses flat output filenames and fixed core page roles;
arbitrary core-page layout/routing and other template engines are not
implemented. Templates are trusted local HTML with strict variable
substitution, not executable instructions from the record.

## Library use

```python
from luria_substrate.publication import publish
from luria_substrate.publication_templates import Presentation

presentation = Presentation.load("publication.toml")
publish("record/transactions", "PUB-EXAMPLE",
        presentation=presentation, destination="build")
```

Or construct Presentation(mapping, root=...) from an injected mapping.
View-only specs can be published without this project's validator or
ontology. Pass validate=your_validator for project contracts; whole-record
scope requires an explicit record_adapter that supplies the selection and
record outputs. Existing context-scope semantics retain the prototype
governing-context conventions. No general project-ontology configuration
language is introduced here.

Each snapshot reads the mapped template/asset bytes once and uses those
same bytes for rendering and hashing. The effective mapping and all
mapped resource hashes (including unused mappings) are recorded in
presentation; this is intentionally conservative presentation provenance.
The selection digest and document review state are independent.
Outputs are exact-byte verified as before. The standalone adapter uses
only its selected template; site assets are emitted by the site adapter.
Stdout does not persist a manifest. The template roles and context
variables are a versioned renderer contract, not filenames.

## Reflective ontology publications

A native v2 specification with scope = ontology selects a declared ordered
list of concept kinds (type, field, predicate, term, vocabulary), a native
scalar string description_field identity and include_withdrawn flag.
The description is an ordinary property on the ontology object: no
special kernel slot and no duplicated prose file. The projection includes
exact revision pins, authored descriptions or explicit missing/invalid
status, field/type/vocabulary/predicate contracts, lifecycle and input
payloads in the manifest. Referenced contract labels are pinned too.
Use ontology-text-v1 and ontology-html-v1. This is a deterministic
read-time reflection, not a maintained non-text query engine (#57).
The project's PUB-DATA-DICTIONARY uses this reusable scope and configured
page/output mappings; another project may choose a different field name
or subset of kinds. Descriptions are informative, not executable constraints.

## Manual site previews

The Human record publication workflow continues to deploy GitHub Pages only
from main, on a push or a manual dispatch with empty preview_ref. Pull
requests and ordinary branch dispatches build and upload a static site
artifact but never deploy the production site. Every successful build
includes a download link in its run summary; extract the artifact and run
`python -m http.server 8000` in that directory to browse it locally.

For an isolated online preview, use a dedicated Cloudflare Pages Direct
Upload project (not a production project or custom domain). One-time setup:

1. Create a separate Direct Upload Pages project with production branch
   `main`; do not attach the production domain.
2. In GitHub Settings > Environments, create `record-preview`, allow only
   the main deployment branch, and optionally require owner approval.
3. Add environment variable `RECORD_PREVIEW_PROJECT` with the project
   name, and environment secrets `CLOUDFLARE_ACCOUNT_ID` and
   `CLOUDFLARE_API_TOKEN` (Pages Write for the chosen account, ideally a
   dedicated preview account). Do not put credentials in the repository.
   Preview URLs are public unless separately access-controlled; publish
   only material intended for that audience.
4. Open Actions > Human record publication > Run workflow. Select main
   as the workflow branch, and enter a same-repository PR branch name or
   exact commit in preview_ref. The read-only build checks out that source,
   tests it, publishes the exact SHA in the site footer and uploads its
   artifact. A separate deployment job downloads only the static artifact
   and deploys to a unique preview branch on the isolated host. Open the
   preview URL in the run summary or environment link.

The preview job has no production Pages permission and runs no code from
the selected checkout with hosting credentials. Its flat static allowlist
excludes Cloudflare server-side worker/function and control files. It does
not modify the artifact or journal. Missing configuration fails only the
preview deployment job; the downloadable site is retained. Use the
environment branch restriction to prevent modified branch workflows from
accessing preview secrets. The GitHub Pages production workflow and
environment remain independent. Preview retention is managed by the preview
host; no promise of permanent URLs. No preview service is configured by
this repository itself.
