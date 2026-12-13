"""Versioned native, purpose-specific publication specifications.

A profile is an entity, not executable configuration. Native views select
evidence; current governing context is mandatory and clearly separate.
"""
from dataclasses import dataclass
import json

from .documentation import inspect_all, markdown
from .journal import JournalError
from .publication import sha, view_manifest
from .realization import Segment
from .query_expression import binding_types
from .native import InvalidMutation
from .structured_selection import capture_selection, validate_passages, render as render_passages
from .ontology_publication import validate_scope, ontology_selection

TYPE = "PUBLICATION-SPECIFICATION"
FIELD = "publication-definition"
LEGACY_CONTEXT_RENDERERS = ("context-text-v1", "context-html-v1")
CONTEXT_RENDERERS = LEGACY_CONTEXT_RENDERERS + ("context-arrow-v1", "context-parquet-v1")
RECORD_RENDERERS = ("native-text-v1", "project-html-v3", "record-arrow-v1", "record-parquet-v1")
FORMATS = dict(zip(CONTEXT_RENDERERS, ("text", "html", "arrow", "parquet")))
FORMATS.update(zip(RECORD_RENDERERS, ("text", "html", "arrow", "parquet")))
VIEW_RENDERERS = ("view-text-v1", "view-html-v1")
ROW_RENDERERS = ("row-text-v1", "row-html-v1")
ONTOLOGY_RENDERERS = ("ontology-text-v1", "ontology-html-v1")
FORMATS.update(zip(ONTOLOGY_RENDERERS, ("text", "html")))
FORMATS.update(zip(VIEW_RENDERERS, ("text", "html")))
FORMATS.update(zip(ROW_RENDERERS, ("text", "html")))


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
    if type(d) is not dict or type(d.get("version")) is not int:
        raise JournalError("invalid publication specification shape")
    version = d["version"]
    common = {"version", "purpose", "renderers"}
    context = {"evidence_view", "documents", "max_bytes"}
    if version == 1:
        expected = common | context
        scope = "context"
    elif version == 2:
        scope = d.get("scope")
        if scope not in ("context", "record", "views", "ontology", "rows"):
            raise JournalError("unsupported publication scope")
        expected = common | {"scope", "defaults"} | (context if scope == "context" else {"sections"} if scope in ("views", "rows") else {"kinds", "description_field", "include_withdrawn"} if scope == "ontology" else set())
    else:
        raise JournalError("unsupported publication specification version")
    if set(d) != expected:
        raise JournalError("invalid publication specification shape")
    if not rev.data["code"] or type(d["purpose"]) is not str or not d["purpose"].strip():
        raise JournalError("publication needs code and purpose")
    allowed = RECORD_RENDERERS if scope == "record" else VIEW_RENDERERS if scope == "views" else ROW_RENDERERS if scope == "rows" else ONTOLOGY_RENDERERS if scope == "ontology" else CONTEXT_RENDERERS
    if version == 1:
        allowed = LEGACY_CONTEXT_RENDERERS
    renderers = d["renderers"]
    if type(renderers) is not list or not renderers or any(type(x) is not str or x not in allowed for x in renderers) or len(set(renderers)) != len(renderers):
        raise JournalError("unsupported or duplicate publication renderer")
    defaults = d.get("defaults", renderers)
    if type(defaults) is not list or not defaults or any(type(x) is not str or x not in renderers for x in defaults) or len(set(defaults)) != len(defaults):
        raise JournalError("invalid publication renderer defaults")
    if scope == "record":
        return rev, d
    if scope == "ontology":
        validate_scope(record, d)
        return rev, d
    if scope == "rows":
        sections = d["sections"]
        if type(sections) is not list or not sections:
            raise JournalError("row publication requires ordered sections")
        for section in sections:
            if (type(section) is not dict or set(section) != {"title","binding","passages"}
                    or type(section["title"]) is not str or not section["title"].strip()
                    or "\n" in section["title"] or type(section["binding"]) is not str):
                raise JournalError("invalid row publication section")
            try:
                binding=record.get(section["binding"])
                validate_passages(section["passages"])
            except InvalidMutation as exc:
                raise JournalError("invalid row publication binding or passages") from exc
            if binding is None or binding.kind!="query_binding":
                raise JournalError("row publication requires native query bindings")
        return rev,d
    if scope == "views":
        sections = d["sections"]
        if type(sections) is not list or not sections:
            raise JournalError("view publication requires ordered sections")
        seen = set()
        for section in sections:
            if type(section) is not dict or set(section) != {"title", "view"} or type(section["title"]) is not str or not section["title"].strip() or "\n" in section["title"] or type(section["view"]) is not str:
                raise JournalError("invalid view publication section")
            view = record.get(section["view"])
            if view is None or view.kind != "view" or section["view"] in seen:
                raise JournalError("view publication requires distinct native views")
            seen.add(section["view"])
        return rev, d
    # The author chooses the bound; this is a positive UTF-8 byte budget,
    # not a runtime resource quota or a model context-window estimate.
    if type(d["max_bytes"]) is not int or d["max_bytes"] <= 0:
        raise JournalError("publication byte budget must be a positive integer")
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
            try:
                candidates = binding_types(record, target.id) if target.kind == "query_binding" else frozenset()
            except InvalidMutation as exc:
                raise JournalError("unknown publication query candidate domain") from exc
            if not candidates or not candidates <= allowed:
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
        if spec.get("scope", "context") == "ontology":
            text, sections, inputs = ontology_selection(record, spec)
            metadata = {"id": oid, "code": rev.data["code"], "revision": rev.number, "commit": rev.commit,
                        "definition": spec, "sections": sections, "ontology_inputs": inputs,
                        "utf8_bytes": len(text.encode("utf-8")), "text_sha256": sha(text.encode("utf-8"))}
            metadata["selection_digest"] = sha(json.dumps(metadata, sort_keys=True, ensure_ascii=True,
                separators=(",", ":"), allow_nan=False).encode("ascii"))
            return Selection(rev.data["code"], text, (), {}, metadata, tuple(spec["renderers"]))
        if spec.get("scope", "context") == "rows":
            return select_rows(record, rev, spec)
        if spec.get("scope", "context") == "views":
            return select_views(record, rev, spec)
        if spec.get("scope", "context") != "context":
            raise JournalError("expected view or context selection")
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


