"""Optional, derived Arrow IPC and Parquet logical knowledge tables.

Exact history payloads are canonical native JSON. Typed tables are
projections with explicit scope, not a replay or restoration format.
"""
from __future__ import annotations

import json

from .native import canonical
from .documentation import inspect_all
from .publication import (PublicationSpec, manifest, publish_files, sha, source,
                          text_outputs, view_manifest)

SCHEMA_VERSION = 1
SCHEMAS = {
    "identity": "id:s kind:s",
    "revision": "id:s number:i commit_id:i payload_json:s",
    "event": "commit_id:i id:s operation:s before_revision:i after_revision:i",
    "commit": "commit_id:i actor:s reason:s journal_digest:s",
    "object_head": "id:s number:i",
    "current": "id:s kind:s number:i commit_id:i code:s type_id:s standing:s withdrawn:b",
    "property": "id:s field:s value_json:s value_kind:s",
    "relation": "source_id:s predicate:s target_id:s assertion_id:s",
    "classification": "type_id:s id:s",
    "standing": "standing_id:s id:s",
    "successor": "id:s successor_id:s",
    "fragment": "id:s number:i content:s authors:l source_json:s",
    "placement": "id:s number:i ordinal:i placement_id:s fragment_id:s start_cp:i end_cp:i output_start:i output_end:i",
    "annotation": "id:s number:i target_id:s target_revision:i layer_id:s intervals_json:s value_json:s",
    "capture": "id:s number:i view_id:s base_commit:i digest:s manifest_json:s",
    "capture_freshness": "id:s status:s",
    "view": "id:s status:s payload_json:s",
    "query": "id:s status:s payload_json:s",
    "document": "id:s code:s kind:s number:i status:s own_status:s baseline_id:s baseline_commit:i publication_view:s review_view:s review_digest:s text:s metadata_json:s",
    "dependency": "document_id:s target_id:s target_revision:i role:s",
    "inclusion": "document_id:s ordinal:i fragment_id:s material_id:s material_revision:i placement_id:s path:l start_cp:i end_cp:i output_start:i output_end:i",
}


def fields(name):
    return [tuple(x.split(":")) for x in SCHEMAS[name].split()]


def pyarrow():
    try:
        import pyarrow as pa
    except ImportError as exc:
        raise RuntimeError("install optional dependency: pip install '.[columnar]'") from exc
    return pa


def rows(record, *, transactions=(), documents=None):
    """Select a coherent logical record head, including exact revision facts."""
    out = {name: [] for name in SCHEMAS}
    with record.snapshot() as head:
        identity = sorted(record.facts("identity"))
        kinds = dict(identity)
        out["identity"] = [list(row) for row in identity]
        out["revision"] = [list(row) for row in sorted(record.facts("revision"))]
        out["event"] = [[c, oid, op, before or None, after]
                        for c, oid, op, before, after in sorted(record.facts("event"))]
        if transactions and len(transactions) != head:
            raise ValueError("transaction list does not match snapshot")
        for n in range(1, head+1):
            info = record.commit_info(n)
            out["commit"].append([n, info.actor, info.reason,
                                  transactions[n-1].digest if transactions else None])
        out["object_head"] = [list(row) for row in sorted(record.facts("object_head"))]
        for oid, kind, number, commit, payload in sorted(record.facts("current")):
            data = json.loads(payload)
            out["current"].append([oid, kind, number, commit, data["code"], data["type_id"],
                                   data["standing"], data["withdrawn"]])
        for oid, field, raw in sorted(record.facts("property")):
            value = json.loads(raw)
            value_kind = {type(None): "null", bool: "boolean", int: "integer", float: "number",
                          str: "string", list: "array", dict: "object"}[type(value)]
            out["property"].append([oid, field, raw, value_kind])
        for name, collection in (("relation", "asserted_relation"), ("classification", "classification"),
                                 ("standing", "standing"), ("successor", "successor"),
                                 ("capture_freshness", "capture_freshness"), ("view", "view_result"),
                                 ("query", "query_result")):
            out[name] = [list(row) for row in sorted(record.facts(collection))]
        for oid, number, _, payload in out["revision"]:
            d = json.loads(payload)
            t = d.get("text", {})
            kind = kinds[oid]
            if kind == "fragment":
                out["fragment"].append([oid, number, t["content"], t["authors"],
                                        canonical(t.get("source"))])
            elif kind == "composition":
                offset = 0
                for i, (pid, f, start, end) in enumerate(t["pieces"]):
                    out["placement"].append([oid, number, i, pid, f, start, end, offset,
                                              offset+end-start])
                    offset += end-start
                if "realization" in d:
                    m = d["realization"]
                    out["capture"].append([oid, number, m["view"], m["base_commit"], m["digest"],
                                           canonical(m["manifest"])])
            elif kind == "annotation":
                target, rev, intervals = t["selection"]
                out["annotation"].append([oid, number, target, rev, t["layer"],
                                          canonical(intervals), canonical(t["value"])])
        if documents is None:
            documents = list(inspect_all(record).values()) if record.resolve("DOCUMENTATION") else []
        for d in sorted(documents, key=lambda d: d.id):
            out["document"].append([d.id, d.code, d.kind, d.revision, d.status, d.own_status,
                                    d.baseline, d.baseline_commit, d.publication_view, d.review_view,
                                    d.review_digest, d.text, json.dumps(d.metadata(), sort_keys=True,
                                    ensure_ascii=True, separators=(",", ":"))])
            for p in d.dependencies:
                out["dependency"].append([d.id, p["id"], p["revision"], p["role"]])
            for i, s in enumerate(d.publication_manifest["manifest"].get("sources", [])):
                out["inclusion"].append([d.id, i, s["fragment"], s["material"], s["revision"],
                                         s["placement"], s["path"], s["start"], s["end"],
                                         s["output_start"], s["output_end"]])
    return out


