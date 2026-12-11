# System architecture

An orientation map of the implemented Substrate prototype. Start here
before the component guides. The native record is authoritative for the
project's objectives, decisions, evidence and standing; this technical
guide explains the implementation. It is not an additional ADR or a
replacement claim. See the [requirements](requirements.md) and
[roadmap](roadmap.md) for acceptance boundaries.

The four diagrams below are Mermaid source in this guide, rendered by
GitHub. They describe logical contracts and data flow, not separate
deployed services. The current implementation is an embedded Python /
SQLite system; most arrows are in-process calls or reads.

## 1. System and authority boundaries

```mermaid
flowchart TB
    contributor["Contributor / application"]
    legacy["Legacy Luria YAML + Markdown"]
    importer["Native import pilot"]
    compatibility["Legacy compatibility adapter<br/>separate normalized-fact plan"]
    subgraph local["This project's checkout"]
        journal["Authoritative semantic journal<br/>record/transactions/"]
        policy["Project validator and collaboration policy"]
        config["publication.toml + templates/"]
    end
    subgraph embedded["Embedded substrate"]
        wrapper["Journal wrapper<br/>replay and append"]
        tx["Native semantic transaction / replay"]
        plans["Native record + text + ontology + realization"]
        store["SQLite base facts + maintained projections"]
        selection["Coherent read / semantic selection"]
        publish["Renderer + verified bundle delivery"]
    end
    outputs["Derived context / site / Arrow / Parquet"]
    contributor -->|"journal workflow"| wrapper
    contributor -->|"direct SQLite authoring"| tx
    legacy --> importer --> tx
    legacy --> compatibility
    journal -->|"read exact prefix"| wrapper
    wrapper -->|"stage / replay"| tx
    tx --> plans --> store
    policy -.->|"validate candidate"| plans
    plans -->|"accepted candidate"| wrapper
    wrapper -->|"append one entry"| journal
    store --> selection --> publish --> outputs
    config -->|"presentation inputs"| publish
```

The journal-backed project workflow uses [native transactions](project-record.md)
to validate a candidate and publish one append-only journal entry. Its
SQLite working state is disposable; replay reconstructs it. A failed
journal append requires discarding the working materialization and reopening
the journal. The reusable library also permits a directly authored SQLite
record, in which case the SQLite record is the authority; no Git journal
is implicitly created. The optional native import pilot stages a bounded source snapshot as
native material. The older compatibility adapter maintains normalized
facts in a separate plan; it is not a native record or a claim of full
legacy governance parity. See [native import pilot](../reports/native-import-pilot.md)
and [legacy integration](luria-integration.md).

Native plans are cumulative **capability layers**, not service tiers:

| Layer | Responsibility | Implementation / detail |
| --- | --- | --- |
| Incremental kernel | Atomic base/derived tuple maintenance, dependency tracking and operator plan | [kernel.py](../luria_substrate/kernel.py) |
| Record | Object identity, revisions, lifecycle, independent relation assertions | [native.py](../luria_substrate/native.py), [native record](native-record.md) |
| TextRecord | Immutable fragments, compositions, selections, annotations, FTS5 | [text.py](../luria_substrate/text.py), [native text](native-text.md) |
| OntologyRecord | Native contracts, vocabularies, findings, transformation obligations | [ontology.py](../luria_substrate/ontology.py), [reflective ontology](reflective-ontology.md) |
| RealizationRecord | Queries, live views, captured realization manifests and freshness | [realization.py](../luria_substrate/realization.py), [incremental realization](incremental-realization.md) |
| Journal / interchange | Sequential Git transport, replay, reviewed changesets and checkpoints | [journal.py](../luria_substrate/journal.py), [semantic interchange](semantic-interchange.md) |
| Publication | Native scope selection, rendering, exact-byte verification; project-specific presentation and policy adapters | [publication.py](../luria_substrate/publication.py), [project/](../project/), [publication configuration](publication-configuration.md) |

The built-in plans have explicit manifests. Verified copy migration
reconstructs derived state while preserving semantic history; physical
JSON, compact and interned formats are separate from the logical model.
See [plan migration](plan-migration.md).

**Why this boundary?** [ADR-001](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-0000000000a6.html)
(dogfood), [ADR-002](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-0000000000af.html)
(journal transport), [ADR-003](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-0000000000b7.html)
(existing durability), [ADR-007](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-0000000000d2.html)
(verified copy), [DP-002](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-000000000047.html)
(derive projections).

