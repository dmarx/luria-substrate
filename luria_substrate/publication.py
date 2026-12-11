"""Common publication source, text selection and deterministic artifact bundle.

An export is a projection, not a new authority. Recovery checkpoints retain
their stronger, distinct interchange contract.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
import re
from pathlib import Path
import tempfile

from .documentation import inspect_all, markdown
from .journal import Journal, JournalError, entries


@dataclass(frozen=True)
class PublicationSpec:
    """Trusted versioned selection and fidelity, not executable record data."""
    renderer: str
    scope: str
    fidelity: str = "derived-read-only"
    version: int = 1

    def data(self):
        return {"version": self.version, "renderer": self.renderer,
                "scope": self.scope, "fidelity": self.fidelity}


def output_bytes(content):
    if isinstance(content, str):
        return content.encode("utf-8")
    if isinstance(content, bytes):
        return content
    raise TypeError("publication output must be text or bytes")


def output_name(name):
    if not isinstance(name, str) or Path(name).name != name or name in (".", "..", "") or "\\" in name:
        raise ValueError("publication outputs must be flat safe names")
    return name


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


def manifest(journal, *, source_ref, renderer, outputs, documents, views, assets=None, spec=None, extra=None):
    if source_ref != "main" and not re.fullmatch(r"[0-9a-f]{40}", source_ref):
        raise ValueError("source ref must be a full Git SHA or main")
    spec = spec or PublicationSpec(renderer, "project-text-views")
    if spec.renderer != renderer:
        raise ValueError("renderer/specification mismatch")
    result = {"format": 1, "head": journal.record.head, "journal_digest": journal.digest,
            "source_ref": source_ref, "renderer": renderer, "fidelity": spec.fidelity,
            "specification": spec.data(),
            "views": views, "documents": [d.metadata() for d in documents],
            "assets": assets or {},
            "outputs": {name: {"sha256": sha(output_bytes(content)),
                               "bytes": len(output_bytes(content))}
                        for name, content in sorted(outputs.items())}}
    if extra:
        if result.keys() & extra.keys():
            raise ValueError("manifest extension shadows common fields")
        result.update(extra)
    return result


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
            (candidate / output_name(name)).write_bytes(output_bytes(content))
        verify_bundle(candidate)
        if [x.digest for x in entries(directory)] != [x.digest for x in txs]:
            raise JournalError("journal changed during publication")
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        os.rename(candidate, dest)


def verify_bundle(directory):
    """Verify exact file set and checksums; not authentication or recovery."""
    directory = Path(directory)
    manifest_path = directory / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("missing regular manifest")
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError("duplicate manifest key")
            out[key] = value
        return out
    m = json.loads(manifest_path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if m.get("format") != 1 or not isinstance(m.get("outputs"), dict):
        raise ValueError("unknown publication manifest")
    if "manifest.json" in m["outputs"]:
        raise ValueError("manifest cannot hash itself")
    if {p.name for p in directory.iterdir()} != set(m["outputs"]) | {"manifest.json"}:
        raise ValueError("publication file set mismatch")
    for name, meta in m["outputs"].items():
        path = directory / output_name(name)
        if not path.is_file() or path.is_symlink():
            raise ValueError("publication output is not a regular file")
        raw = path.read_bytes()
        if meta != {"sha256": sha(raw), "bytes": len(raw)}:
            raise ValueError(f"publication digest mismatch: {name}")
    return m


def publish_text(directory, destination, *, source_ref="main"):
    from .project_record import check
    with source(directory, validate=check) as (journal, txs):
        docs, outputs = text_outputs(journal.record)
        views = {code: view_manifest(journal.record, code) for code in ("WORKING-CONTEXT", "OPEN-PROPOSALS")}
        m = manifest(journal, source_ref=source_ref, renderer="native-text-v1",
                     outputs=outputs, documents=docs, views=views)
        outputs["manifest.json"] = json.dumps(m, sort_keys=True, indent=2) + "\n"
        publish_files(directory, txs, destination, outputs)