def logical_digest(data):
    return sha(canonical(data).encode("ascii"))


def tables(data, *, head, journal_digest):
    pa = pyarrow()
    types = {"s": pa.string(), "i": pa.int64(), "b": pa.bool_(), "l": pa.list_(pa.field("element", pa.string()))}
    result = {}
    for name in SCHEMAS:
        cols = fields(name)
        schema = pa.schema([pa.field(key, types[typ]) for key, typ in cols],
            metadata={b"schema_version": str(SCHEMA_VERSION).encode(),
                      b"table": name.encode(), b"head": str(head).encode(),
                      b"journal_digest": (journal_digest or "").encode(),
                      b"fidelity": b"derived-read-only"})
        values = data[name]
        result[name] = pa.Table.from_arrays(
            [pa.array([row[i] for row in values], type=types[typ]) for i, (_, typ) in enumerate(cols)],
            schema=schema)
    return result


def encode(table, format):
    pa = pyarrow()
    sink = pa.BufferOutputStream()
    if format == "arrow":
        with pa.ipc.new_file(sink, table.schema) as writer:
            writer.write_table(table)
    elif format == "parquet":
        import pyarrow.parquet as pq
        pq.write_table(table, sink, compression="zstd", version="2.6",
                       use_dictionary=True, write_statistics=True)
    else:
        raise ValueError("unknown columnar format")
    return sink.getvalue().to_pybytes()


def decode(raw, format):
    pa = pyarrow()
    if format == "arrow":
        with pa.ipc.open_file(pa.BufferReader(raw)) as reader:
            return reader.read_all()
    if format == "parquet":
        import pyarrow.parquet as pq
        return pq.read_table(pa.BufferReader(raw), use_threads=False)
    raise ValueError("unknown columnar format")


def formats(format):
    if format == "both":
        return ("arrow", "parquet")
    if format in ("arrow", "parquet"):
        return (format,)
    raise ValueError("unknown columnar format")


def encoded_tables(ts, format):
    out = {}
    for fmt in formats(format):
        for name, table in ts.items():
            raw = encode(table, fmt)
            restored = decode(raw, fmt)
            if not restored.equals(table, check_metadata=True):
                raise ValueError(f"columnar round trip mismatch: {name}.{fmt}")
            out[f"{name}.{fmt}"] = raw
    return out


def publish_columnar(directory, destination, *, format="both", source_ref="main"):
    from .project_record import check
    pa = pyarrow()
    fmts = formats(format)
    with source(directory, validate=check) as (journal, txs):
        r = journal.record
        with r.snapshot() as head:
            docs, outputs = text_outputs(r)
            data = rows(r, transactions=txs, documents=docs)
            ts = tables(data, head=head, journal_digest=journal.digest)
            outputs.update(encoded_tables(ts, format))
            renderer = "native-columnar-v1"
            spec = PublicationSpec(renderer, "full-logical-history-and-current-views")
            m = manifest(journal, source_ref=source_ref, renderer=renderer, outputs=outputs,
                documents=docs, views={c: view_manifest(r, c) for c in ("WORKING-CONTEXT", "OPEN-PROPOSALS")},
                spec=spec, extra={"columnar": {"schema_version": SCHEMA_VERSION,
                    "formats": list(fmts), "pyarrow": pa.__version__, "logical_digest": logical_digest(data),
                    "tables": {n: {"columns": fields(n), "rows": len(v)} for n, v in data.items()},
                    "recovery": False, "offsets": "Unicode code points, half-open",
                    "property_scope": "current live properties; historical values in revision payload"}})
        outputs["manifest.json"] = json.dumps(m, sort_keys=True, indent=2) + "\n"
        publish_files(directory, txs, destination, outputs)
