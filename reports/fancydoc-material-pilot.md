# Opt-in FancyDoc compatibility pilot

**Bounded experiment, not a default implementation change or fulfillment
assessment.** Compare an independent addressable-material library to the current
native implementation at Git 9ec678caaf147fa4e20f800e3269ad236cb091f9, journal head 127.
Optional dependency: [FancyDoc at 9e954c0](https://github.com/dmarx/fancydoc/tree/9e954c0f786eef3c9385b0c35042ff5edc095004).

The [adapter](../project/fancydoc_pilot.py) translates native UUIDs to UUID
values without reallocating identities, maps flat placement descriptors into
FancyDoc composition revisions, delegates realization, selection clipping,
reanchoring and edit computation, then translates back to existing native
return values and transaction operations. Native placement UUIDs, text offsets,
revision numbers and original attribution remain unchanged. The existing
native validation, transaction lease, maintenance and FTS remain in control.
No default import, packaging change, native operator change or new dependency
for ordinary Substrate use.

The pinned comparison workflow runs the existing text and material tests,
plus optional adapter fixtures over JSON, compact and interned native stores.
The fixture exercises edit + semantic write in one transaction, historical
retrieval, original and shared material, annotation continuity, query capture,
search, stale transaction and candidate rollback, and bounded native
composition history replay into FancyDoc's normalized SQLite adapter.
The full journal probe compares every historical fragment and composition
revision at the frozen head, text and exact source maps, plus edge selections.
It uses the native implementation as reference, not an independent history
replay oracle. No performance comparison is performed.

## Boundaries

This is a project-only compatibility seam, not a general material migration
or a replacement of Substrate's native text kernel. It preserves leaf and
native occurrence correspondence; the richer persistent intermediate lineage
in FancyDoc is not representable in the current native flat placement payload.
The adapter rejects rather than silently persists richer lineage. Query
selection, live views, capture manifests, ontology and annotation lifecycle
remain native host concerns. A captured composition stays immutable.
No promotion of REQ-013 or assessment of REQ-008/REQ-009 is implied.

Run from the source checkout with FancyDoc's pinned checkout on PYTHONPATH:

    python -m unittest discover -s tests -p test_fancydoc_pilot.py -v
    python -m project.fancydoc_record_probe record/transactions

## Observed results

[Dedicated run 49364895291](https://github.com/dmarx/luria-substrate/actions/runs/49364895291) on the first pilot commit passed all four adapter fixtures, eight native text tests and two native material-realization tests. The full native journal comparison passed for 238 fragment revisions, 287 composition revisions, 2,515,050 Unicode code points, 2,598 source spans and 525 nonempty selection checks. The native observation OBS-075 was then prepared and validated using Journal.append on a disposable copy and its exact emitted bytes committed in this PR. The follow-up workflow checks the extended journal without filing another observation. The pilot runs only on its branch or explicit workflow dispatch, not as a mandatory dependency for other PRs. A changed journal base requires a reviewed semantic rebase. No automatic adoption of the dependency.
