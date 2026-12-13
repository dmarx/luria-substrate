"""Maintained query bindings, nested views and immutable captured realizations.

Live views are derived, never authoritative text. A capture is a native
composition with a pinned realization manifest. No recursive operator
dependencies: each view partition tracks its transitive indexed reads.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from uuid import uuid4

from .kernel import AccessPath, Collection, Domain, Operator, StaleHead
from .native import EDITABLE, InvalidMutation, canonical, _id
from .ontology import OntologyRecord, OntologyTransaction
from .text import Placement
from .query_expression import (is_expression, validate_expression, validate_binding,
                               evaluate_expression, identity_result, declared_row_columns)
from .relational_query import row_result
from .composition_query import MAX_BINDING_DEPTH, MAX_BINDINGS

KINDS = frozenset(("view", "query", "query_binding"))
MATERIAL = frozenset(("fragment", "composition"))
MAX_DEPTH = 64


class BlockedView(InvalidMutation):
    """A referenced live input or query is currently unavailable."""


def _digest(data):
    return hashlib.sha256(canonical(data).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Segment:
    """Occurrence in one view definition; IDs are scoped to the view."""
    id: str
    target: str
    mode: str
    revision: int | None = None

    def __post_init__(self):
        _id(self.id)
        _id(self.target)
        if self.mode not in ("follow", "pin", "query"):
            raise InvalidMutation("unknown segment mode")
        if self.mode == "pin":
            if type(self.revision) is not int or self.revision < 1:
                raise InvalidMutation("pin requires positive revision")
        elif self.revision is not None:
            raise InvalidMutation("only pins carry a revision")

    @classmethod
    def follow(cls, target):
        return cls(str(uuid4()), target, "follow")

    @classmethod
    def pin(cls, target, revision):
        return cls(str(uuid4()), target, "pin", revision)

    @classmethod
    def query(cls, binding):
        return cls(str(uuid4()), binding, "query")

    def data(self):
        return [self.id, self.target, self.mode, self.revision]


def _read(r, oid, revision=None):
    if revision is None:
        rows = r.lookup("current_of", (oid,))
        if not rows:
            raise BlockedView(f"missing object {oid}")
        _, kind, revision, _, payload = next(iter(rows))
    else:
        rows = r.lookup("revision_of", (oid, revision))
        if not rows:
            raise BlockedView(f"missing revision {oid}@{revision}")
        (_, kind), = r.lookup("identity_of", (oid,))
        _, _, _, payload = next(iter(rows))
    data = json.loads(payload)
    if data["withdrawn"]:
        raise BlockedView(f"withdrawn object {oid}@{revision}")
    return kind, revision, data


def _parameters(spec):
    return {"type"} | ({"standing"} if spec["standing"] else set()) | (
        {"value"} if spec["field"] is not None else set())


def _query(key, r):
    # Evaluation-local memoization only: each root partition independently
    # records every transitive input read, including blocked/empty inputs.
    # Never read query_result_of here (the operator's own output).
    active = [key[0]]
    results = {}

    def load(oid):
        if oid in active:
            raise BlockedView("cyclic composition binding dependency: " + " -> ".join(active + [oid]))
        if oid not in results:
            if len(active) >= MAX_BINDING_DEPTH or len(active) + len(results) >= MAX_BINDINGS:
                raise BlockedView("composition binding dependency limit exceeded")
            active.append(oid)
            try:
                (_,status,raw), = _query_once((oid,),r,load)
                payload = json.loads(raw)
                if status != "ok":
                    raise BlockedView(payload["error"])
                results[oid] = payload
            finally:
                active.pop()
        return results[oid]

    return _query_once(key,r,load)


def _query_once(key, r, load):
    oid, = key
    try:
        _, number, data = _read(r, oid)
        binding = data["realization"]
        query = binding["query"]
        _, qrev, definition = _read(r, query)
        spec = definition["realization"]
        params = binding["params"]
        if is_expression(spec):
            try:
                members = evaluate_expression(spec, params, r, MATERIAL, BlockedView,
                                              load_binding=load)
            except BlockedView:
                raise
            except InvalidMutation as exc:
                raise BlockedView(f"binding {oid} incompatible with query {query}@{qrev}: {exc}") from exc
            result = {"query": query, "query_revision": qrev, "binding_revision": number,
                      **(members if identity_result(spec) or row_result(spec) or spec["version"] == 5 else {"members": members})}
            return {(oid, "ok", canonical(result))}
        if set(params) != _parameters(spec):
            raise BlockedView(f"binding {oid} incompatible with query {query}@{qrev}")
        typ = params["type"]
        if type(typ) is not str or (spec["standing"] and type(params["standing"]) is not str):
            raise BlockedView(f"binding {oid} incompatible with query {query}@{qrev}")
        if (typ, "type") not in r.lookup("ontology_live_of", (typ,)):
            raise BlockedView(f"unavailable type parameter {typ}")
        if spec["standing"] and (params["standing"], "term") not in r.lookup(
                "ontology_live_of", (params["standing"],)):
            raise BlockedView("unavailable standing parameter")
        if spec["field"] is not None and (spec["field"], "field") not in r.lookup(
                "ontology_live_of", (spec["field"],)):
            raise BlockedView("unavailable filter field")
        members = []
        for _, member in r.lookup("type_members", (typ,)):
            (_, kind), = r.lookup("identity_of", (member,))
            if kind not in MATERIAL or (spec["kind"] is not None and kind != spec["kind"]):
                continue
            if spec["standing"] and not r.lookup("standing_of", (member,)).intersection(
                    {(params["standing"], member)}):
                continue
            if spec["field"] is not None and (
                    member, spec["field"], canonical(params["value"])) not in r.lookup(
                        "property_of", (member, spec["field"])):
                continue
            if spec["order"] == "code":
                codes = r.lookup("realization_code_of", (member,))
                code = next(iter(codes))[0] if codes else ""
            else:
                code = ""
            members.append((code, member))
        result = {"query": query, "query_revision": qrev, "binding_revision": number,
                  "members": [m for _, m in sorted(members)]}
        return {(oid, "ok", canonical(result))}
    except BlockedView as exc:
        return {(oid, "blocked", canonical({"error": str(exc)}))}


def _view(key, r):
    root, = key
    chunks, sources, revisions, queries, errors = [], [], set(), {}, set()
    offset = 0

    def append(fragment, a, b, path, material, number, placement=None):
        nonlocal offset
        kind, _, data = _read(r, fragment, 1)
        if kind != "fragment":
            raise InvalidMutation("realization origin must be fragment")
        content = data["text"]["content"][a:b]
        revisions.add((fragment, 1))
        if content:
            sources.append({"path": list(path), "fragment": fragment, "start": a, "end": b,
                            "output_start": offset, "output_end": offset + len(content),
                            "material": material, "revision": number, "placement": placement})
            chunks.append(content)
            offset += len(content)

    def visit(oid, pin, path, active):
        # Detect recursive live transclusion even if an unrelated sibling is
        # blocked. Pinned compositions are leaves; a view revision is NOT a
        # frozen realization.
        if oid in active:
            raise InvalidMutation("cyclic view transclusion: " + " -> ".join((*active, oid)))
        if len(active) >= MAX_DEPTH:
            raise InvalidMutation("view nesting limit exceeded")
        try:
            kind, number, data = _read(r, oid, pin)
        except BlockedView as exc:
            errors.add(str(exc))
            return
        revisions.add((oid, number))
        if kind == "fragment":
            append(oid, 0, len(data["text"]["content"]), path, oid, number)
        elif kind == "composition":
            for pid, fragment, start, end in data["text"]["pieces"]:
                append(fragment, start, end, (*path, pid), oid, number, pid)
        elif kind == "view" and pin is None:
            for row in data["realization"]["segments"]:
                segment = Segment(*row)
                child = (*path, segment.id)
                if segment.mode == "query":
                    rows = r.lookup("query_result_of", (segment.target,))
                    if not rows:
                        errors.add(f"missing query binding {segment.target}")
                        continue
                    _, status, raw = next(iter(rows))
                    result = json.loads(raw)
                    if status != "ok":
                        errors.add(result["error"])
                        continue
                    if result.get("result_kind") in ("identities", "rows"):
                        label = "identity" if result["result_kind"] == "identities" else "row"
                        errors.add(f"{label} query cannot supply text material: {segment.target}")
                        continue
                    revisions.add((segment.target, result["binding_revision"]))
                    revisions.add((result["query"], result["query_revision"]))
                    queries[segment.target] = result
                    for member in result["members"]:
                        visit(member, None, (*child, member), (*active, oid))
                else:
                    visit(segment.target, segment.revision, child, (*active, oid))
        else:
            raise InvalidMutation("unsupported transclusion target")

    visit(root, None, (), ())
    if errors:
        return {(root, "blocked", canonical({"errors": sorted(errors)}))}
    manifest = {"view": root, "revisions": [list(x) for x in sorted(revisions)],
                "queries": queries, "sources": sources}
    return {(root, "ok", canonical({"text": "".join(chunks), "manifest": manifest}))}


def _view_text(key, r):
    rows = r.lookup("view_result_of", key)
    return {(key[0], json.loads(raw)["text"]) for _, status, raw in rows if status == "ok"}


def _freshness(key, r):
    oid, = key
    _, _, _, _, payload = next(iter(r.lookup("current_of", key)))
    capture = json.loads(payload).get("realization")
    if capture is None:
        return set()
    rows = r.lookup("view_result_of", (capture["view"],))
    if not rows or next(iter(rows))[1] != "ok":
        return {(oid, "blocked")}
    _, _, raw = next(iter(rows))
    return {(oid, "fresh" if _digest(json.loads(raw)) == capture["digest"] else "stale")}


COLLECTIONS = tuple(Collection(n, a) for n, a in (
    ("query_result", 3), ("view_result", 3), ("view_text", 2), ("capture_freshness", 2),
))
PATHS = tuple(AccessPath(n, c, cols) for n, c, cols in (
    ("realization_kind", "identity", (1,)),
    ("realization_code_of", "public_code", (1,)),
    ("query_result_of", "query_result", (0,)),
    ("view_result_of", "view_result", (0,)),
    ("view_text_of", "view_text", (0,)),
    ("capture_freshness_of", "capture_freshness", (0,)),
))
def _domain(kind):
    return Domain("realization_kind", (kind,), (0,))


OPERATORS = (
    Operator("query_result", "query_result", ("current_of", "ontology_live_of", "type_members",
             "identity_of", "standing_of", "property_of", "realization_code_of", "outgoing", "incoming", "revision_of"),
             _query, _domain("query_binding"), version="11"),
    Operator("view_result", "view_result", ("current_of", "revision_of", "identity_of",
             "query_result_of"), _view, _domain("view")),
    Operator("view_text", "view_text", ("view_result_of",), _view_text, _domain("view")),
    Operator("capture_freshness", "capture_freshness", ("current_of", "view_result_of"),
             _freshness, _domain("composition")),
)


@dataclass(frozen=True)
class Preview:
    view: str
    status: str
    payload: str

    @property
    def data(self):
        return json.loads(self.payload)

    @property
    def text(self):
        if self.status != "ok":
            raise BlockedView("; ".join(self.data["errors"]))
        return self.data["text"]

    @property
    def digest(self):
        return _digest(self.data)

    @property
    def manifest(self):
        if self.status != "ok":
            raise BlockedView("; ".join(self.data["errors"]))
        return self.data["manifest"]


class RealizationRecord(OntologyRecord):
    """Opt-in native plan for maintained view definitions and frozen captures."""
    def __init__(self, filename=":memory:", *, collections=(), paths=(), operators=(), storage="json"):
        super().__init__(filename, collections=COLLECTIONS + tuple(collections),
                         paths=PATHS + tuple(paths), operators=OPERATORS + tuple(operators), storage=storage)

    def transaction(self, *, actor, reason, expected_head=None):
        return RealizationTransaction(self, actor, reason,
                                      self.head if expected_head is None else expected_head)

    def declared_query_schema(self, binding):
        """Current authored row contract, independent of live evaluation.

        A withdrawn binding, retired schema input or incompatible upstream
        interface does not erase the declared output. Malformed or
        incompatible local parameter bindings are not a resolved contract.
        No scope guarantee or assertion of successful evaluation is implied.
        """
        with self.snapshot() as head:
            b = self.get(_id(binding))
            if b is None or b.kind != "query_binding":
                raise InvalidMutation("expected query binding")
            bound = b.data["realization"]
            q = self.get(bound["query"])
            if q is None or q.kind != "query":
                raise InvalidMutation("expected query definition")
            spec = q.data["realization"]

            def expect(oid, kind):
                rows = self.lookup("identity_of", (oid,))
                if not rows or (kind != "identity" and (oid,kind) not in rows):
                    raise InvalidMutation("query parameter has wrong identity kind")

            columns = declared_row_columns(spec, bound["params"], expect, material=MATERIAL)
            return {"head":head,"binding":b.id,"binding_revision":b.number,
                    "query":q.id,"query_revision":q.number,
                    "version":spec["version"],"columns":columns}

    def conceptual_membership(self, root, predicate):
        """Inspect effective conceptual membership at one native snapshot."""
        from .conceptual_membership import conceptual_membership
        with self.snapshot() as head:
            return {"head": head, **conceptual_membership(self, root, predicate)}

    def query_result(self, binding):
        rows = self.lookup("query_result_of", (_id(binding),))
        if not rows:
            raise InvalidMutation("unknown query binding")
        _, status, payload = next(iter(rows))
        if status != "ok":
            raise BlockedView(json.loads(payload)["error"])
        return json.loads(payload)

    def identity_results(self, binding):
        """Ordered revision-specific identity rows; never text transclusion."""
        result = self.query_result(binding)
        if result.get("result_kind") != "identities":
            raise InvalidMutation("expected identity-result query")
        return tuple(result["rows"])

    def preview(self, view):
        rows = self.lookup("view_result_of", (_id(view),))
        if not rows:
            raise InvalidMutation("unknown view")
        return Preview(*next(iter(rows)))

    def freshness(self, capture):
        rows = self.lookup("capture_freshness_of", (_id(capture),))
        if not rows:
            raise InvalidMutation("unknown captured realization")
        return next(iter(rows))[1]

    def capture_manifest(self, capture):
        rev = self.revision(capture)
        if rev.kind != "composition" or "realization" not in rev.data:
            raise InvalidMutation("expected captured composition")
        return rev.data["realization"]


class RealizationTransaction(OntologyTransaction):
    def _create_definition(self, kind, definition, *, object_id=None, code=None, properties=None):
        return self._stage(str(uuid4()) if object_id is None else object_id, "create", kind, {
            "code": code, "type_id": None, "standing": None,
            "properties": {} if properties is None else properties,
            "relation": None, "withdrawn": False, "successors": [], "realization": definition,
        })

    def define_query(self, *, kind=None, standing=False, field=None, order="id", **kwargs):
        """Reusable text selection: type parameter, optional standing/value."""
        return self._create_definition("query", dict(kind=kind, standing=standing,
                                       field=field, order=order), **kwargs)

    def define_expression_query(self, *, types, parameters, where, kind=None, order="id", version=2, **kwargs):
        """Declare a finite type-bounded, versioned Boolean query."""
        return self._create_definition("query", dict(version=version, kind=kind, types=types,
                                       parameters=parameters, where=where, order=order), **kwargs)

    def revise_expression_query(self, oid, *, types, parameters, where, kind=None, order="id", version=2):
        self._stage(oid, "revise", None, {"realization": dict(version=version, kind=kind, types=types,
                    parameters=parameters, where=where, order=order)})

    def define_relational_query(self, *, variables, parameters, edges, filters, project,
                                absent=None, version=None, **kwargs):
        """Declare a connected typed match; v7 uses compositional predicates.

        Omitted version preserves the v6 API unless absent is supplied.
        Explicit version=7 supports Boolean predicates without an anti-join.
        Version=8 adds authored value expressions and vocabulary membership.
        """
        definition = self._relational_definition(variables, parameters, edges,
                                                 filters, project, absent, version)
        return self._create_definition("query", definition, **kwargs)

    def revise_relational_query(self, oid, *, variables, parameters, edges, filters,
                                project, absent=None, version=None):
        definition = self._relational_definition(variables, parameters, edges,
                                                 filters, project, absent, version)
        self._stage(oid, "revise", None, {"realization": definition})

    @staticmethod
    def _relational_definition(variables, parameters, edges, filters, project, absent, version):
        if version is None:
            version = 6 if absent is None else 7
        if type(version) is not int or version not in (6, 7, 8) or (version == 6 and absent is not None):
            raise InvalidMutation("invalid relational query version")
        definition = dict(version=version, variables=variables, parameters=parameters,
                          edges=edges, filters=filters, project=project)
        if version >= 7:
            definition["absent"] = [] if absent is None else absent
        return definition

    def define_composition_query(self, *, parameters, expression, version=9, **kwargs):
        """Author a finite typed composition over live native row bindings."""
        if type(version) is not int or version not in (9,10,11):
            raise InvalidMutation("invalid composition query version")
        return self._create_definition("query", dict(version=version, parameters=parameters,
                                       expression=expression), **kwargs)

    def revise_composition_query(self, oid, *, parameters, expression, version=9):
        if type(version) is not int or version not in (9,10,11):
            raise InvalidMutation("invalid composition query version")
        self._stage(oid, "revise", None, {"realization": dict(version=version,
                    parameters=parameters, expression=expression)})

    def bind(self, query, params, **kwargs):
        return self._create_definition("query_binding", dict(query=query, params=params), **kwargs)

    def view(self, segments=(), **kwargs):
        return self._create_definition("view", {"segments": [s.data() for s in segments]}, **kwargs)

    def revise_view(self, oid, segments):
        self._stage(oid, "revise", None, {"realization": {"segments": [s.data() for s in segments]}})

    def revise_query(self, oid, *, kind=None, standing=False, field=None, order="id"):
        self._stage(oid, "revise", None, {"realization": dict(kind=kind, standing=standing,
                                                            field=field, order=order)})

    def revise_binding(self, oid, query, params):
        self._stage(oid, "revise", None, {"realization": dict(query=query, params=params)})

    def capture(self, view, *, code=None, object_id=None):
        """Freeze the view at the transaction's committed BASE, not candidate.

        Can be batched with other edits; the manifest explicitly records
        which base state was captured. No implicit capture of staged changes.
        """
        with self.record.snapshot() as head:
            if head != self.expected_head:
                raise StaleHead(f"expected {self.expected_head}, found {head}")
            preview = self.record.preview(view)
            manifest = preview.manifest
            pieces = [Placement.slice(s["fragment"], s["start"], s["end"]).row()
                      for s in manifest["sources"]]
            return self._stage(str(uuid4()) if object_id is None else object_id, "create",
                               "composition", {
                "code": code, "type_id": None, "standing": None, "properties": {},
                "relation": None, "withdrawn": False, "successors": [],
                "text": {"pieces": pieces},
                "realization": {"view": view, "base_commit": head,
                                "digest": preview.digest, "manifest": manifest},
            })

    def _validate_extra(self, before, after, lookup):
        normal = {oid: rev for oid, rev in after.items() if rev.kind not in KINDS}
        super()._validate_extra(before, normal, lookup)

        def expect(oid, kind):
            rev = lookup(oid)
            if kind != "identity" and rev.kind != kind:
                raise InvalidMutation(f"expected {kind}: {oid}")
            return rev

        def shape(d, keys):
            if type(d) is not dict or set(d) != set(keys.split()):
                raise InvalidMutation("invalid realization definition shape")

        for oid, rev in after.items():
            data = rev.data
            old = before[oid]
            d = data.get("realization")
            if rev.kind == "composition" and d is not None:
                if old is not None:
                    raise InvalidMutation("captured compositions are immutable")
                shape(d, "view base_commit digest manifest")
                if d["base_commit"] != self.expected_head:
                    raise InvalidMutation("capture must pin transaction base")
                preview = self.record.preview(d["view"])
                if d["digest"] != preview.digest or d["manifest"] != preview.manifest:
                    raise InvalidMutation("capture manifest mismatch")
                expected = [(s["fragment"], s["start"], s["end"]) for s in preview.manifest["sources"]]
                if [tuple(p[1:]) for p in data["text"]["pieces"]] != expected:
                    raise InvalidMutation("capture pieces do not match manifest")
                continue
            if rev.kind not in KINDS:
                if d is not None:
                    raise InvalidMutation("realization payload on wrong kind")
                continue
            if (d is None or "text" in data or "ontology" in data or
                data["type_id"] is not None or data["standing"] is not None):
                raise InvalidMutation("invalid realization object envelope")
            if rev.kind == "query":
                if is_expression(d):
                    validate_expression(d, expect, material=MATERIAL)
                    continue
                shape(d, "kind standing field order")
                if (d["kind"] is not None and d["kind"] not in MATERIAL or
                    type(d["standing"]) is not bool or d["order"] not in ("id", "code")):
                    raise InvalidMutation("invalid query definition")
                if d["field"] is not None:
                    expect(d["field"], "field")
            elif rev.kind == "query_binding":
                shape(d, "query params")
                query = expect(d["query"], "query")
                params = d["params"]
                try:
                    validate_binding(query.data["realization"], params, expect)
                except InvalidMutation:
                    # Unchanged existing bindings can become incompatible
                    # when their definition changes. New edits must be valid.
                    if old is None or old.data["realization"] != d:
                        raise
            else:
                shape(d, "segments")
                if type(d["segments"]) is not list:
                    raise InvalidMutation("segments must be ordered list")
                seen = set()
                for row in d["segments"]:
                    s = Segment(*row)
                    if s.id in seen:
                        raise InvalidMutation("duplicate segment occurrence")
                    seen.add(s.id)
                    target = lookup(s.target)
                    if s.mode == "query":
                        if target.kind != "query_binding":
                            raise InvalidMutation("query segment requires binding")
                        binding = target.data["realization"]
                        definition = lookup(binding["query"]).data["realization"]
                        if identity_result(definition):
                            raise InvalidMutation("identity query cannot supply text material")
                        if row_result(definition):
                            raise InvalidMutation("row query cannot supply text material")
                    elif s.mode == "pin":
                        if target.kind not in MATERIAL:
                            raise InvalidMutation("pin material or a captured composition, not a live view")
                        if s.revision != target.number:
                            self.record.revision(s.target, s.revision)
                    elif target.kind not in MATERIAL | {"view"}:
                        raise InvalidMutation("follow requires material or view")
