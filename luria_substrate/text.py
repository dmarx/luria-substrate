"""Attributed, revision-pinned text on the native incremental record.

Offsets are zero-based Unicode code points, half-open. Placements are
immutable descriptors scoped to a composition; a new occurrence needs a
new ID. The initial sequence representation is a list, not a piece tree.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable
from uuid import uuid4

from .kernel import AccessPath, Collection, Domain, Operator, StaleHead
from .native import (EDITABLE, KINDS, InvalidMutation, ObjectRevision, Record,
                     Transaction, _id, canonical)

TEXT_KINDS = frozenset(("fragment", "composition", "annotation"))


def _interval(start, end):
    if type(start) is not int or type(end) is not int or not 0 <= start < end:
        raise InvalidMutation("expected nonempty half-open code-point interval")


def _text(value):
    if type(value) is not str or "\0" in value:
        raise InvalidMutation("text must be a Unicode string without NUL")
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise InvalidMutation("text must contain Unicode scalar values") from exc
    return value


@dataclass(frozen=True)
class Placement:
    id: str
    fragment: str
    start: int
    end: int

    def __post_init__(self):
        _id(self.id)
        _id(self.fragment)
        _interval(self.start, self.end)

    @classmethod
    def slice(cls, fragment, start, end):
        return cls(str(uuid4()), fragment, start, end)

    def row(self):
        return [self.id, self.fragment, self.start, self.end]


@dataclass(frozen=True)
class Selection:
    target: str
    revision: int
    intervals: tuple[tuple[int, int], ...]

    def __post_init__(self):
        _id(self.target)
        if type(self.revision) is not int or self.revision < 1:
            raise InvalidMutation("selection needs a positive revision number")
        intervals = tuple(tuple(pair) for pair in self.intervals)
        if not intervals:
            raise InvalidMutation("selection must contain at least one interval")
        last = 0
        for start, end in intervals:
            _interval(start, end)
            if start < last:
                raise InvalidMutation("selection intervals must be ordered and nonoverlapping")
            last = end
        object.__setattr__(self, "intervals", intervals)

    def data(self):
        return [self.target, self.revision, [list(pair) for pair in self.intervals]]


@dataclass(frozen=True)
class SourceSlice:
    placement: str | None
    fragment: str
    start: int
    end: int
    output_start: int
    output_end: int

    def clip(self, start, end):
        left, right = max(start, self.output_start), min(end, self.output_end)
        if left >= right:
            return None
        return SourceSlice(self.placement, self.fragment,
                           self.start + left - self.output_start,
                           self.start + right - self.output_start, left, right)


@dataclass(frozen=True)
class Realization:
    """Revision-specific material, not a live view or a synthetic placement."""
    target: str
    revision: int
    text: str
    sources: tuple[SourceSlice, ...]
    kind: str

    def origins(self, selection: Selection):
        if (selection.target, selection.revision) != (self.target, self.revision):
            raise InvalidMutation("selection belongs to a different realization")
        if selection.intervals[-1][1] > len(self.text):
            raise InvalidMutation("selection outside realization")
        return tuple(clipped for start, end in selection.intervals
                     for source in self.sources
                     if (clipped := source.clip(start, end)) is not None)


@dataclass(frozen=True)
class SearchHit:
    target: str
    revision: int
    kind: str
    text: str
    intervals: tuple[tuple[int, int], ...]
    score: float | None

    @property
    def selection(self):
        return Selection(self.target, self.revision, self.intervals) if self.intervals else None


@dataclass(frozen=True)
class AnnotationReview:
    """Read-only assessment of a pinned annotation against a committed head.

    A candidate establishes only exact material continuity, not meaning.
    """
    head: int
    annotation: str
    annotation_revision: int
    anchor: Selection
    target_revision: int
    layer: str
    status: str
    candidate: Selection | None
    reason: str


class UnmappedSelection(InvalidMutation):
    """Exact placement-based remapping could not establish continuity."""


def _map(pieces):
    offset = 0
    for pid, fragment, start, end in pieces:
        length = end - start
        yield SourceSlice(pid, fragment, start, end, offset, offset + length)
        offset += length


def _current_text(key, reader):
    oid, = key
    _, kind, _, _, payload = next(iter(reader.lookup("current_of", key)))
    data = json.loads(payload)
    if data["withdrawn"]:
        return set()
    if kind == "fragment":
        return {(oid, data["text"]["content"])}
    pieces = data["text"]["pieces"]
    texts = {}
    for _, fragment, _, _ in pieces:
        if fragment not in texts:
            (_, _, _, encoded), = reader.lookup("revision_of", (fragment, 1))
            texts[fragment] = json.loads(encoded)["text"]["content"]
    return {(oid, "".join(texts[f][a:b] for _, f, a, b in pieces))}


def _placement_map(key, reader):
    oid, = key
    _, _, _, _, payload = next(iter(reader.lookup("current_of", key)))
    data = json.loads(payload)
    if data["withdrawn"]:
        return set()
    return {(oid, s.placement, s.fragment, s.start, s.end, s.output_start, s.output_end)
            for s in _map(data["text"]["pieces"])}


def _annotation(key, reader):
    oid, = key
    _, _, _, _, payload = next(iter(reader.lookup("current_of", key)))
    data = json.loads(payload)
    if data["withdrawn"]:
        return set()
    text = data["text"]
    target, revision, intervals = text["selection"]
    return {(target, revision, oid, text["layer"], canonical(intervals), canonical(text["value"]))}


def _domain(kind):
    return Domain("text_kind", (kind,), (0,))


COLLECTIONS = (
    Collection("fragment_text", 2), Collection("realized_text", 2),
    Collection("placement_map", 7), Collection("text_annotation", 6),
)
PATHS = (
    AccessPath("text_kind", "identity", (1,)),
    AccessPath("fragment_content", "fragment_text", (0,)),
    AccessPath("realization_content", "realized_text", (0,)),
    AccessPath("composition_placements", "placement_map", (0,)),
    AccessPath("fragment_occurrences", "placement_map", (2,)),
    AccessPath("annotations_at", "text_annotation", (0, 1)),
    AccessPath("annotations_by_layer", "text_annotation", (3,)),
)
OPERATORS = (
    Operator("fragment_text", "fragment_text", ("current_of",), _current_text, _domain("fragment")),
    Operator("realized_text", "realized_text", ("current_of", "revision_of"),
             _current_text, _domain("composition")),
    Operator("placement_map", "placement_map", ("current_of",), _placement_map, _domain("composition")),
    Operator("text_annotation", "text_annotation", ("current_of",), _annotation, _domain("annotation")),
)


class TextRecord(Record):
    """Opt-in native plan including text projections and transactional FTS5.

    No migration of Phase 5 databases yet. Native and text plans share the
    same revision representation and transaction boundary.
    """
    def __init__(self, filename: str | Path = ":memory:", *, collections=(), paths=(), operators=(), storage="json"):
        super().__init__(filename, collections=COLLECTIONS + tuple(collections),
                         paths=PATHS + tuple(paths), operators=OPERATORS + tuple(operators), storage=storage)
        db = self._store.db
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS text_search_key "
                       "(rowid INTEGER PRIMARY KEY, object_id TEXT UNIQUE NOT NULL)")
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS text_search USING fts5(body)")
            db.execute("CREATE TABLE IF NOT EXISTS text_search_state "
                       "(singleton INTEGER PRIMARY KEY CHECK(singleton=1), head INTEGER NOT NULL)")
            row = db.execute("SELECT head FROM text_search_state WHERE singleton=1").fetchone()
            if row != (self.head,):
                self._rebuild_search()
            db.commit()
        except BaseException:
            self.close()
            raise

    def transaction(self, *, actor: str, reason: str, expected_head: int | None = None):
        return TextTransaction(self, actor, reason, self.head if expected_head is None else expected_head)

    def revision(self, oid, number=None):
        if number is None:
            rev = self.get(oid)
        else:
            if type(number) is not int or number < 1:
                raise InvalidMutation("invalid revision number")
            rows = self.lookup("revision_of", (_id(oid), number))
            if not rows:
                raise InvalidMutation("unknown object revision")
            (_, kind), = self.lookup("identity_of", (oid,))
            _, _, commit, payload = next(iter(rows))
            rev = ObjectRevision(oid, kind, number, commit, payload)
        if rev is None:
            raise InvalidMutation("unknown object identity")
        return rev

    def realize(self, target, revision=None):
        """Read exact attributed material, with a source map, at one revision.

        A direct fragment maps to itself without a placement. Compositions,
        including captures, preserve the identity of each placement.
        Historical material remains readable irrespective of live standing.
        Live views require preview/capture, not a material revision alone.
        """
        with self.snapshot():
            rev = self.revision(target, revision)
            if rev.kind == "fragment":
                text = rev.data["text"]["content"]
                sources = (SourceSlice(None, rev.id, 0, len(text), 0, len(text)),) if text else ()
                return Realization(rev.id, rev.number, text, sources, rev.kind)
            if rev.kind != "composition":
                raise InvalidMutation("expected text material")
            pieces = rev.data["text"]["pieces"]
            texts = {}
            for _, fragment, _, _ in pieces:
                if fragment not in texts:
                    texts[fragment] = self.revision(fragment, 1).data["text"]["content"]
            return Realization(rev.id, rev.number,
                               "".join(texts[f][a:b] for _, f, a, b in pieces),
                               tuple(_map(pieces)), rev.kind)

    def read_selection(self, selection):
        with self.snapshot():
            text = self.realize(selection.target, selection.revision).text
            if selection.intervals[-1][1] > len(text):
                raise InvalidMutation("selection outside text")
            return tuple(text[a:b] for a, b in selection.intervals)

    def annotations(self, selection, *, layer=None):
        """Live annotations overlapping an exact revision-specific selection."""
        with self.snapshot():
            self.read_selection(selection)
            rows = self.lookup("annotations_at", (selection.target, selection.revision))
            return tuple(self.revision(oid) for _, _, oid, l, encoded, _ in sorted(rows)
                         if (layer is None or l == layer)
                         and any(a < d and c < b for a, b in selection.intervals
                                 for c, d in json.loads(encoded)))

    def annotation_review(self, annotation):
        """Assess an annotation without changing its anchor or standing."""
        with self.snapshot() as head:
            rev = self.get(annotation)
            if rev is None or rev.kind != "annotation":
                raise InvalidMutation("expected annotation identity")
            data = rev.data
            payload = data["text"]
            anchor = Selection(*payload["selection"])
            target = self.revision(anchor.target)
            layer = self.revision(payload["layer"])
            def result(status, reason, candidate=None):
                return AnnotationReview(head, rev.id, rev.number, anchor, target.number,
                                        layer.id, status, candidate, reason)
            if data["withdrawn"] or data["successors"]:
                return result("retired", "annotation withdrawn or superseded")
            if target.data["withdrawn"] or target.data["successors"]:
                return result("blocked", "target withdrawn or superseded")
            if layer.data["withdrawn"] or layer.data["successors"]:
                return result("blocked", "layer withdrawn or superseded")
            if target.number == anchor.revision:
                return result("current", "anchor pins the current target revision")
            if target.kind != "composition":
                return result("stale-unmapped", "no exact placement mapping for this target kind")
            try:
                candidate = self.reanchor(anchor, target.number)
            except UnmappedSelection as exc:
                return result("stale-unmapped", str(exc))
            return result("stale-mappable", "retained material; explicit review required", candidate)

    def annotation_reviews(self, target, *, layer=None):
        """Enumerate live annotations across all revisions of one target.

        The existing revision-specific index is used; no global scan or
        maintained lifecycle queue is implied. The result is one snapshot.
        """
        with self.snapshot():
            rev = self.revision(target)
            if rev.kind not in ("composition", "fragment"):
                raise InvalidMutation("expected text target")
            ids = {oid for version in self.history(target)
                   for _, _, oid, l, _, _ in self.lookup("annotations_at", (target, version.number))
                   if layer is None or l == layer}
            return tuple(self.annotation_review(oid) for oid in sorted(ids))

    def reanchor(self, selection, revision=None):
        """Conservative exact continuity via retained placement IDs.

        Insertions between covered placements may produce discontinuous
        ranges. Removed/split placements or changed relative order require
        review; no fuzzy quote matching or automatic annotation mutation.
        """
        with self.snapshot():
            before = self.realize(selection.target, selection.revision)
            if before.kind != "composition":
                raise InvalidMutation("reanchor requires composition placement continuity")
            after = self.realize(selection.target, revision)
            new = {s.placement: s for s in after.sources}
            result = []
            for start, end in selection.intervals:
                ranges = []
                for old in before.origins(Selection(selection.target, selection.revision, ((start, end),))):
                    mapped = new.get(old.placement)
                    if mapped is None or mapped.fragment != old.fragment or not (
                            mapped.start <= old.start < old.end <= mapped.end):
                        raise UnmappedSelection("selected placement was removed or split")
                    a = mapped.output_start + old.start - mapped.start
                    b = mapped.output_start + old.end - mapped.start
                    if (ranges and a < ranges[-1][1]) or (not ranges and result and a < result[-1][1]):
                        raise UnmappedSelection("selected placements changed relative order")
                    if ranges and ranges[-1][1] == a:
                        ranges[-1] = (ranges[-1][0], b)
                    else:
                        ranges.append((a, b))
                if not ranges:
                    raise UnmappedSelection("selection has no corresponding material")
                result.extend(ranges)
            return Selection(selection.target, after.revision, tuple(result))

    def _indexed_text(self, oid):
        for path in ("fragment_content", "realization_content"):
            rows = self.lookup(path, (oid,))
            if rows:
                (_, text), = rows
                return text
        return None

    def _update_search(self, identities):
        db = self._store.db
        for oid in sorted(identities):
            text = self._indexed_text(oid)
            key = db.execute("SELECT rowid FROM text_search_key WHERE object_id=?", (oid,)).fetchone()
            if key is not None:
                rowid, = key
                old = db.execute("SELECT body FROM text_search WHERE rowid=?", (rowid,)).fetchone()
                if text is not None and old == (text,):
                    continue  # provenance-only edits do not reindex text
                db.execute("DELETE FROM text_search WHERE rowid=?", (rowid,))
                if text is None:
                    db.execute("DELETE FROM text_search_key WHERE rowid=?", (rowid,))
                    continue
            elif text is None:
                continue
            else:
                rowid = db.execute("INSERT INTO text_search_key(object_id) VALUES (?)", (oid,)).lastrowid
            db.execute("INSERT INTO text_search(rowid, body) VALUES (?,?)", (rowid, text))
        db.execute("INSERT OR REPLACE INTO text_search_state VALUES (1,?)", (self.head,))

    def _rebuild_search(self):
        db = self._store.db
        db.execute("DELETE FROM text_search")
        db.execute("DELETE FROM text_search_key")
        self._update_search({oid for name in ("fragment_text", "realized_text")
                             for oid, _ in self.facts(name)})

    def rebuild_search(self):
        """Discard and reconstruct the derived index, atomically."""
        db = self._store.db
        db.execute("BEGIN IMMEDIATE")
        try:
            self._rebuild_search()
            db.commit()
        except BaseException:
            db.rollback()
            raise

    def search(self, query: str, *, kind=None, limit=50):
        """FTS5 query syntax, BM25 order, current live text only.

        Highlight markers are decoded to code-point ranges and checked
        against the original text. The returned selection covers the
        matched highlight spans, not the full linguistic parse.
        """
        if kind not in (None, "fragment", "composition") or type(limit) is not int or limit < 1:
            raise InvalidMutation("invalid search kind or limit")
        nonce = str(uuid4())
        left, right = f"\ue000{nonce}\ue001", f"\ue002{nonce}\ue003"
        with self.snapshot():
            rows = self._store.db.execute(
                "SELECT k.object_id, s.body, highlight(text_search,0,?,?), bm25(text_search) "
                "FROM text_search s JOIN text_search_key k ON s.rowid=k.rowid "
                "WHERE text_search MATCH ? ORDER BY bm25(text_search), k.object_id",
                (left, right, query))
            hits = []
            for oid, body, highlighted, score in rows:
                rev = self.revision(oid)
                if kind is not None and rev.kind != kind:
                    continue
                spans = _highlight_spans(body, highlighted, left, right)
                hits.append(SearchHit(oid, rev.number, rev.kind, body, spans, score))
                if len(hits) == limit:
                    break
            return tuple(hits)

    def find_literal(self, query: str, *, kind=None, limit=50):
        """Exact case-sensitive substring search, including punctuation.

        Scans current realized text rather than relying on tokenizer
        semantics. Overlapping occurrences are returned as separate hits.
        """
        _text(query)
        if not query or kind not in (None, "fragment", "composition") or type(limit) is not int or limit < 1:
            raise InvalidMutation("invalid literal query, kind or limit")
        with self.snapshot():
            hits = []
            for k, name in (("fragment", "fragment_text"), ("composition", "realized_text")):
                if kind is not None and kind != k:
                    continue
                for oid, body in sorted(self.facts(name)):
                    at = body.find(query)
                    while at != -1:
                        rev = self.revision(oid)
                        hits.append(SearchHit(oid, rev.number, k, body, ((at, at+len(query)),), None))
                        if len(hits) == limit:
                            return tuple(hits)
                        at = body.find(query, at+1)
            return tuple(hits)


def _highlight_spans(body, highlighted, left, right):
    if left in body or right in body:
        raise RuntimeError("search highlight marker collision; retry query")
    plain = []
    spans = []
    offset = 0
    chunks = highlighted.split(left)
    plain.append(chunks[0])
    offset = len(chunks[0])
    for chunk in chunks[1:]:
        matched, sep, tail = chunk.partition(right)
        if not sep or not matched:
            raise RuntimeError("invalid FTS highlight")
        spans.append((offset, offset+len(matched)))
        plain.extend((matched, tail))
        offset += len(matched) + len(tail)
    if "".join(plain) != body:
        raise RuntimeError("FTS highlight does not reconstruct original text")
    return tuple(spans)


class TextTransaction(Transaction):
    def _create_text(self, kind, text, *, object_id=None, code=None, type_id=None,
                     standing=None, properties=None):
        return self._stage(str(uuid4()) if object_id is None else object_id, "create", kind, {
            "code": code, "type_id": type_id, "standing": standing,
            "properties": {} if properties is None else properties,
            "relation": None, "withdrawn": False, "successors": [], "text": text,
        })

    def fragment(self, content, *, authors=None, source=None, **kwargs):
        authors = [self.actor] if authors is None else list(authors) if not isinstance(authors, str) else [authors]
        return self._create_text("fragment", {"content": _text(content),
                                             "authors": authors, "source": source}, **kwargs)

    def composition(self, placements=(), **kwargs):
        return self._create_text("composition", {"pieces": [p.row() for p in placements]}, **kwargs)

    def revise_composition(self, oid, placements, **changes):
        if not changes.keys() <= EDITABLE:
            raise InvalidMutation("unknown editable fields")
        self._stage(oid, "revise", None, {**changes, "text": {"pieces": [p.row() for p in placements]}})

    def annotate(self, selection, layer, value, **kwargs):
        return self._create_text("annotation", {"selection": selection.data(),
                                                "layer": layer, "value": value}, **kwargs)

    def revise_annotation(self, oid, selection, layer, value):
        self._stage(oid, "revise", None, {"text": {"selection": selection.data(),
                                                  "layer": layer, "value": value}})

    def review_annotation(self, assessment, *, selection=None):
        """Stage an explicitly accepted exact or manually chosen anchor.

        The assessment must describe the transaction's committed base.
        The reviewer is the transaction actor and the reason is recorded in
        the commit. Neither a candidate nor an unchanged string proves
        semantic continuity. Keep the annotation identity, layer and value.
        """
        if not isinstance(assessment, AnnotationReview):
            raise InvalidMutation("expected annotation review assessment")
        record = self.record
        with record.snapshot() as head:
            if head != self.expected_head or head != assessment.head:
                raise StaleHead("annotation assessment does not match transaction base")
            current = record.annotation_review(assessment.annotation)
            if current != assessment:
                raise InvalidMutation("annotation assessment differs from current base")
            if current.status not in ("stale-mappable", "stale-unmapped"):
                raise InvalidMutation("annotation is not reviewable: " + current.status)
            if selection is None:
                selection = current.candidate
                if selection is None:
                    raise UnmappedSelection("explicit manual selection required")
            if not isinstance(selection, Selection) or (selection.target, selection.revision) != (
                    current.anchor.target, current.target_revision):
                raise InvalidMutation("review must select the current revision of the same target")
            record.read_selection(selection)
            payload = record.revision(current.annotation).data["text"]
            self.revise_annotation(current.annotation, selection, payload["layer"], payload["value"])
            return selection

    def replace_range(self, oid, start, end, content, *, authors=None, source=None):
        """Local edit; never mutates the shared fragment or other occurrences.

        Entire untouched placements retain IDs. Partial slices get fresh IDs
        and may require explicit annotation review. One edit per composition
        per transaction; use revise_composition for more complex batches.
        """
        record = self.record
        realization = record.realize(oid)
        if realization.kind != "composition":
            raise InvalidMutation("replace_range requires composition")
        _text(content)
        if type(start) is not int or type(end) is not int or not 0 <= start <= end <= len(realization.text):
            raise InvalidMutation("invalid replacement range")
        if start == end and not content:
            raise InvalidMutation("empty edit")
        before, after = [], []
        for p in realization.sources:
            if p.output_end <= start:
                before.append(Placement(p.placement, p.fragment, p.start, p.end))
            elif p.output_start < start:
                before.append(Placement.slice(p.fragment, p.start, p.start+start-p.output_start))
            if p.output_start >= end:
                after.append(Placement(p.placement, p.fragment, p.start, p.end))
            elif end < p.output_end:
                after.append(Placement.slice(p.fragment, p.start+end-p.output_start, p.end))
        middle = []
        if content:
            fid = self.fragment(content, authors=authors, source=source)
            middle.append(Placement.slice(fid, 0, len(content)))
        self.revise_composition(oid, before + middle + after)

    def _validate_extra(self, before, after, lookup):
        record = self.record

        def pinned(oid, number):
            rev = lookup(oid)
            return rev if rev.number == number else record.revision(oid, number)

        for oid, rev in after.items():
            data = rev.data
            old = before[oid]
            if rev.kind in KINDS:
                if "text" in data:
                    raise InvalidMutation("text payload requires a text kernel kind")
                continue
            if rev.kind not in TEXT_KINDS:
                raise InvalidMutation("unknown text kind")
            payload = data.get("text")
            if type(payload) is not dict:
                raise InvalidMutation("text payload required")
            if rev.kind == "fragment":
                if old is not None:
                    raise InvalidMutation("fragments are immutable; introduce new material instead")
                if set(payload) != {"content", "authors", "source"}:
                    raise InvalidMutation("invalid fragment payload")
                _text(payload["content"])
                authors = payload["authors"]
                if type(authors) is not list or not authors or any(type(a) is not str or not a.strip() for a in authors):
                    raise InvalidMutation("fragment requires attribution")
                if payload["source"] is not None and type(payload["source"]) is not str:
                    raise InvalidMutation("source must be a string or absent")
            elif rev.kind == "composition":
                if set(payload) != {"pieces"} or type(payload["pieces"]) is not list:
                    raise InvalidMutation("invalid composition payload")
                previous = {p[0]: p for p in old.data["text"]["pieces"]} if old else {}
                seen = set()
                # Existing occurrence identity must retain its exact source.
                # A removed occurrence may reappear only with its old descriptor.
                unknown = {p[0] for p in payload["pieces"]} - previous.keys()
                if old and unknown:
                    for historical in record.history(oid):
                        for p in historical.data["text"]["pieces"]:
                            if p[0] in unknown:
                                previous[p[0]] = p
                for row in payload["pieces"]:
                    p = Placement(*row)
                    if p.id in seen or (p.id in previous and previous[p.id] != row):
                        raise InvalidMutation("duplicate or repurposed placement identity")
                    seen.add(p.id)
                    fragment = lookup(p.fragment)
                    if fragment.kind != "fragment" or p.end > len(fragment.data["text"]["content"]):
                        raise InvalidMutation("placement outside an immutable fragment")
            elif rev.kind == "annotation":
                if set(payload) != {"selection", "layer", "value"}:
                    raise InvalidMutation("invalid annotation payload")
                selection = Selection(*payload["selection"])
                target = pinned(selection.target, selection.revision)
                if target.kind == "fragment":
                    length = len(target.data["text"]["content"])
                elif target.kind == "composition":
                    length = sum(p[3]-p[2] for p in target.data["text"]["pieces"])
                else:
                    raise InvalidMutation("annotation must target fragment or composition revision")
                if selection.intervals[-1][1] > length:
                    raise InvalidMutation("annotation outside target revision")
                if lookup(payload["layer"]).kind != "term":
                    raise InvalidMutation("annotation layer must be a term identity")

    def commit(self, *, validate: Callable[[Record], None] | None = None,
               recorded_at: str | None = None):
        def maintain_and_validate(record):
            # Kernel invokes this after staging the commit row, but before
            # publishing. Search and candidate policy see the same revision.
            record._update_search(self._commands)
            if validate is not None:
                validate(record)
        return super().commit(validate=maintain_and_validate, recorded_at=recorded_at)
