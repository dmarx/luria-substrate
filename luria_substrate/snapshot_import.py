"""Explicit lineage between bounded observations in an importer-owned record."""
import json

from .kernel import StaleHead
from .native import canonical
from .native_import import (
    ImportError, _fields, _hash, _id, _reference_states, import_sample,
    native_held, native_references, recover_source,
)
from .import_projection import ImportRecord
from .source_cache import pack
from .text import Placement

HEAD_CODE = "@legacy/snapshot-head"


def _digest(sample):
    return _hash(canonical(pack([
        _hash(sample.config.encode("utf-8")),
        [[code, doc.scheme, doc.path, _hash(doc.raw), pack(doc.authored),
          pack(doc.interpreted), doc.standing] for code, doc in sorted(sample.docs.items())],
        sorted(sample.schema), sorted((*row, state) for row, state in _reference_states(sample).items()),
        sample.contracts, sorted(sample.conditions), sorted(sample.values),
    ])).encode())


def _snapshot_id(sample):
    return _id(sample.namespace, "snapshot", sample.source_ref)


def _manifest(record, oid):
    return json.loads(record.get(oid).data["text"]["content"])


def snapshot_manifest(record, namespace, source_ref):
    """Read the immutable manifest for a previously imported source ref."""
    oid = _id(namespace, "snapshot", source_ref)
    if record.get(oid) is None:
        raise ImportError(f"unknown snapshot: {namespace}@{source_ref}")
    return _manifest(record, oid)


def stage_snapshot(tx, sample, ids, config, fragment_field, *, parent=None, lineage=()):
    oid = _snapshot_id(sample)
    revisions = {}
    for code, document in ids.items():
        old = tx.record.get(document)
        revisions[code] = old.number + 1 if old else 1
    tx.fragment(canonical({
        "namespace": sample.namespace, "source_ref": sample.source_ref,
        "digest": _digest(sample), "documents": ids, "document_revisions": revisions,
        "config": config,
        "parent": parent, "lineage": list(lineage),
    }), object_id=oid)
    pointer = {fragment_field: oid}
    if parent is None:
        tx.create(object_id=_id(sample.namespace, "snapshot-head"), code=HEAD_CODE,
                  properties=pointer)
    else:
        tx.revise(_id(sample.namespace, "snapshot-head"), properties=pointer)


def _review(lineage, previous, selected):
    """Validate an explicit partition of old and new observations."""
    bounds = {
        "continue": (1, 1), "rename": (1, 1), "reuse": (1, 1),
        "supersession": (1, 1), "remove": (1, 0), "add": (0, 1),
        "split": (1, None), "merge": (None, 1),
    }
    before, after = set(), set()
    matches = {}
    normalized = []
    if not isinstance(lineage, list):
        raise ImportError("lineage must be a list of reviewed groups")
    for entry in lineage:
        if not isinstance(entry, dict) or set(entry) != {"kind", "before", "after"}:
            raise ImportError("each lineage group requires kind, before and after")
        kind, old, new = entry["kind"], entry["before"], entry["after"]
        if kind == "ambiguous":
            raise ImportError(f"unresolved identity mapping: {old!r} -> {new!r}")
        if not isinstance(kind, str) or kind not in bounds or not all(
            isinstance(codes, list) and all(isinstance(code, str) for code in codes)
            for codes in (old, new)
        ):
            raise ImportError("invalid lineage group")
        for codes, limit in zip((old, new), bounds[kind]):
            if len(codes) != len(set(codes)) or (len(codes) < 2 if limit is None else len(codes) != limit):
                raise ImportError(f"invalid cardinality for {kind}")
        if before.intersection(old) or after.intersection(new):
            raise ImportError("each source occurrence must appear in exactly one lineage group")
        if ((kind in {"continue", "reuse"} and old != new)
                or (kind == "rename" and old == new)):
            raise ImportError(f"code change does not match {kind}")
        if kind in {"continue", "rename"} and old[0] in previous:
            matches[new[0]] = previous[old[0]]
        before.update(old)
        after.update(new)
        normalized.append({"kind": kind, "before": sorted(old), "after": sorted(new)})
    if before != set(previous) or after != set(selected):
        raise ImportError("lineage must cover every old and new sample code")
    return matches, sorted(normalized, key=canonical)


