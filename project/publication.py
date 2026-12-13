"""Project-local adapter for the reusable publication machinery.

This module deliberately belongs to the checkout, not the installed kernel.
"""
from pathlib import Path
import json

from luria_substrate.documentation import inspect_all, markdown
from luria_substrate.journal import JournalError
from luria_substrate.publication import publish as deliver, sha, view_manifest
from luria_substrate.publication_templates import Presentation, output_name
from luria_substrate.publication_profiles import select, specification

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "publication.toml"


def context_text(record, documents=None):
    working = record.preview(record.resolve("WORKING-CONTEXT"))
    proposals = record.preview(record.resolve("OPEN-PROPOSALS"))
    lines = [working.text.strip(), "\n--- Governing entry codes ---"]
    for q in working.manifest["queries"].values():
        for oid in q["members"]:
            v = record.get(oid)
            title = record.realize(oid).text.lstrip().splitlines()[0].removeprefix("## ")
            lines.append(f"{v.data['code']}: {title}")
    lines += ["\n--- PROPOSED / DEFERRED (not governing) ---", proposals.text.strip()]
    if documents is None:
        documents = list(inspect_all(record).values())
    if documents:
        lines += ["\n--- DOCUMENTATION (not governing; review status applies) ---"]
        lines += [markdown(d) for d in documents if d.kind == "document"]
    return "\n".join(lines).rstrip() + "\n"


def text_outputs(record):
    docs = list(inspect_all(record).values())
    outputs = {"context.txt": context_text(record, docs)}
    outputs.update({f"document-{d.id}.md": markdown(d) for d in docs})
    return docs, outputs


def configured_pages(record, presentation, outputs):
    """Resolve configured view pages using native specs, never template queries."""
    if presentation is None:
        return (), {}
    settings = presentation.config.get("site", {})
    pages = settings.get("pages", [])
    if type(pages) is not list:
        raise ValueError("site pages must be a list")
    seen = set(outputs) | set(presentation.assets)
    result, metadata = [], {}
    for page in pages:
        required = {"publication", "role", "title", "output", "markdown"}
        optional = {"navigation", "explanation", "explanation_label"}
        if type(page) is not dict or not required <= page.keys() or not page.keys() <= required | optional or any(type(v) is not str or not v.strip() for v in page.values()):
            raise ValueError("invalid configured view page")
        if page["role"] not in presentation.config["templates"]:
            raise ValueError("unmapped configured page template role")
        for key in ("output", "markdown"):
            name = output_name(page[key])
            if name in seen:
                raise ValueError(f"conflicting publication output: {name}")
            seen.add(name)
        oid = record.resolve(page["publication"])
        if oid is None:
            raise JournalError(f"unknown configured publication: {page['publication']}")
        _, spec = specification(record, oid)
        from luria_substrate.publication_profiles import VIEW_RENDERERS, ONTOLOGY_RENDERERS, ROW_RENDERERS
        required_renderers = {"views": VIEW_RENDERERS, "ontology": ONTOLOGY_RENDERERS, "rows": ROW_RENDERERS}.get(spec.get("scope"))
        if required_renderers is None or not set(required_renderers) <= set(spec["renderers"]):
            raise ValueError("configured page requires native view, row or ontology text and HTML renderers")
        s = select(record, oid)
        result.append((page, s))
        metadata[page["output"]] = s.metadata
    return tuple(result), metadata


def record_adapter(journal, txs, rev, definition, requested, *, presentation, stdout, source_ref):
    r = journal.record
    if stdout:
        return context_text(r)
    docs, outputs = text_outputs(r)
    extra = {"profile": {"id": rev.id, "code": rev.data["code"], "revision": rev.number,
                         "commit": rev.commit, "definition": definition,
                         "selection_digest": sha(json.dumps({"id": rev.id, "revision": rev.number,
                             "journal_digest": journal.digest}, sort_keys=True).encode("ascii"))}}
    views = {c: view_manifest(r, c) for c in ("WORKING-CONTEXT", "OPEN-PROPOSALS")}
    configured, metadata = configured_pages(r, presentation, outputs)
    for page, selection in configured:
        outputs[page["markdown"]] = selection.text
        for key, value in selection.views.items():
            if key in views and views[key] != value:
                raise ValueError("conflicting configured view provenance")
            views[key] = value
    extra["configured_views"] = metadata
    renderer, scope = "native-text-v1", "project-text-views"
    if "html" in requested:
        if presentation is None:
            raise ValueError("site publication needs a presentation configuration")
        from .site import render_site
        outputs, site = render_site(journal, txs, docs, outputs, configured,
                                    source_ref=source_ref, presentation=presentation)
        extra.update(site)
        renderer = "project-html-v3"
    binary = [f for f in requested if f in ("arrow", "parquet")]
    if binary:
        from luria_substrate.columnar import render_columnar
        encoded, columnar = render_columnar(journal, txs, docs, binary)
        if set(encoded) & outputs.keys():
            raise ValueError("conflicting columnar publication output")
        outputs.update(encoded)
        extra.update(columnar)
        renderer = "native-columnar-v1" if "html" not in requested else "native-mixed-v1"
        scope = "full-logical-history-and-current-views"
    return docs, outputs, views, extra, renderer, scope


def publish(directory, code, *, formats=None, destination=None, stdout=False,
            source_ref="main", config=None, overrides=(), presentation=None):
    from luria_substrate.project_record import check
    if presentation is not None and (config is not None or overrides):
        raise ValueError("choose a presentation snapshot or a config with overrides")
    if presentation is None:
        presentation = Presentation.load(config or DEFAULT_CONFIG, overrides=overrides)
    return deliver(directory, code, formats=formats, destination=destination, stdout=stdout,
                   source_ref=source_ref, presentation=presentation, validate=check,
                   record_adapter=record_adapter)


def publish_site(directory, destination, **kwargs):
    return publish(directory, "PUB-RECORD", formats=["html"], destination=destination, **kwargs)["entry_count"]


def publish_text(directory, destination, **kwargs):
    return publish(directory, "PUB-RECORD", formats=["text"], destination=destination, **kwargs)
