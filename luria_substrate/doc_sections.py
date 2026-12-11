# luria_substrate/doc_sections.py
"""Documentation pages as native views over attributable section compositions.

A page is a live view (code ``PAGE/<route>``) that follows, in order, the
DOCUMENTATION-SECTION compositions carrying the same documentation-path.
Each section may assert ``attributed-to`` edges to the record entries it
describes. An attribution is not reliance (depends-on), not evidence for
the entry and not authorship of the text: fragment authors remain separate.
A section with neither an attribution nor an unattributed-reason has not
been reviewed; the two kinds of absence are kept distinct.
"""
from __future__ import annotations

import re

from .journal import JournalError
from .project_record import ENTRY_TYPES, _members, resolve
from .realization import Segment
from .text import Placement

SECTION_TYPE = "DOCUMENTATION-SECTION"
ATTRIBUTED = "attributed-to"
UNATTRIBUTED = "unattributed-reason"
DOC_PATH = "documentation-path"
PAGE_PREFIX = "PAGE/"
CATALOG_BINDING = "DOCUMENTATION-CATALOG"
GENERATED = frozenset(("docs/README.md", "docs/governance.md"))
_FENCE = re.compile(r"^ {0,3}(```|~~~)")


def split_sections(text):
    """Half-open spans that start at the page or at a level-two heading.

    Headings inside fenced code are content. Indented code is not a
    heading because a heading must start in column one.
    """
    if not text:
        raise ValueError("cannot split empty text")
    starts, fence, offset = [0], None, 0
    for line in text.splitlines(keepends=True):
        marker = _FENCE.match(line)
        if marker:
            if fence is None:
                fence = marker.group(1)
            elif marker.group(1) == fence:
                fence = None
        elif fence is None and line.startswith("## ") and offset:
            starts.append(offset)
        offset += len(line)
    return list(zip(starts, [*starts[1:], len(text)]))


def heading(text):
    return text.partition("\n")[0].lstrip("#").strip()


def page_sections(record, view):
    rev = record.get(view)
    if rev is None or rev.kind != "view":
        raise JournalError(f"not a documentation page view: {view}")
    segments = [Segment(*row) for row in rev.data["realization"]["segments"]]
    if any(segment.mode != "follow" for segment in segments):
        raise JournalError(f"page view {rev.data['code']} must only follow sections")
    return [segment.target for segment in segments]


def section_route(record, section):
    return record.get(section).data["properties"][resolve(record, DOC_PATH)]


def stage_sections(tx, text, sources, *, route, type_id, path_field):
    """Create sections over existing (fragment, start, end) source slices.

    ``sources`` are SourceSlice values covering ``text``; sections reuse
    the material rather than copying it, so authorship and identity of the
    original fragment are preserved.
    """
    created = []
    for start, end in split_sections(text):
        placements = [Placement.slice(c.fragment, c.start, c.end) for s in sources
                      if (c := s.clip(start, end)) is not None]
        created.append(tx.composition(placements, type_id=type_id,
                                      properties={path_field: route}))
    return created


def attribution_edges(record, section):
    """(relation, target) for live attributed-to assertions from a section.

    No native access path indexes relations by source; scan the small
    asserted-relation projection.
    """
    predicate = resolve(record, ATTRIBUTED)
    return sorted((rel, target) for source, pred, target, rel
                  in record.facts("asserted_relation")
                  if source == section and pred == predicate)


def attributions(record, section):
    return [target for _, target in attribution_edges(record, section)]


def documented_by(record, entry):
    predicate = resolve(record, ATTRIBUTED)
    return sorted(source for source, _, _ in record.lookup("incoming", (predicate, entry)))


def route(path):
    if (path in GENERATED or
            (path not in {"README.md", "AGENTS.md"}
             and re.fullmatch(r"docs/[a-z0-9]+(?:-[a-z0-9]+)*\.md", path) is None)):
        raise JournalError(f"invalid authored documentation route: {path}")
    return path


def pages(record):
    """Map each route to its page view and check it against the section catalog."""
    members = record.query_result(resolve(record, CATALOG_BINDING))["members"]
    if set(members) != _members(record, SECTION_TYPE):
        raise JournalError("documentation membership differs from the native catalog query")
    by_route = {}
    for section in members:
        by_route.setdefault(route(section_route(record, section)), set()).add(section)
    views = {record.get(oid).data["code"].removeprefix(PAGE_PREFIX): oid
             for oid, _ in record.lookup("realization_kind", ("view",))
             if (record.get(oid).data["code"] or "").startswith(PAGE_PREFIX)
             and not record.get(oid).data["withdrawn"]}
    for path in sorted(views.keys() - by_route.keys()):
        raise JournalError(f"page view {PAGE_PREFIX}{path} has no catalogued sections")
    result = {}
    for path, sections in sorted(by_route.items()):
        view = views.get(path)
        followed = [] if view is None else page_sections(record, view)
        if len(set(followed)) != len(followed) or set(followed) != sections:
            raise JournalError(f"page view {PAGE_PREFIX}{path} differs from its catalogued sections")
        result[path] = view
    return result


def _locate(record, routes):
    where = {}
    for route, view in routes.items():
        for index, section in enumerate(page_sections(record, view)):
            where[section] = (route, index)
    return where


def audit(record):
    """Report review state; this is information, not an enforcement rule."""
    where = _locate(record, pages(record))
    standing = {oid: record.get(record.get(oid).data["standing"]).data["code"]
                for kind in ENTRY_TYPES for oid in _members(record, kind)}
    reason_field = resolve(record, UNATTRIBUTED)
    report = {"pending": [], "reviewed_none": [], "non_active": [],
              "revised_since_attribution": [], "attributed": 0, "sections": len(where)}
    for section, (route, index) in sorted(where.items(), key=lambda item: item[1]):
        rev = record.get(section)
        row = {"route": route, "index": index,
               "heading": heading(record.realize(section).text)}
        edges = attribution_edges(record, section)
        reason = rev.data["properties"].get(reason_field)
        if not edges:
            report["reviewed_none" if reason else "pending"].append(
                {**row, "reason": reason} if reason else row)
            continue
        report["attributed"] += 1
        targets = [record.get(t).data["code"] for _, t in edges]
        for _, target in edges:
            if standing.get(target) != "Active":
                report["non_active"].append({**row, "entry": record.get(target).data["code"],
                                             "standing": standing.get(target)})
        latest = max(record.get(rel).commit for rel, _ in edges)
        if rev.commit > latest:
            report["revised_since_attribution"].append({**row, "entries": targets})
    return report


def migrate_pages(journal, *, actor, reason):
    """One-off: split whole-page DOCUMENTATION compositions into section views.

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