def _copy_definition(tx, old, rev, data):
    """Refresh translated definitions using the normal ontology authoring API."""
    changes = {key: data[key] for key in ("code", "type_id", "standing", "properties")}
    if old is None:
        if "ontology" in data:
            tx._define(rev.kind, data["ontology"], object_id=rev.id, **changes)
        else:
            tx.create(rev.kind, object_id=rev.id, **changes)
    elif old.kind != rev.kind or old.data["withdrawn"]:
        raise ImportError(f"cannot refresh definition {rev.id}")
    elif canonical(data) != old.payload:
        if "ontology" in data:
            tx.revise_definition(rev.id, data["ontology"], **changes)
        else:
            tx.revise(rev.id, **changes)


def reconcile_sample(record, sample, lineage, *, expected_head, actor="native-import-pilot",
                     validate=None):
    """Atomically apply an explicitly reviewed snapshot to an importer-owned record."""
    if not isinstance(record, ImportRecord):
        raise ImportError("reconciliation requires the maintained ImportRecord plan")
    head = record.head
    if type(expected_head) is not int or expected_head != head:
        raise StaleHead(f"expected {expected_head}, found {head}")
    pointer_id = record.resolve(HEAD_CODE)
    pointer = record.get(pointer_id) if pointer_id else None
    if pointer is None or pointer.id != _id(sample.namespace, "snapshot-head"):
        raise ImportError("record lacks a snapshot ledger for this source namespace")
    if pointer.commit != head:
        raise ImportError("record has later native edits; reconcile on an importer-owned record")
    fields = _fields(record)
    parent = pointer.data["properties"][fields["source-fragment"]]
    snapshot_id = _snapshot_id(sample)
    if record.get(snapshot_id) is not None:
        stored = _manifest(record, snapshot_id)
        normalized = []
        if stored["parent"]:
            previous = _manifest(record, stored["parent"])["documents"]
            _, normalized = _review(lineage, previous, sample.docs)
        if (_digest(sample) != stored["digest"] or normalized != stored["lineage"]
                or (stored["parent"] is None and lineage != [])):
            raise ImportError("source ref already recorded with different content or lineage")
        return {"head": head, "source_ref": sample.source_ref, "idempotent": True}

    previous = _manifest(record, parent)["documents"]
    matches, normalized = _review(lineage, previous, sample.docs)
    ids = {code: matches.get(code, _id(sample.namespace, "document", sample.source_ref, code))
           for code in sorted(sample.docs)}
    tx = record.transaction(actor=actor, reason=f"Observe {sample.namespace}@{sample.source_ref}",
                            expected_head=expected_head)

    # A disposable first import runs the independent upstream checks and
    # supplies the complete desired native definitions for this observation.
    with ImportRecord() as desired:
        report = import_sample(desired, sample)
        _stage_reconciliation(tx, desired, sample, previous, ids, fields, parent, normalized)
        remap = {desired.resolve(code): oid for code, oid in ids.items()}
        direct = {(remap[source], predicate, remap[target])
                  for source, predicate, target in desired.facts("asserted_edge")}

        def verify(candidate):
            if native_held(candidate) != native_held(desired):
                raise ImportError("held rows differ from the independently checked snapshot")
            if candidate.facts("asserted_edge") != direct:
                raise ImportError("direct assertions differ from the checked snapshot")
            snapshot = _manifest(candidate, snapshot_id)
            if candidate.get(snapshot["config"]).data["text"]["content"] != sample.config:
                raise ImportError("configuration bytes differ from the checked snapshot")
            if native_references(candidate) != native_references(desired):
                raise ImportError("normalized references differ from the checked snapshot")
            for code, oid in ids.items():
                actual = candidate.get(oid)
                expected = desired.get(desired.resolve(code))
                props = actual.data["properties"].copy()
                props[fields["source-fragment"]] = expected.data["properties"][fields["source-fragment"]]
                if (candidate.resolve(code) != oid or props != expected.data["properties"]
                        or actual.data["type_id"] != expected.data["type_id"]
                        or actual.data["standing"] != expected.data["standing"]
                        or recover_source(candidate, code) != recover_source(desired, code)
                        or candidate.realize(oid).text != desired.realize(expected.id).text):
                    raise ImportError(f"document projection differs: {code}")
            if validate:
                validate(candidate)

        tx.commit(validate=verify)
    return {**report, "head": record.head, "idempotent": False, "lineage": normalized}


