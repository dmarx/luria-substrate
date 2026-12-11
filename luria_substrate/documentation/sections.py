# luria_substrate/documentation/sections.py
"""Pages as native live views over ordered section compositions.

A page is a view coded ``<page_prefix><route>`` that follows, in order,
the section compositions carrying that route. A section may assert the
profile's attribution predicate to the record entries it describes; that
is not reliance, evidence or authorship (fragment authors stay separate).
A section with neither an attribution nor a reason has not been reviewed.
"""
from __future__ import annotations

import re

from ..journal import JournalError
from ..realization import Segment
from ..text import Placement
from .profile import members, resolve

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


def section_route(record, profile, section):
    return record.get(section).data["properties"][resolve(record, profile.path_field)]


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


def attribution_edges(record, profile, section):
    """(relation, target) for live attribution assertions from a section.

    No native access path indexes relations by source; scan the small
    asserted-relation projection.
    """
    predicate = resolve(record, profile.attribution)
    return sorted((rel, target) for source, pred, target, rel
                  in record.facts("asserted_relation")
                  if source == section and pred == predicate)


def attributions(record, profile, section):
    return [target for _, target in attribution_edges(record, profile, section)]


def documented_by(record, profile, entry):
    predicate = resolve(record, profile.attribution)
    return sorted(source for source, _, _ in record.lookup("incoming", (predicate, entry)))


def pages(record, profile):
    """Map each route to its page view and check it against the section catalog."""
    catalog = record.query_result(resolve(record, profile.catalog_binding))["members"]
    if set(catalog) != members(record, profile.section_type):
        raise JournalError("documentation membership differs from the native catalog query")
    by_route = {}
    for section in catalog:
        path = profile.route(section_route(record, profile, section))
        by_route.setdefault(path, set()).add(section)
    views = {record.get(oid).data["code"].removeprefix(profile.page_prefix): oid
             for oid, _ in record.lookup("realization_kind", ("view",))
             if (record.get(oid).data["code"] or "").startswith(profile.page_prefix)
             and not record.get(oid).data["withdrawn"]}
    for path in sorted(views.keys() - by_route.keys()):
        raise JournalError(f"page view {profile.page_prefix}{path} has no catalogued sections")
    result = {}
    for path, sections in sorted(by_route.items()):
        view = views.get(path)
        followed = [] if view is None else page_sections(record, view)
        if len(set(followed)) != len(followed) or set(followed) != sections:
            raise JournalError(f"page view {profile.page_prefix}{path} differs from its catalogued sections")
        result[path] = view
    return result


def _locate(record, routes):
    where = {}
    for path, view in routes.items():
        for index, section in enumerate(page_sections(record, view)):
            where[section] = (path, index)
    return where


def _standing(record, oid):
    term = record.get(oid).data["standing"]
    return record.get(term).data["code"] if term else None


def audit(record, profile):
    """Report review state; this is information, not an enforcement rule."""
    where = _locate(record, pages(record, profile))
    reason_field = resolve(record, profile.reason_field)
    report = {"pending": [], "reviewed_none": [], "non_current": [],
              "revised_since_attribution": [], "attributed": 0, "sections": len(where)}
    for section, (path, index) in sorted(where.items(), key=lambda item: item[1]):
        rev = record.get(section)
        row = {"route": path, "index": index,
               "heading": heading(record.realize(section).text)}
        edges = attribution_edges(record, profile, section)
        reason = rev.data["properties"].get(reason_field)
        if not edges:
            report["reviewed_none" if reason else "pending"].append(
                {**row, "reason": reason} if reason else row)
            continue
        report["attributed"] += 1
        targets = [record.get(t).data["code"] for _, t in edges]
        for _, target in edges:
            standing = _standing(record, target)
            if profile.current_standing is not None and standing != profile.current_standing:
                report["non_current"].append({**row, "entry": record.get(target).data["code"],
                                              "standing": standing})
        latest = max(record.get(rel).commit for rel, _ in edges)
        if rev.commit > latest:
            report["revised_since_attribution"].append({**row, "entries": targets})
    return report
