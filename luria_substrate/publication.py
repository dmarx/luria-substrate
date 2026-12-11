"""Common publication source, text selection and deterministic artifact bundle.

An export is a projection, not a new authority. Recovery checkpoints retain
their stronger, distinct interchange contract.
"""
from contextlib import contextmanager
import hashlib
import json
import os
import re
from pathlib import Path
import tempfile

from .documentation import document_ids, inspect, markdown
from .journal import Journal, JournalError, entries


def sha(data):
    return hashlib.sha256(data).hexdigest()


@contextmanager
def source(directory, *, validate):
    directory = Path(directory)
    txs = entries(directory)
    with Journal(directory, validate=validate) as journal:
        if not txs or journal.record.head != len(txs) or journal.digest != txs[-1].digest:
            raise JournalError("empty or changing publication source")
        yield journal, txs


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
        documents = [inspect(record, oid) for oid in document_ids(record)]
    if documents:
        lines += ["\n--- DOCUMENTATION (not governing; review status applies) ---"]
        lines += [markdown(d) for d in documents]
    return "\n".join(lines).rstrip() + "\n"


def text_outputs(record):
    docs = [inspect(record, oid) for oid in document_ids(record)]
    outputs = {"context.txt": context_text(record, docs)}
    outputs.update({f"document-{d.id}.md": markdown(d) for d in docs})
    return docs, outputs


def manifest(journal, *, source_ref, renderer, outputs, documents, views, assets=None):
    if source_ref != "main" and not re.fullmatch(r"[0-9a-f]{40}", source_ref):
        raise ValueError("source ref must be a full Git SHA or main")
    return {"format": 1, "head": journal.record.head, "journal_digest": journal.digest,
            "source_ref": source_ref, "renderer": renderer, "fidelity": "derived-read-only",
            "views": views, "documents": [d.metadata() for d in documents],
            "assets": assets or {},
            "outputs": {name: {"sha256": sha(content.encode("utf-8")),
                               "bytes": len(content.encode("utf-8"))}
                        for name, content in sorted(outputs.items())}}


def view_manifest(record, code):
    p = record.preview(record.resolve(code))
    return {"status": p.status, "digest": p.digest,
            "manifest": p.manifest if p.status == "ok" else p.data}


def publish_files(directory, txs, destination, outputs):
    """Publish a complete derived bundle to a fresh directory."""
    dest = Path(destination)
    directory = Path(directory)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    if dest.resolve().is_relative_to(directory.resolve()):
        raise ValueError("publication must be outside the journal")
    if [x.digest for x in entries(directory)] != [x.digest for x in txs]:
        raise JournalError("journal changed during publication")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".publication-", dir=dest.parent) as tmp:
        candidate = Path(tmp) / "bundle"
        candidate.mkdir()
        for name, content in sorted(outputs.items()):
            if Path(name).name != name or name in (".", ".."):
                raise ValueError("publication outputs must be flat safe names")
            (candidate / name).write_text(content, encoding="utf-8", newline="\n")
        if [x.digest for x in entries(directory)] != [x.digest for x in txs]:
            raise JournalError("journal changed during publication")
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        os.rename(candidate, dest)


def publish_text(directory, destination, *, source_ref="main"):
    from .project_record import check
    with source(directory, validate=check) as (journal, txs):
        docs, outputs = text_outputs(journal.record)
        views = {code: view_manifest(journal.record, code) for code in ("WORKING-CONTEXT", "OPEN-PROPOSALS")}
        m = manifest(journal, source_ref=source_ref, renderer="native-text-v1",
                     outputs=outputs, documents=docs, views=views)
        outputs["manifest.json"] = json.dumps(m, sort_keys=True, indent=2) + "\n"
        publish_files(directory, txs, destination, outputs)
