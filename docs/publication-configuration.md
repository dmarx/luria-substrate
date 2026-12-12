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

The existing GitHub Pages site is also the opt-in preview target. No
external hosting or credentials are needed. To publish a PR revision:

1. Open Actions > Human record publication > Run workflow.
2. Select main in the workflow branch dropdown. Enter a same-repository
   PR branch, tag or commit SHA in the preview_ref input.
3. Run the workflow. The read-only build checks out the selected revision,
   runs the ordinary publication tests and builds the site with its exact
   source SHA in the footer and manifest. A separate GitHub Pages deployment
   job publishes the artifact to the normal public site.
4. Open the Pages URL in the deployment summary. The summary identifies
   the exact source and warns when it is a preview.
5. To restore main, dispatch again from main with preview_ref empty.
   A subsequent successful main push deployment also restores main.

Manual preview deployment intentionally replaces the entire production
site. It is public and not a new governing record or journal adoption.
Ordinary pull_request runs and manual dispatches from non-main workflow
branches never deploy; an explicit preview_ref on a non-main workflow
branch is rejected. Keep the github-pages environment restricted to
main: the workflow ref, not the checked-out artifact source, determines
the deployment branch. The deploy job has no checkout of the selected
branch, and all deployment jobs share the existing Pages concurrency
group. Deployment order follows GitHub Actions scheduling, not a guarantee
that main is always the latest deployment; explicitly restore main when
finished previewing. Only preview trusted, public content.

Every successful build still uploads the complete static site and links
to its artifact in the run summary. For a private local inspection,
extract it and run `python -m http.server 8000` in that directory.
