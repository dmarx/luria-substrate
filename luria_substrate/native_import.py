"""Bounded native import pilot for the pinned upstream Luria reader.

One source snapshot, one native transaction. Never interpret a partial sample
as the whole record, or a source version number as native revision history.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from .native import canonical
from .import_contracts import conditional_readings, describe, native_normalized_rows, stage_contract
from .import_projection import ImportRecord
from .source_cache import pack, unpack, reset_upstream
from .text import Placement


class ImportError(RuntimeError):
    pass


def _id(namespace, *parts):
    # Source codes are snapshot-local identity keys, not evidence of identity
    # across renumbering. Do not include source_ref in this UUID namespace.
    return str(uuid5(NAMESPACE_URL, canonical([namespace, *parts])))


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _split(raw):
    """Lossless UTF-8 bytes plus body boundary in original code points."""
    text = raw.decode("utf-8")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    from luria.adr_index import parse_frontmatter
    meta, body = parse_frontmatter(normalized)
    if not isinstance(meta, dict):
        raise ImportError("frontmatter is not a mapping")
    start = len(normalized) - len(body)
    if start:
        # Convert the normalized parser's boundary back to the raw coordinate
        # space. Only line endings differ; no string search for repeated body.
        extra = 0
        for match in re.finditer(r"\r\n", text):
            if match.start() - extra >= start:
                break
            extra += 1
        offset = start + extra
        if text[offset:].replace("\r\n", "\n").replace("\r", "\n") != body:
            raise ImportError("raw body and upstream parser disagree")
    else:
        offset = 0
    return text, offset, meta


@dataclass
class SourceDocument:
    code: str
    scheme: str
    path: str
    raw: bytes
    text: str
    body_start: int
    authored: dict
    interpreted: dict
    standing: str


@dataclass
class Sample:
    namespace: str
    source_ref: str
    config: str
    config_hash: str
    docs: dict
    universe: dict
    schema: set
    references: set
    scope: dict
    top_level: tuple
    contracts: dict
    values: set
    conditions: list


def read_sample(root, *, namespace, source_ref, codes):
    """Use upstream readers, aliases and contracts; sample by explicit code.

    The pinned Luria APIs are optional, and process-global. Use an isolated
    unchanged checkout. Full upstream document facts are read to distinguish
    an omitted target from a missing one; this is not an incremental importer.
    """
    if not namespace.strip() or not source_ref.strip() or not codes or len(set(codes)) != len(codes):
        raise ImportError("namespace, source_ref and distinct explicit codes required")
    from luria.config import rooted, current
    from luria.adr_index import load_scheme
    from luria.facts import schema_facts, document_facts, field_rows
    from luria.contract import for_scheme
    import yaml

    root = Path(root).resolve()
    cfg_path = root / "luria.yaml"
    config_raw = cfg_path.read_bytes()
    config_text = config_raw.decode("utf-8")
    config_mapping = yaml.safe_load(config_text)
    if not isinstance(config_mapping, dict):
        raise ImportError("configuration must be a mapping")
    selected = set(codes)
    docs = {}
    reset_upstream()
    try:
        with rooted(root):
            cfg = current()
            schema = {(f.predicate, f.args) for f in schema_facts(cfg)}
            facts = list(document_facts(cfg, families={"documents"}))
            universe = {}
            for fact in facts:
                if fact.predicate == "doc":
                    code, scheme = fact.args
                    if code in universe and universe[code] != scheme:
                        raise ImportError(f"ambiguous upstream code: {code}")
                    universe[code] = scheme
            for scheme in sorted({universe[c] for c in selected if c in universe}):
                for doc in load_scheme(cfg.schemes[scheme]):
                    if doc.code not in selected:
                        continue
                    if doc.code in docs:
                        raise ImportError(f"duplicate document code: {doc.code}")
                    path = Path(doc.path).resolve()
                    relative = path.relative_to(root).as_posix()
                    raw = path.read_bytes()
                    text, start, meta = _split(raw)
                    docs[doc.code] = SourceDocument(doc.code, scheme, relative, raw,
                                                     text, start, meta, doc.meta,
                                                     doc.status_value)
            if selected != set(docs):
                raise ImportError(f"unknown sample codes: {sorted(selected - set(docs))}")
            references = {f.args for f in facts if f.predicate == "ref_value" and f.args[0] in selected}
            statuses = {(f.args[0], f.args[1]) for f in facts
                        if f.predicate == "status" and f.args[0] in selected}
            if statuses != {(d.code, d.standing) for d in docs.values()}:
                raise ImportError("source standing changed while reading")
            # Preserve complete parsed scheme declarations as data, but do not
            # advertise all legacy rules as compiled native contracts.
            scope = {s: config_mapping["schemes"][s] for s in {d.scheme for d in docs.values()}}
            contracts = {s: describe(cfg.schemes[s], scope[s]) for s in sorted(scope)}
            values = {row for doc in docs.values() for row in field_rows(doc.code, doc.interpreted)}
            conditions = []
            for code, doc in sorted(docs.items()):
                contract = for_scheme(cfg.schemes[doc.scheme])
                for field in contract.fields:
                    if field.required_when or field.forbidden_when:
                        conditions.append([code, field.name,
                                           contract.demands(field, doc.interpreted),
                                           contract.forbids(field, doc.interpreted)])
            if cfg_path.read_bytes() != config_raw or any(
                (root / d.path).read_bytes() != d.raw for d in docs.values()
            ):
                raise ImportError("source changed during import")
    finally:
        reset_upstream()
    return Sample(namespace, source_ref, config_text, _hash(config_raw), docs, universe,
                  schema, references, scope, tuple(sorted(config_mapping)), contracts, values, conditions)


# Metadata is explicitly typed, not magically coerced to semantic fields.
FIELDS = {
    "source-path": "string", "source-sha256": "string", "source-ref": "string",
    "source-fragment": "reference", "authored-meta": "json", "interpreted-meta": "json",
    "source-standing": "string", "legacy-scheme": "json", "legacy-predicate": "json",
    "reference-source": "reference", "reference-field": "string",
    "reference-target": "string", "reference-state": "string",
    "declared-default": "json", "contract-coverage": "string",
}


def _reference_states(sample):
    targets = {}
    for name, row in sample.schema:
        if name == "ref_target":
            s, f, t = row
            targets.setdefault((s, f), set()).add(t)
    result = {}
    for code, field, target in sample.references:
        scheme = sample.docs[code].scheme
        if target not in sample.universe:
            state = "unresolved"
        elif sample.universe[target] not in targets.get((scheme, field), set()):
            # Match relations.lp literally; '*' is not a wildcard here.
            state = "wrong-or-unsupported-target"
        elif target not in sample.docs:
            state = "outside-sample"
        else:
            state = "resolved"
        result[code, field, target] = state
    return result


def _oracle(sample):
    from luria.facts import Fact
    from luria.logic import solve, rules
    facts = set(sample.schema)
    facts |= {("doc", (d.code, d.scheme)) for d in sample.docs.values()}
    facts |= {("ref_value", row) for row in sample.references}
    # Only relations.lp; this is the induced sample, not the full graph.
    return set(solve([rules("relations")], [Fact(n, row) for n, row in sorted(facts)]).get("held", ()))


def _code(record, oid):
    return record.get(oid).data["code"]


def _fields(record):
    return {name: record.resolve("@legacy/field/" + name) for name in FIELDS}


def native_references(record):
    """Recover normalized source assertions, including non-edge reference rows."""
    f = _fields(record)
    typ = record.resolve("@legacy/reference")
    rows = set()
    for _, oid in record.lookup("type_members", (typ,)):
        rev = record.get(oid)
        props = rev.data["properties"]
        rows.add((_code(record, props[f["reference-source"]]), props[f["reference-field"]],
                  props[f["reference-target"]], props[f["reference-state"]]))
    return rows


def native_held(record):
    """Read maintained held rows, with a fallback for legacy pilot databases."""
    if isinstance(record, ImportRecord):
        return record.facts("import_held")
    return _legacy_held(record)


def _legacy_held(record):
    """On-demand projection for the original RealizationRecord plan."""
    f = _fields(record)
    specs = {}
    for oid, kind in record.facts("identity"):
        if kind != "predicate":
            continue
        data = record.get(oid).data
        spec = data["properties"].get(f["legacy-predicate"])
        if spec:
            specs[oid] = spec
    result = set()
    for source, predicate, target in record.facts("asserted_edge"):
        if predicate not in specs:
            continue
        spec = specs[predicate]
        s = _code(record, source)
        t = _code(record, target)
        result.add((spec["scheme"], spec["field"], s, t))
        target_type = _code(record, record.get(target).data["type_id"])
        # The converse declaration is on the receiving side in relations.lp.
        for other in specs.values():
            if (other["scheme"] == target_type and spec["field"] in other["converses"]
                    and spec["scheme"] in other["targets"]):
                result.add((target_type, other["field"], t, s))
    return result


def recover_source(record, code):
    """Return exact original bytes and separately the original parsed metadata."""
    rev = record.get(record.resolve(code))
    return _recover_revision(record, rev)


def recover_source_revision(record, object_id, revision):
    """Recover a pinned observation even after a public code changes hands."""
    return _recover_revision(record, record.revision(object_id, revision))


def _recover_revision(record, rev):
    fields = _fields(record)
    props = rev.data["properties"]
    raw = record.revision(props[fields["source-fragment"]], 1).data["text"]["content"].encode("utf-8")
    if _hash(raw) != props[fields["source-sha256"]]:
        raise ImportError(f"source digest mismatch: {rev.id}@{rev.number}")
    return raw, unpack(props[fields["authored-meta"]])


def import_sample(record, sample, *, actor="native-import-pilot", validate=None):
    from .snapshot_import import stage_snapshot

    if record.head:
        raise ImportError("initial pilot requires empty native record; use explicit snapshot reconciliation")
    start = perf_counter()
    ns = sample.namespace
    tx = record.transaction(actor=actor, reason=f"Import bounded Luria sample {ns}@{sample.source_ref}")
    def ident(*parts):
        return _id(ns, *parts)
    fields = {name: tx.define_field(kind, object_id=ident("field", name),
                                  code="@legacy/field/" + name)
              for name, kind in FIELDS.items()}
    field_spec = tx.define_field("json", object_id=ident("field", "legacy-field-spec"),
                                 code="@legacy/field/legacy-field-spec")
    def props(**kwargs):
        return {fields[k.replace("_", "-")]: v for k, v in kwargs.items()}
    def loc(path):
        return f"{ns}@{sample.source_ref}:{path}"
    cfg_id = tx.fragment(sample.config, object_id=ident("config", sample.config_hash),
                         code="@legacy/config", authors=["Unattributed upstream source"],
                         source=loc("luria.yaml"))
    ref_type = tx.define_type(object_id=ident("reference-type"), code="@legacy/reference",
                              fields=list(fields.values()))
    types = {}
    terms = {}
    projected = {}
    mapping = {}
    for scheme, contract in sample.contracts.items():
        docs = [doc for _, doc in sorted(sample.docs.items()) if doc.scheme == scheme]
        status = contract["fields"].get("status", {})
        words = set(status.get("values", ())) | {doc.standing for doc in docs if doc.standing}
        scheme_terms = {
            word: tx.create("term", object_id=ident("standing", scheme, word),
                            code=f"@legacy/standing/{scheme}/{word}")
            for word in sorted(words)
        }
        terms.update({(scheme, word): oid for word, oid in scheme_terms.items()})
        declared, required, properties, report = stage_contract(
            tx, ident, scheme, contract, docs, field_spec, scheme_terms,
            default_field=fields["declared-default"], coverage_field=fields["contract-coverage"])
        mapping[scheme] = report
        projected.update(properties)
        types[scheme] = tx.define_type(object_id=ident("type", scheme), code=scheme,
            fields=[*fields.values(), field_spec, *declared.values()], required=required,
            standing_vocabulary=report["standing_vocabulary"],
            properties={field_spec: pack({"standing_roles": report["standing_roles"],
                                          "unsupported": report["unsupported"]}),
                        **props(legacy_scheme=pack(sample.scope[scheme]))})
    # Predicates are scoped by declaring scheme, not conflated by field name.
    declarations = {}
    for name, row in sample.schema:
        if name in ("ref", "ref_target", "ref_converse", "ref_derived", "ref_many",
                    "ref_required", "ref_invariant", "ref_label"):
            scheme, field, *rest = row
            if scheme not in types:
                continue
            spec = declarations.setdefault((scheme, field),
                {"scheme": scheme, "field": field, "targets": [], "converses": [],
                 "declarations": []})
            spec["declarations"].append([name, *rest])
            if name == "ref_target":
                spec["targets"].append(rest[0])
            elif name == "ref_converse":
                spec["converses"].append(rest[0])
    predicates = {}
    for (scheme, field), spec in sorted(declarations.items()):
        for k in ("targets", "converses", "declarations"):
            spec[k].sort()
        predicates[scheme, field] = tx.define_predicate(
            object_id=ident("predicate", scheme, field), code=f"@legacy/predicate/{scheme}/{field}",
            source_types=[types[scheme]], target_types=[types[t] for t in spec["targets"] if t in types],
            properties=props(legacy_predicate=spec))
    ids = {}
    for code, doc in sorted(sample.docs.items()):
        raw_hash = _hash(doc.raw)
        frag = tx.fragment(doc.text, authors=["Unattributed upstream source"], source=loc(doc.path),
                           object_id=ident("source", code, raw_hash))
        pieces = [Placement(ident("placement", code, raw_hash), frag, doc.body_start, len(doc.text))] \
            if doc.body_start < len(doc.text) else []
        ids[code] = tx.composition(pieces, object_id=ident("document", code), code=code,
            type_id=types[doc.scheme], standing=terms.get((doc.scheme, doc.standing)),
            properties=projected[code] | props(source_path=doc.path, source_sha256=raw_hash, source_ref=sample.source_ref,
                             source_fragment=frag, authored_meta=pack(doc.authored),
                             interpreted_meta=pack(doc.interpreted), source_standing=doc.standing))
    states = _reference_states(sample)
    for (code, field, target), state in sorted(states.items()):
        scheme = sample.docs[code].scheme
        kwargs = dict(object_id=ident("reference", code, field, target), type_id=ref_type,
                      properties=props(reference_source=ids[code], reference_field=field,
                                       reference_target=target, reference_state=state,
                                       source_ref=sample.source_ref))
        if state == "resolved":
            tx.relate(ids[code], predicates[scheme, field], ids[target], **kwargs)
        else:
            tx.create(**kwargs)
    expected_held = _oracle(sample)
    expected_refs = {(*row, state) for row, state in states.items()}
    expected_direct = {(ids[c], predicates[sample.docs[c].scheme, f], ids[t])
                       for (c, f, t), state in states.items() if state == "resolved"}

    def verify(candidate):
        conditions = sorted(row for code, doc in sample.docs.items()
                            for row in conditional_readings(
                                candidate, code, {name: spec["identity"] for name, spec
                                                 in mapping[doc.scheme]["fields"].items()},
                                field_spec, fields["interpreted-meta"]))
        if conditions != sorted(sample.conditions):
            raise ImportError("conditional field readings differ from upstream contract")
        for rule, subject, context, detail in candidate.findings():
            if subject not in ids.values() or rule not in {"required-field", "outside-vocabulary"}:
                raise ImportError(f"unexpected translated contract finding: {rule, subject, context, detail}")
        if native_normalized_rows(candidate, ids, fields["interpreted-meta"]) != sample.values:
            raise ImportError("normalized field rows differ from upstream export")
        if native_references(candidate) != expected_refs:
            raise ImportError("normalized reference preservation differs")
        if candidate.facts("asserted_edge") != expected_direct:
            raise ImportError("native direct relation set differs")
        if native_held(candidate) != expected_held:
            raise ImportError("native converse projection differs from upstream Clingo")
        if candidate.revision(cfg_id, 1).data["text"]["content"] != sample.config:
            raise ImportError("configuration round trip differs")
        for code, doc in sample.docs.items():
            raw, meta = recover_source(candidate, code)
            rev = candidate.get(ids[code])
            if (raw != doc.raw or pack(meta) != pack(doc.authored)
                    or rev.data["properties"][fields["interpreted-meta"]] != pack(doc.interpreted)
                    or candidate.realize(ids[code]).text != doc.text[doc.body_start:]
                    or {field: value for field, value in rev.data["properties"].items()
                        if field not in fields.values()} != projected[code]
                    or rev.data["type_id"] != types[doc.scheme]
                    or rev.data["standing"] != terms.get((doc.scheme, doc.standing))):
                raise ImportError(f"document round trip differs: {code}")
        if validate is not None:
            validate(candidate)

    stage_snapshot(tx, sample, ids, cfg_id, fields["source-fragment"])
    tx.commit(validate=verify)
    return {
        "contract_mapping": mapping,
        "conditional_readings": sample.conditions,
        "native_findings": sorted([rule, _code(record, subject), context, detail]
                                  for rule, subject, context, detail in record.findings()),
        "normalized_field_rows": len(sample.values),
        "namespace": ns, "source_ref": sample.source_ref, "source_ref_verified": False,
        "head": record.head, "sample_codes": sorted(ids), "source_documents": len(sample.universe),
        "sample_documents": len(ids), "source_bytes": sum(len(d.raw) for d in sample.docs.values()),
        "configuration_sha256": sample.config_hash, "identities": len(record.facts("identity")),
        "reference_states": dict(sorted(Counter(states.values()).items())),
        "nonlocal_references": [list(row) for row in sorted(expected_refs) if row[-1] != "resolved"],
        "direct_edges": len(expected_direct), "held_edges": len(expected_held),
        "held_rows": [list(row) for row in sorted(expected_held)],
        "verified": ["raw UTF-8 bytes", "parsed authored and interpreted metadata",
                     "body text and original coordinates", "scheme and observed standing",
                     "normalized field rows vs upstream export", "normalized reference tuples", "direct assertion tuples",
                     "induced held tuples vs upstream Clingo", "configuration bytes"],
        "unsupported": [
            "Git historical revision reconstruction; source versions/aliases remain metadata",
            "automatic identity matching and reconciliation of independently edited branches",
            "conditional field maintenance requires the opt-in governance plan",
            "reference fields preserve interpreted spellings; resolution is represented by separate relations",
            "uniqueness, invariants, group rules and field constraints outside the scoped governance plan",
            "standing transitions and enforcement of in-force/retirement/successor roles",
            "raw citation occurrences, inline typed references, acknowledgements, journals, fragments",
            "external/remote reference resolution, nonselected document bytes, included config files",
            "patterns, chains, views, lint, derived-field rules (interpreted values retained)",
        ],
        "configuration_sections": list(sample.top_level),
        "seconds": {"stage_commit_verify": perf_counter() - start},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("--namespace", required=True)
    parser.add_argument("--source-ref", required=True, help="caller-supplied source revision label")
    parser.add_argument("--code", action="append", required=True)
    parser.add_argument("--storage", choices=("json", "compact", "interned"), default="json")
    parser.add_argument("--governance", action="store_true", help="maintain and verify scoped legacy findings")
    parser.add_argument("--mapping", type=Path, help="reviewed JSON lineage for an existing pilot")
    parser.add_argument("--expected-head", type=int, help="required lease when reconciling")
    args = parser.parse_args(argv)
    dest = args.database.absolute()
    def check():
        if any(os.path.lexists(str(dest)+suffix) for suffix in ("", "-wal", "-shm", "-journal")):
            raise FileExistsError(dest)
    if (args.mapping is None) != (args.expected_head is None):
        parser.error("--mapping and --expected-head must be supplied together")
    if args.mapping is None:
        check()
    elif not dest.is_file():
        parser.error("reconciliation requires an existing database")
    start = perf_counter()
    sample = read_sample(args.project, namespace=args.namespace, source_ref=args.source_ref, codes=args.code)
    read_seconds = perf_counter() - start
    record_class = ImportRecord
    validate = None
    if args.governance:
        from .import_governance import GovernanceRecord, governance_rows, upstream_findings

        record_class = GovernanceRecord
        expected = upstream_findings(args.project, sample)

        def validate(candidate):
            actual = governance_rows(candidate)
            if actual != expected:
                raise ImportError(f"governance parity differs: missing={sorted(expected - actual)}, "
                                  f"extra={sorted(actual - expected)}")

    if args.mapping is not None:
        from .snapshot_import import reconcile_sample

        lineage = json.loads(args.mapping.read_text(encoding="utf-8"))
        with record_class(dest, storage=args.storage) as record:
            report = reconcile_sample(record, sample, lineage, expected_head=args.expected_head,
                                      validate=validate)
            if args.governance and not report["idempotent"]:
                report["governance_findings"] = sorted(governance_rows(record))
        print(json.dumps(report, indent=2))
        return
    with record_class(storage=args.storage) as record:
        report = import_sample(record, sample, validate=validate)
        if args.governance:
            report["governance_findings"] = sorted(governance_rows(record))
        with tempfile.TemporaryDirectory(prefix=".native-import-", dir=dest.parent) as tmp:
            candidate = Path(tmp) / "record.db"
            db = sqlite3.connect(candidate)
            try:
                record._store.db.backup(db)
                if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ImportError("candidate SQLite integrity check failed")
            finally:
                db.close()
            check()
            os.link(candidate, dest)
        report["storage"] = args.storage
        report["database_bytes"] = dest.stat().st_size
        report["seconds"]["read_source"] = read_seconds
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