def select_views(record, rev, spec):
    """Realize ordered named native views without injecting agent context."""
    views, sections = {}, []
    lines = ["# " + spec["purpose"], ""]
    for section in spec["sections"]:
        oid = section["view"]
        preview = record.preview(oid)
        if preview.status != "ok":
            raise JournalError("blocked view publication section")
        views[oid] = {"status": preview.status, "digest": preview.digest, "manifest": preview.manifest}
        members = []
        seen = set()
        for src in preview.manifest["sources"]:
            key = (src["material"], src["revision"])
            if key in seen:
                continue
            seen.add(key)
            v = record.revision(*key)
            standing = record.at(v.data["standing"], v.commit) if v.data["standing"] else None
            members.append({"id": v.id, "revision": v.number, "code": v.data["code"],
                            "standing": standing.data["code"] if standing else None})
        sections.append({**section, "members": members})
        lines.extend(["## " + section["title"], "",
                      "Entries: " + ", ".join(f"{m['code'] or m['id']}@{m['revision']} [{m['standing'] or 'unspecified'}]" for m in members) if members else "No matching entries.", ""])
        if preview.text.strip():
            # Retain the selected rule wording, without copying it into
            # a second authoritative document.
            lines.extend([preview.text.strip(), ""])
    text = "\n".join(lines).rstrip() + "\n"
    metadata = {"id": rev.id, "code": rev.data["code"], "revision": rev.number, "commit": rev.commit,
                "definition": spec, "sections": sections, "utf8_bytes": len(text.encode("utf-8")),
                "text_sha256": sha(text.encode("utf-8"))}
    metadata["selection_digest"] = sha(json.dumps({"specification": metadata, "views": views},
        sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii"))
    return Selection(rev.data["code"], text, (), views, metadata, tuple(spec["renderers"]))


def select_rows(record, rev, spec):
    """One ordered structured selection for all presentation outputs.

    Base commit belongs to the enclosing delivery manifest, not semantic
    selection identity. Keep complete rows and attributed occurrences.
    A blocked section aborts the selection; it is never a clean inbox.
    """
    sections=[]
    lines=["# "+spec["purpose"],""]
    for index,section in enumerate(spec["sections"]):
        try:
            captured=capture_selection(record,section["binding"],section["passages"])
        except InvalidMutation as exc:
            raise JournalError(f"blocked row publication section {index}: {exc}") from exc
        data=captured["selection"]
        members=[]
        seen=set()
        for occurrence in data["occurrences"]:
            cell=occurrence["identity"]
            key=(cell["id"],cell["revision"])
            if key not in seen:
                seen.add(key)
                v=record.revision(*key)
                members.append({"id":v.id,"revision":v.number,"code":v.data["code"]})
        rendered=render_passages(captured,heading="## "+section["title"])
        sections.append({**section,"members":members,"selection":data,
                         "selection_digest":captured["selection_digest"]})
        lines.append(rendered["text"].rstrip())
        if not data["result"]["rows"]:
            lines.append("No matching rows.")
        lines.append("")
    text="\n".join(lines).rstrip()+"\n"
    metadata={"id":rev.id,"code":rev.data["code"],"revision":rev.number,"commit":rev.commit,
              "definition":spec,"sections":sections,"utf8_bytes":len(text.encode("utf-8")),
              "text_sha256":sha(text.encode("utf-8"))}
    metadata["selection_digest"]=sha(json.dumps(metadata,sort_keys=True,ensure_ascii=True,
                    separators=(",",":"),allow_nan=False).encode("ascii"))
    return Selection(rev.data["code"],text,(),{},metadata,tuple(spec["renderers"]))


def render_view_text(selection):
    return "view.md", selection.text


def render_text(selection):
    return "context.txt", selection.text


def render_html(selection, presentation):
    # A standalone renderer with no external resources or executable
    # user-supplied templates. Preserve exact context text, escaped.
    if presentation is None:
        raise ValueError("HTML publication needs an explicit presentation configuration")
    binding = presentation.config["publications"].get(selection.code, {})
    return binding.get("html", "index.html"), presentation.render(binding.get("role", "standalone"),
                         title=selection.code, text=selection.text)


_REGISTRY = {"context-text-v1": render_text, "context-html-v1": render_html,
             "view-text-v1": render_view_text, "view-html-v1": render_html,
             "ontology-text-v1": render_view_text, "ontology-html-v1": render_html,
             "row-text-v1": render_view_text, "row-html-v1": render_html}


def available_formats(spec):
    return tuple(FORMATS[key] for key in spec["renderers"])


def default_formats(spec):
    return tuple(FORMATS[key] for key in spec.get("defaults", spec["renderers"]))


def outputs(selection, requested, *, presentation=None):
    from .publication_templates import output_name
    binding = presentation.config["publications"].get(selection.code, {}) if presentation else {}
    out = {}
    for key in selection.renderers:
        if key not in _REGISTRY or FORMATS[key] not in requested:
            continue
        fmt = FORMATS[key]
        name, data = _REGISTRY[key](selection, presentation) if fmt == "html" else _REGISTRY[key](selection)
        name = output_name(binding.get(fmt, name))
        if name in out:
            raise ValueError("conflicting publication output")
        out[name] = data
    return out