## 2. Logical knowledge, attributed text and justification

```mermaid
flowchart LR
    identity["Stable object identity"]
    revision["Immutable object revision"]
    type["Type / field / vocabulary definitions"]
    relation["Independent relation assertion"]
    endpoint["Other identity"]
    composition["Composition revision"]
    placement["Placed occurrence<br/>ID + code-point interval"]
    fragment["Immutable attributed fragment"]
    annotation["Stand-off annotation revision"]
    selection["Pinned selection<br/>target + revision + intervals"]
    premise["Premise revision"]
    rationale["Justification rationale<br/>and exact premise pins"]
    identity -->|"has history"| revision
    revision -->|"classification / properties"| type
    relation -->|"source"| identity
    relation -->|"target"| endpoint
    revision -.->|"one material kind"| composition
    composition -->|"ordered"| placement -->|"source slice"| fragment
    annotation --> selection
    selection -->|"pins authored text"| composition
    selection -->|"or direct material"| fragment
    annotation -->|"justification value"| rationale -->|"reviewed at"| premise
    annotation -.->|"justified-by assertion"| endpoint
    endpoint -.->|"when used as a premise"| premise
```

This is a conceptual relationship diagram, not a physical table schema.
Types, fields, terms, vocabularies and predicates are themselves native
objects. An authored description is an ordinary property, not a structural
constraint; the reflective data dictionary exposes both. A composition is
a revisioned object containing ordered placements into attributed
fragments. Repeated use of the same fragment does not imply the same
occurrence. Selections pin half-open Unicode code-point intervals in one
material revision; annotations, graph assertions and their rationale can
evolve independently.

A justification annotation on a documentation body pins the exact span
and exact premise revisions; its live justified-by edges support traversal.
Changing an anchor or premise can require review independently. A new
anchor is a candidate until explicitly accepted, and reanchoring does not
implicitly repin premises. The diagram does not imply every annotation is
a justification, or that an assertion of support proves a conclusion.