def _stage_reconciliation(tx, desired, sample, previous, ids, fields, parent, lineage):
    record = tx.record
    for oid in previous.values():
        if oid not in ids.values():
            tx.withdraw(oid, release_code=True)
    reference_type = record.resolve("@legacy/reference")
    for _, oid in record.lookup("type_members", (reference_type,)):
        tx.withdraw(oid)

    # Old receiver definitions outside the current sample must stop
    # contributing converses. Their identities and revisions remain.
    for oid, kind in record.facts("identity"):
        if kind == "predicate" and desired.get(oid) is None:
            old = record.get(oid).data["properties"]
            if fields["legacy-predicate"] in old:
                tx.revise(oid, properties={key: value for key, value in old.items()
                                          if key != fields["legacy-predicate"]})

    for oid, kind in sorted(desired.facts("identity")):
        rev = desired.get(oid)
        if kind in {"field", "type", "term", "predicate", "vocabulary"}:
            _copy_definition(tx, record.get(oid), rev, rev.data)

    remap = {desired.resolve(code): oid for code, oid in ids.items()}
    for code, oid in ids.items():
        rev = desired.get(desired.resolve(code))
        data = rev.data
        existing = record.get(oid)
        if existing and existing.data["type_id"] != data["type_id"]:
            raise ImportError(f"continuity across schemes requires separate review: {code}")
        props = data["properties"]
        source = desired.get(props[fields["source-fragment"]]).data["text"]
        fragment = tx.fragment(**source,
            object_id=_id(sample.namespace, "material", sample.source_ref, code))
        props[fields["source-fragment"]] = fragment
        placements = [Placement(_id(sample.namespace, "piece", sample.source_ref, code), fragment,
                                piece[2], piece[3]) for piece in data["text"]["pieces"]]
        changes = dict(code=code, type_id=data["type_id"], standing=data["standing"], properties=props)
        if existing:
            tx.revise_composition(oid, placements, **changes)
        else:
            tx.composition(placements, object_id=oid, **changes)

    for _, oid in sorted(desired.lookup("type_members", (reference_type,))):
        data = desired.get(oid).data
        props = data["properties"]
        props[fields["reference-source"]] = remap[props[fields["reference-source"]]]
        kwargs = dict(object_id=_id(sample.namespace, "observation-reference", sample.source_ref, oid),
                      type_id=reference_type, properties=props)
        if data["relation"] is None:
            tx.create(**kwargs)
        else:
            source, predicate, target = data["relation"]
            tx.relate(remap[source], predicate, remap[target], **kwargs)
    config = tx.fragment(sample.config, authors=["Unattributed upstream source"],
                         source=f"{sample.namespace}@{sample.source_ref}:luria.yaml",
                         object_id=_id(sample.namespace, "observed-config", sample.source_ref))
    stage_snapshot(tx, sample, ids, config, fields["source-fragment"], parent=parent, lineage=lineage)
