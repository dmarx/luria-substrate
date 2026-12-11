"""Optional, derived Arrow IPC and Parquet logical knowledge tables.

Exact history payloads are canonical native JSON. Typed tables are
projections with explicit scope, not a replay or restoration format.
"""
from __future__ import annotations

import json

from .native import canonical
from .documentation import inspect_all
from .publication import sha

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


def fields(name, schemas=SCHEMAS):
    return [tuple(x.split(":")) for x in schemas[name].split()]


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


def tables(data, *, head, journal_digest, schemas=SCHEMAS, scope="record"):
    pa = pyarrow()
    types = {"s": pa.string(), "i": pa.int64(), "b": pa.bool_(), "l": pa.list_(pa.field("element", pa.string()))}
    result = {}
    for name in schemas:
        cols = fields(name, schemas)
        schema = pa.schema([pa.field(key, types[typ]) for key, typ in cols],
            metadata={b"schema_version": str(SCHEMA_VERSION).encode(),
                      b"table": name.encode(), b"head": str(head).encode(),
                      b"journal_digest": (journal_digest or "").encode(),
                      b"fidelity": b"derived-read-only", **({b"scope": scope.encode()} if scope != "record" else {})})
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


def render_columnar(journal, txs, documents, requested):
    """Render selected analytical formats from the caller's coherent source."""
    pa = pyarrow()
    r = journal.record
    data = rows(r, transactions=txs, documents=documents)
    ts = tables(data, head=r.head, journal_digest=journal.digest)
    fmt = "both" if set(requested) == {"arrow", "parquet"} else requested[0]
    return encoded_tables(ts, fmt), {"columnar": {
        "schema_version": SCHEMA_VERSION, "formats": list(formats(fmt)),
        "pyarrow": pa.__version__, "logical_digest": logical_digest(data),
        "tables": {n: {"columns": fields(n), "rows": len(v)} for n, v in data.items()},
        "recovery": False, "offsets": "Unicode code points, half-open",
        "property_scope": "current live properties; historical values in revision payload"}}


def publish_columnar(directory, destination, *, format="both", source_ref="main"):
    from .publication import publish
    return publish(directory, "PUB-RECORD", formats=list(formats(format)),
                   destination=destination, source_ref=source_ref)


# A scoped selection is NOT a truncated whole-record export. Its tables
# have different names and an explicit scope; no implied graph closure.
SCOPED_SCHEMAS = {
    "selected_context": "profile_id:s profile_revision:i selection_digest:s text:s utf8_bytes:i",
    "selected_revision": "id:s number:i kind:s commit_id:i payload_json:s",
    "selected_input": "section:s id:s number:i",
    "selected_source": "section:s ordinal:i fragment_id:s material_id:s material_revision:i placement_id:s path:l start_cp:i end_cp:i output_start:i output_end:i",
    "selected_document": SCHEMAS["document"],
    "selected_dependency": SCHEMAS["dependency"],
    "selected_evidence": "id:s number:i code:s standing:s",
}


def scoped_rows(record, selection):
    """Exact revisions and occurrences in a single already-realized context.

    References in revision payloads need not resolve within this projection;
    it is neither a graph closure nor a redaction/access-control mechanism.
    """
    out = {n: [] for n in SCOPED_SCHEMAS}
    keys = set()
    def add(section, oid, number):
        keys.add((oid, number))
        out["selected_input"].append([section, oid, number])
    def view(section, m):
        for oid, number in m["revisions"]:
            add(section, oid, number)
        for i, s in enumerate(m["sources"]):
            out["selected_source"].append([section, i, s["fragment"], s["material"], s["revision"],
                s["placement"], s["path"], s["start"], s["end"], s["output_start"], s["output_end"]])
    p = selection.metadata
    out["selected_context"].append([p["id"], p["revision"], p["selection_digest"], selection.text, p["utf8_bytes"]])
    add("specification", p["id"], p["revision"])
    for section, vm in sorted(selection.views.items()):
        view(section, vm["manifest"])
    for e in p["evidence_members"]:
        out["selected_evidence"].append([e["id"], e["revision"], e["code"], e["standing"]])
    for d in selection.documents:
        out["selected_document"].append([d.id, d.code, d.kind, d.revision, d.status, d.own_status,
            d.baseline, d.baseline_commit, d.publication_view, d.review_view, d.review_digest, d.text,
            json.dumps(d.metadata(), sort_keys=True, ensure_ascii=True, separators=(",", ":"))])
        view("document:"+d.id, d.publication_manifest["manifest"])
        for dep in d.dependencies:
            add("reliance:"+d.id, dep["id"], dep["revision"])
            out["selected_dependency"].append([d.id, dep["id"], dep["revision"], dep["role"]])
    for oid, number in sorted(keys):
        rev = record.revision(oid, number)
        out["selected_revision"].append([oid, number, rev.kind, rev.commit, rev.payload])
    out["selected_input"] = [list(x) for x in sorted(set(map(tuple, out["selected_input"])))]
    return out


def render_scoped_columnar(journal, selection, requested):
    data = scoped_rows(journal.record, selection)
    ts = tables(data, head=journal.record.head, journal_digest=journal.digest,
                schemas=SCOPED_SCHEMAS, scope="context")
    fmt = "both" if set(requested) == {"arrow", "parquet"} else requested[0]
    return encoded_tables(ts, fmt), {"columnar": {
        "schema_version": 1, "scope": "selected-context-revisions-and-occurrences",
        "formats": list(formats(fmt)), "pyarrow": pyarrow().__version__,
        "logical_digest": logical_digest(data),
        "selection_digest": selection.metadata["selection_digest"],
        "tables": {n: {"columns": fields(n, SCOPED_SCHEMAS), "rows": len(v)} for n,v in data.items()},
        "offsets": "Unicode code points, half-open, relative to each unwrapped view",
        "recovery": False, "graph_closure": False, "access_control": False,
        "byte_budget_scope": "rendered context text only"}}
