"""Opt-in FancyDoc material operations over the existing Substrate record.

No change to default TextRecord, its operator plan, or the native journal.
Native transactions remain authoritative. The optional dependency is pinned
in the dedicated pilot workflow; no required runtime dependency is added.
"""
from uuid import UUID, uuid4
import fancydoc as fd

from luria_substrate import InvalidMutation, Placement, Selection, StaleHead, UnmappedSelection
from luria_substrate.native import _id
from luria_substrate.text import Realization, SourceSlice

FANCYDOC_SOURCE = "9e954c0f786eef3c9385b0c35042ff5edc095004"


class Resolver:
    """Resolve native exact material values; the caller owns the read snapshot."""
    def __init__(self, record):
        self.record = record

    def fragment(self, id):
        try:
            rev = self.record.revision(str(id), 1)
        except InvalidMutation as exc:
            raise fd.UnavailableMaterial(str(id)) from exc
        if rev.kind != "fragment":
            raise fd.MaterialError("expected fragment")
        body = rev.data["text"]
        return fd.Fragment(UUID(rev.id), body["content"], tuple(body["authors"]), body["source"])

    def composition(self, address):
        try:
            rev = self.record.revision(str(address.composition), address.revision)
        except InvalidMutation as exc:
            raise fd.UnavailableMaterial(str(address)) from exc
        if rev.kind != "composition":
            raise fd.MaterialError("expected composition")
        return fd.CompositionRevision(address, tuple(
            fd.Placement(UUID(pid), fd.MaterialRange(UUID(fragment), fd.Interval(a,b)))
            for pid,fragment,a,b in rev.data["text"]["pieces"]
        ))


def _address(rev):
    if rev.kind == "fragment":
        return fd.FragmentAddress(UUID(rev.id))
    if rev.kind == "composition":
        return fd.CompositionAddress(UUID(rev.id), rev.number)
    raise InvalidMutation("expected text material")


def _sequence(record, target, revision=None):
    rev = record.revision(_id(target), revision)
    resolver = Resolver(record)
    return rev, resolver, fd.resolve(_address(rev), resolver)


def realize(record, target, revision=None):
    """Delegate exact material rendering and mapping; preserve native return shape."""
    with record.snapshot():
        try:
            rev, resolver, sequence = _sequence(record, target, revision)
            text = sequence.render(resolver)
            sources = tuple(SourceSlice(
                str(span.run.lineage[0].placement) if rev.kind == "composition" else None,
                str(span.run.material.fragment),
                span.run.material.interval.start, span.run.material.interval.end,
                span.output.start, span.output.end
            ) for span in sequence.source_map())
            return Realization(rev.id, rev.number, text, sources, rev.kind)
        except fd.MaterialError as exc:
            raise InvalidMutation(str(exc)) from exc


def read_selection(record, selection):
    """Keep the native interval boundaries, rather than concatenating selections."""
    with record.snapshot():
        try:
            _, resolver, sequence = _sequence(record, selection.target, selection.revision)
            return tuple(sequence.slice(a,b).render(resolver) for a,b in selection.intervals)
        except fd.MaterialError as exc:
            raise InvalidMutation(str(exc)) from exc


def origins(record, selection):
    """Translate clipped source maps back to native absolute output coordinates."""
    with record.snapshot():
        try:
            rev, _, sequence = _sequence(record, selection.target, selection.revision)
            return tuple(SourceSlice(
                str(span.run.lineage[0].placement) if rev.kind == "composition" else None,
                str(span.run.material.fragment),
                span.run.material.interval.start, span.run.material.interval.end,
                a + span.output.start, a + span.output.end
            ) for a,b in selection.intervals for span in sequence.trace(a,b))
        except fd.MaterialError as exc:
            raise InvalidMutation(str(exc)) from exc


def reanchor(record, selection, revision=None):
    with record.snapshot():
        old = record.revision(selection.target, selection.revision)
        new = record.revision(selection.target, revision)
        if old.kind != "composition" or new.kind != "composition":
            raise InvalidMutation("reanchor requires composition placement continuity")
        resolver = Resolver(record)
        a, b = _address(old), _address(new)
        try:
            selected = fd.Selection(a, tuple(fd.Interval(i,j) for i,j in selection.intervals))
            result = fd.reanchor(selected, resolver.composition(a), resolver.composition(b))
        except fd.MaterialError as exc:
            raise InvalidMutation(str(exc)) from exc
        if result.status != "exact":
            raise UnmappedSelection(result.reason)
        return Selection(selection.target, new.number,
                         tuple((i.start,i.end) for i in result.selection.intervals))


def stage_replace(transaction, target, start, end, content, *, authors=None, source=None,
                  allocate=uuid4):
    """Propose with FancyDoc, stage through the existing native transaction API.

    Like native replace_range, one edit per composition per transaction; the
    native transaction lease is authoritative. This adapter handles only
    the existing flat placement format, not FancyDoc's richer lineage.
    It introduces no independent store or commit.
    """
    record = transaction.record
    with record.snapshot() as head:
        if head != transaction.expected_head:
            raise StaleHead("material edit base differs from transaction base")
        rev = record.revision(_id(target))
        if rev.kind != "composition":
            raise InvalidMutation("replace_range requires composition")
        if rev.data.get("realization") is not None:
            raise InvalidMutation("captured compositions are immutable")
        resolver = Resolver(record)
        try:
            base = resolver.composition(_address(rev))
            if not isinstance(content, str):
                raise fd.MaterialError("expected text")
            if content:
                f = fd.Fragment.introduce(content, transaction.actor if authors is None else authors,
                                          source=source, id=allocate())
                replacement, fragments = fd.from_fragment(f), (f,)
            else:
                replacement, fragments = fd.AttributedSequence(), ()
            change = fd.replace_range(base, start, end, replacement, new_fragments=fragments,
                                      allocate=allocate)
            if any(p.lineage for p in change.placements):
                raise fd.MaterialError("native flat format cannot persist richer trace steps")
        except fd.MaterialError as exc:
            raise InvalidMutation(str(exc)) from exc
        for fragment in change.new_fragments:
            transaction.fragment(fragment.text, authors=fragment.authors, source=fragment.source,
                                 object_id=str(fragment.id))
        transaction.revise_composition(target, [
            Placement(str(p.id), str(p.material.fragment), p.material.interval.start,
                      p.material.interval.end) for p in change.placements
        ])
        return change