**Why this model?** [DP-005](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-000000000057.html)
(independent distinctions), [DP-007](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-000000000062.html)
(origin versus evidence), [DP-011](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-00000000007d.html)
(persistent material), [ADR-005](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-0000000000c6.html)
(fragments and occurrences), [DP-013](https://dmarx.github.io/luria-substrate/entry-2e3e0996-2dc3-47e5-9dc4-632c7c1d272e.html)
(progressive justifiability). See [native text](native-text.md) and
[span justification](documentation-publication.md#span-level-justification).

## 3. Transaction and incremental maintenance

```mermaid
flowchart TD
    stage["Stage semantic commands<br/>actor, reason, expected head"]
    check["Resolve references and structural validity"]
    base["Apply candidate base deltas<br/>inside SQLite transaction"]
    keys["Update access paths and domains"]
    dirty["Dirty partitions<br/>including subscribers to empty keys"]
    eval["Evaluate deterministic operators<br/>in dependency order"]
    reads["Replace read sets and contributions"]
    union["Net changes to distinct union"]
    downstream["Invalidate downstream readers"]
    candidate["Candidate projections and text index"]
    validation{"Optional enforcement<br/>and project validator accept?"}
    commit["Atomic SQLite commit"]
    rollback["Rollback candidate"]
    stage --> check --> base --> keys --> dirty --> eval --> reads --> union
    union --> downstream --> eval
    union -->|"after producer and dependent work settles"| candidate
    candidate --> validation
    validation -->|"yes"| commit
    validation -->|"no"| rollback
    check -->|"invalid / stale"| rollback
```

An access path observes the complete matching set for an equality key,
including an empty set. Domain changes create or retire partitions.
Operators use declared tracked reads; their outputs are the distinct
union of partition contributions. A changed input can recompute a
partition without changing its output; only net output changes propagate.
The loop above is dependency-ordered propagation through a finite
operator DAG, not arbitrary recursive query execution.

Structural validity is separate from maintained contract findings and
the caller's enforcement policy. A validator may reject the fully
computed candidate. Semantic state, derived tuples, subscriptions and
text-index changes share a transaction; the independent journal
publication step is described in diagram 1. A full independent
evaluation is a verification oracle, not a required step in every
incremental commit. The equality-with-fresh-evaluation invariant is an
intended contract exercised by tests, not a formal proof.

**Why this mechanism?** [ADR-003](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-0000000000b7.html),
[ADR-004](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-0000000000bd.html)
(structural integrity, findings and enforcement), [DP-004](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-000000000051.html)
(counterfeit-rejecting checks), [DP-009](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-00000000006f.html)
(observable absence), [DP-010](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-000000000075.html)
(locality). See the [kernel correctness contract](../README.md#architecture-and-correctness-contract)
and [incremental realization](incremental-realization.md).

## 4. Realization, review and publication

```mermaid
flowchart TD
    record["One coherent committed record snapshot"]
    query["Native query definition + binding"]
    view["Live view<br/>follow / pin / query segments"]
    preview["Preview text + source and input manifest"]
    capture["Immutable captured composition<br/>+ original realization manifest"]
    baseline["Explicit document review baseline"]
    fresh["Compare current reliance<br/>and span premise pins"]
    status["Fresh / stale / blocked<br/>review state"]
    spec["Native publication specification"]
    selected["Semantic selection<br/>exact revision / dependency pins"]
    presentation["Trusted presentation snapshot<br/>config + mapped template / asset bytes"]
    renderer["Versioned renderer"]
    bundle["Verified output bundle + manifest"]
    record --> query --> view --> preview
    record --> view
    preview -->|"explicit transaction at committed base"| capture
    capture -->|"designated review capture"| baseline
    preview --> fresh
    baseline --> fresh --> status
    record --> spec
    record --> selected
    spec --> selected
    preview --> selected
    status --> selected
    selected --> renderer
    presentation --> renderer --> bundle
```

A live view is a maintained selection, not frozen material. Query results
and nested source occurrences contribute to its manifest. An explicit
capture preserves the realization of the committed base, including the
original source correspondence; its new placement IDs are not the same as
the view's occurrence paths. A document's publication and reliance views
are distinct. A reviewed baseline is a designated capture, not just any
capture; child passage review and span justification status also affect
document freshness. Historical capture text remains readable when the
live source changes. No automatic rewrite, reanchor, promotion or
withdrawal follows from a freshness result.

Native publication specifications choose record, context, views or
ontology scope. Context publications inject governing material separately
from non-governing evidence and documentation. Ontology reflection is a
read-time selection, not a general maintained non-text query. A trusted
presentation snapshot independently maps renderer roles to resources.
Selection/review identity, presentation identity and exact output hashes
are separate. Template-only changes do not acknowledge semantic review.
Text stdout has no persisted bundle manifest. An output bundle is a
derived artifact, not a backup, authorization boundary or proof of
correctness. Checkpoints and reviewed changesets retain separate replay
and mutation contracts.

**Why this split?** [ADR-006](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-0000000000cb.html)
(freeze before reliance), [DP-002](https://dmarx.github.io/luria-substrate/entry-dca5e000-0000-4000-8000-000000000047.html)
(derive projections), DP-005 and DP-013. See [documentation publication](documentation-publication.md),
[publication configuration](publication-configuration.md), [structured publication](columnar-publication.md)
and [semantic interchange](semantic-interchange.md).

## Where to inspect the actual record

```sh
python -m luria_substrate.project_record publish PUB-CONTRIBUTOR --stdout
python -m luria_substrate.project_record show DP-013
python -m luria_substrate.project_record publish PUB-DATA-DICTIONARY --stdout
python -m luria_substrate.project_record publications
```

The [published project record](https://dmarx.github.io/luria-substrate/)
exposes native histories, review states, style guide and data dictionary.
The diagrams here are maintained explanatory documentation, not an
automatically generated graph or a native reliance capture. Review them
when the corresponding contracts change; the native documentation review
mechanism does not yet track changes to external Mermaid source files.

## Deliberate omissions

The diagrams cover implemented contracts, not a target-state promise.
General relational queries, non-text query results and a maintained
justification inbox are separate work (#56–#58). Occurrence-level live
view anchors and live/historical search remain under #59/#60. Full legacy
governance parity, representative native-scale performance, operational
recovery and untrusted-agent authorization are not established. See the
[roadmap](roadmap.md), [requirements](requirements.md) and
[reports](../reports/README.md) rather than inferring support from a box
or arrow.
