# substrate_project/migrations.py
"""One-off record migrations, kept as the provenance of their journal entries."""
from __future__ import annotations

from luria_substrate.documentation import stage_sections
from luria_substrate.realization import Segment

from .profile import PROFILE
from .record import ENTRY_TYPES, _members, resolve

DOC_PATH, CATALOG_BINDING = PROFILE.path_field, PROFILE.catalog_binding
UNATTRIBUTED, SECTION_TYPE = PROFILE.reason_field, PROFILE.section_type
ATTRIBUTED, PAGE_PREFIX = PROFILE.attribution, PROFILE.page_prefix


def migrate_pages(journal, *, actor, reason):
    """Journal entry 19: split whole-page DOCUMENTATION compositions into section views.

    Declares the section type, attribution predicate and reason field,
    retargets the catalog binding, and supersedes each page composition by
    its sections. Section material is sliced from the page's own pieces.
    """
    r = journal.record
    path_field, catalog = resolve(r, DOC_PATH), resolve(r, CATALOG_BINDING)
    old = sorted((r.get(oid).data["properties"][path_field], oid)
                 for oid in _members(r, "DOCUMENTATION"))
    tx = r.transaction(actor=actor, reason=reason)
    reason_field = tx.define_field("string", code=UNATTRIBUTED)
    section_type = tx.define_type(fields=[path_field, reason_field], required=[path_field],
                                  closed=True, code=SECTION_TYPE)
    tx.define_predicate(source_types=[section_type],
                        target_types=[resolve(r, kind) for kind in ENTRY_TYPES], code=ATTRIBUTED)
    binding = r.get(catalog).data["realization"]
    tx.revise_binding(catalog, binding["query"], {"type": section_type})
    for path, oid in old:
        page = r.realize(oid)
        sections = stage_sections(tx, page.text, page.sources, route=path,
                                  type_id=section_type, path_field=path_field)
        tx.view([Segment.follow(s) for s in sections], code=PAGE_PREFIX + path)
        tx.supersede(oid, sections)
    return journal.append(tx)
