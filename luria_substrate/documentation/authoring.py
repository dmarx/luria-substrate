# luria_substrate/documentation/authoring.py
"""Section-preserving page writes and attribution transactions."""
from __future__ import annotations

from ..journal import JournalError
from ..kernel import StaleHead
from ..realization import Segment
from ..text import Placement
from .profile import resolve
from .sections import attribution_edges, heading, page_sections, pages, split_sections


def _common(a, b):
    """Lengths of the shared prefix and the non-overlapping shared suffix."""
    prefix = 0
    while prefix < min(len(a), len(b)) and a[prefix] == b[prefix]:
        prefix += 1
    suffix = 0
    while (suffix < min(len(a), len(b)) - prefix
           and a[len(a) - 1 - suffix] == b[len(b) - 1 - suffix]):
        suffix += 1
    return prefix, suffix


def _withdraw_section(tx, record, profile, section):
    # A live attribution from a withdrawn section is a retired-source finding.
    for relation, _ in attribution_edges(record, profile, section):
        tx.withdraw(relation)
    tx.withdraw(section)


def stage_page(tx, record, profile, path, text, *, view=None):
    """Reconcile edited page text with its section identities.

    Unchanged sections are kept as they are. A changed section whose
    heading is unchanged is revised in place, keeping its identity, its
    attributions and its untouched material. Any other new section is
    created unreviewed, and sections no longer present are withdrawn
    together with their attribution edges.
    """
    profile.route(path)
    if not text.endswith("\n"):
        raise JournalError("a document must end with a newline")
    type_id, path_field = resolve(record, profile.section_type), resolve(record, profile.path_field)
    old = [] if view is None else [(s, record.realize(s).text) for s in page_sections(record, view)]
    chunks = [text[a:b] for a, b in split_sections(text)]
    unused = dict(old)
    chosen = [None] * len(chunks)
    for i, chunk in enumerate(chunks):
        match = next((s for s, t in unused.items() if t == chunk), None)
        if match is not None:
            chosen[i] = match
            del unused[match]
    for i, chunk in enumerate(chunks):
        if chosen[i] is not None:
            continue
        match = next((s for s, t in unused.items() if heading(t) == heading(chunk)), None)
        if match is not None:
            before = unused.pop(match)
            prefix, suffix = _common(before, chunk)
            tx.replace_range(match, prefix, len(before) - suffix,
                             chunk[prefix:len(chunk) - suffix])
        else:
            fragment = tx.fragment(chunk)
            match = tx.composition([Placement.slice(fragment, 0, len(chunk))],
                                   type_id=type_id, properties={path_field: path})
        chosen[i] = match
    for section in unused:
        _withdraw_section(tx, record, profile, section)
    if view is None:
        return tx.view([Segment.follow(s) for s in chosen], code=profile.page_prefix + path)
    if chosen != [s for s, _ in old]:
        tx.revise_view(view, [Segment.follow(s) for s in chosen])
    return view


def write_document(journal, profile, path, text, *, expected_head, actor, reason):
    record = journal.record
    if record.head != expected_head:
        raise StaleHead(f"expected {expected_head}, found {record.head}")
    profile.route(path)
    view = pages(record, profile).get(path)
    if view is not None and record.preview(view).text == text:
        raise JournalError("document source is unchanged")
    tx = record.transaction(actor=actor, reason=reason, expected_head=expected_head)
    stage_page(tx, record, profile, path, text, view=view)
    return journal.append(tx)


def stage_attribution(tx, record, profile, path, index, codes, *, unattributed=None):
    """Stage attribution edges from one section, or record why none apply."""
    if bool(codes) == bool(unattributed):
        raise JournalError("give entry codes or an unattributed reason, not both or neither")
    view = pages(record, profile).get(path)
    if view is None:
        raise JournalError(f"unknown documentation route: {path}")
    sections = page_sections(record, view)
    if not 0 <= index < len(sections):
        raise JournalError(f"{path} has no section {index}")
    section = sections[index]
    existing = {target for _, target in attribution_edges(record, profile, section)}
    reason_field = resolve(record, profile.reason_field)
    properties = record.get(section).data["properties"]
    if unattributed:
        if existing:
            raise JournalError("section already has attributions; retract them first")
        tx.revise(section, properties={**properties, reason_field: unattributed})
        return section
    predicate = resolve(record, profile.attribution)
    for code in codes:
        target = resolve(record, code)
        if target in existing:
            raise JournalError(f"section already attributed to {code}")
        existing.add(target)
        tx.relate(section, predicate, target)
    if reason_field in properties:
        tx.revise(section, properties={k: v for k, v in properties.items() if k != reason_field})
    return section


def attribute(journal, profile, path, index, codes, *, expected_head, actor, reason,
              unattributed=None):
    record = journal.record
    if record.head != expected_head:
        raise StaleHead(f"expected {expected_head}, found {record.head}")
    tx = record.transaction(actor=actor, reason=reason, expected_head=expected_head)
    stage_attribution(tx, record, profile, path, index, codes, unattributed=unattributed)
    return journal.append(tx)
