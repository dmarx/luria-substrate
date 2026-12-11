"""Versioned native, purpose-specific publication specifications.

A profile is an entity, not executable configuration. Native views select
evidence; current governing context is mandatory and clearly separate.
"""
from dataclasses import dataclass
import json

from .documentation import inspect_all, markdown
from .journal import JournalError
from .publication import PublicationSpec, manifest, publish_files, sha, source, view_manifest
from .realization import Segment

TYPE = "PUBLICATION-SPECIFICATION"
FIELD = "publication-definition"
RENDERERS = ("context-text-v1", "context-html-v1")


def install(tx):
    field = tx.define_field("json", code=FIELD)
    typ = tx.define_type(code=TYPE, fields=[field], required=[field], closed=True)
    return typ, field


def ids(record):
    typ = record.resolve(TYPE)
    return () if typ is None else tuple(sorted(oid for _, oid in record.lookup("type_members", (typ,))))


def specification(record, oid):
    rev = record.get(oid)
    if rev is None or rev.kind != "entity" or rev.data["type_id"] != record.resolve(TYPE) or rev.data["withdrawn"] or rev.data["successors"]:
        raise JournalError("expected live publication specification")
    d = rev.data["properties"].get(record.resolve(FIELD))
    if type(d) is not dict or set(d) != {"version", "purpose", "evidence_view", "documents", "renderers", "max_bytes"}:
        raise JournalError("invalid publication specification shape")
    if type(d["version"]) is not int or d["version"] != 1:
        raise JournalError("unsupported publication specification version")
    if not rev.data["code"] or type(d["purpose"]) is not str or not d["purpose"].strip():
        raise JournalError("publication needs code and purpose")
    if type(d["max_bytes"]) is not int or not 1 <= d["max_bytes"] <= 1024*1024:
        raise JournalError("publication byte budget must be 1..1048576")
    renderers = d["renderers"]
    if type(renderers) is not list or not renderers or any(type(x) is not str or x not in RENDERERS for x in renderers) or len(set(renderers)) != len(renderers):
        raise JournalError("unsupported or duplicate publication renderer")
    docs = d["documents"]
    if type(docs) is not list or any(type(x) is not str for x in docs) or len(set(docs)) != len(docs):
        raise JournalError("invalid publication document selection")
    doc_types = {record.resolve("DOCUMENTATION"), record.resolve("DOCUMENTATION-PASSAGE")} - {None}
    for x in docs:
        v = record.get(x)
        if v is None or v.kind != "composition" or v.data["type_id"] not in doc_types:
            raise JournalError("publication document selection must reference native documentation")
    evidence = record.get(d["evidence_view"])
    if evidence is None or evidence.kind != "view":
        raise JournalError("publication evidence requires a native view")
    # Restrict the view to ordinary question/evidence material. No nested
    # arbitrary views, governing aliases or unmarked documentation bodies.
    allowed = {record.resolve("OBSERVATION"), record.resolve("QUESTION")} - {None}
    for row in evidence.data["realization"]["segments"]:
        s = Segment(*row)
        target = record.get(s.target)
        if s.mode == "query":
            if target.kind != "query_binding" or target.data["realization"]["params"]["type"] not in allowed:
                raise JournalError("publication query must select observation/question material")
        else:
            v = record.revision(s.target, s.revision) if s.mode == "pin" else target
            if v.kind != "composition" or v.data["type_id"] not in allowed:
                raise JournalError("publication evidence must select observation/question material")
    return rev, d


def validate_profiles(record):
    for oid in ids(record):
        specification(record, oid)


@dataclass(frozen=True)
class Selection:
    code: str
    text: str
    documents: tuple
    views: dict
    metadata: dict
    renderers: tuple


def select(record, oid):
    with record.snapshot():
        rev, spec = specification(record, oid)
        working = record.preview(record.resolve("WORKING-CONTEXT"))
        evidence = record.preview(spec["evidence_view"])
        if working.status != "ok" or evidence.status != "ok":
            raise JournalError("blocked publication selection")
        all_docs = inspect_all(record)
        selected = tuple(all_docs[x] for x in spec["documents"])
        if any(d.status == "blocked" or d.text is None for d in selected):
            raise JournalError("blocked documentation selection")
        # The evidence view has occurrence-specific source provenance. Label
        # each actual selected revision, including pinned historic standings.
        members = {}
        for x in evidence.manifest["sources"]:
            key = (x["material"], x["revision"])
            v = record.revision(*key)
            standing = record.at(v.data["standing"], v.commit) if v.data["standing"] else None
            members[key] = {"id": v.id, "revision": v.number, "code": v.data["code"],
                            "standing": standing.data["code"] if standing else None}
        lines = ["# " + rev.data["code"], spec["purpose"],
                 "\n--- ACTIVE GOVERNING CONTEXT ---", working.text.strip(),
                 "\n--- SELECTED EVIDENCE AND QUESTIONS (not governing) ---"]
        lines += [f"{v['code']}@{v['revision']} [{v['standing'] or 'unspecified'}]" for v in members.values()]
        lines += [evidence.text.strip(), "\n--- SELECTED DOCUMENTATION (not governing; review status applies) ---"]
        lines += [markdown(d) for d in selected]
        text = "\n".join(lines).rstrip() + "\n"
        length = len(text.encode("utf-8"))
        if length > spec["max_bytes"]:
            raise JournalError(f"publication exceeds byte budget ({length} > {spec['max_bytes']}); narrow selection")
        views = {"WORKING-CONTEXT": view_manifest(record, "WORKING-CONTEXT"),
                 spec["evidence_view"]: {"status": evidence.status, "digest": evidence.digest, "manifest": evidence.manifest}}
        metadata = {"id": oid, "code": rev.data["code"], "revision": rev.number, "commit": rev.commit,
                    "definition": spec, "evidence_members": list(members.values()),
                    "utf8_bytes": length, "text_sha256": sha(text.encode("utf-8"))}
        metadata["selection_digest"] = sha(json.dumps({"specification": metadata,
            "views": views, "documents": [d.metadata() for d in selected]},
            sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii"))
        return Selection(rev.data["code"], text, selected, views, metadata, tuple(spec["renderers"]))


def render_text(selection):
    return "context.txt", selection.text


def render_html(selection):
    # A standalone renderer with no external resources or executable
    # user-supplied templates. Preserve exact context text, escaped.
    from .publication_templates import render
    return "index.html", render("scoped-context.html", title=selection.code, text=selection.text)


_REGISTRY = {"context-text-v1": render_text, "context-html-v1": render_html}


def outputs(selection):
    return dict(_REGISTRY[key](selection) for key in selection.renderers)


def publish_profile(directory, destination, code, *, source_ref="main"):
    from .project_record import check, resolve
    from importlib.resources import files
    with source(directory, validate=check) as (journal, txs):
        selection = select(journal.record, resolve(journal.record, code))
        rendered = outputs(selection)
        assets = {}
        if "context-html-v1" in selection.renderers:
            assets["scoped-context.html"] = sha(files("luria_substrate").joinpath("publication_templates", "scoped-context.html").read_bytes())
        renderer = "native-scoped-context-v1"
        m = manifest(journal, source_ref=source_ref, renderer=renderer, outputs=rendered,
                     documents=selection.documents, views=selection.views, assets=assets,
                     spec=PublicationSpec(renderer, "native-profile-selection"),
                     extra={"profile": selection.metadata})
        rendered["manifest.json"] = json.dumps(m, sort_keys=True, indent=2) + "\n"
        publish_files(directory, txs, destination, rendered)
