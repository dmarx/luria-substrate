"""Content-verified persistent source contributions for the pinned Luria API.

Disposable cache, separate from the projection transaction. Never unpickle
data or equate mtime/size with content. The source tree must remain unchanged
throughout ingestion. Only the per-document fact loop is duplicated upstream.
"""
from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

from .luria_adapter import Snapshot, project


def dump(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def fingerprint(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def pack(value):
    """Preserve YAML scalar types and mapping order without pickle."""
    t = type(value)
    if t in (str, int, bool, float, type(None)):
        return ["scalar", value]
    if t is datetime or t is date:
        return [t.__name__, value.isoformat()]
    if t is bytes:
        return ["bytes", value.hex()]
    if t in (list, tuple):
        return [t.__name__, [pack(v) for v in value]]
    if t is dict:
        return ["dict", [[pack(k), pack(v)] for k, v in value.items()]]
    raise TypeError(f"unsupported cached YAML type: {t}; use uncached ingestion")


def unpack(item):
    kind, value = item
    if kind == "scalar":
        return value
    if kind == "datetime":
        return datetime.fromisoformat(value)
    if kind == "date":
        return date.fromisoformat(value)
    if kind == "bytes":
        return bytes.fromhex(value)
    if kind == "dict":
        return {unpack(k): unpack(v) for k, v in value}
    if kind in ("list", "tuple"):
        values = [unpack(v) for v in value]
        return values if kind == "list" else tuple(values)
    raise ValueError("unknown cached YAML value")


@dataclass
class IngestStats:
    files_hashed: int = 0
    bytes_hashed: int = 0
    parsed: int = 0
    parse_hits: int = 0
    extracted: int = 0
    contribution_hits: int = 0


def engine_key():
    """Include installed implementation bytes, not only package version."""
    import luria
    import yaml
    package = Path(luria.__file__).parent
    code = [(str(p.relative_to(package)), hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(package.rglob("*.py"))]
    return fingerprint([sys.version, importlib.metadata.version("luria"),
                        yaml.__version__, code,
                        hashlib.sha256(Path(__file__).read_bytes()).hexdigest()])


class SourceCache:
    def __init__(self, filename, root):
        self.root = Path(root).resolve()
        self.engine = engine_key()
        self.db = sqlite3.connect(str(filename))
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS parsed (
                engine TEXT, digest TEXT, meta TEXT, body_start INTEGER,
                declared_number INTEGER,
                PRIMARY KEY(engine, digest)
            ) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS contribution (
                engine TEXT, dependency TEXT, facts TEXT,
                PRIMARY KEY(engine, dependency)
            ) WITHOUT ROWID;
        """)
        self.stats = IngestStats()
        self.sources = {}
        self.documents = {}
        self.numbers = {}

    def source(self, path):
        path = Path(path)
        if path not in self.sources:
            if not path.resolve().is_relative_to(self.root):
                raise ValueError(f"source outside project: {path}")
            raw = path.read_bytes()
            self.stats.files_hashed += 1
            self.stats.bytes_hashed += len(raw)
            self.sources[path] = (
                hashlib.sha256(raw).hexdigest(),
                raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n"),
            )
        return self.sources[path]

    def load(self, path):
        from luria.adr_index import parse_frontmatter
        from luria.config import _NUMBER_RE
        path = Path(path)
        if path not in self.documents:
            key, text = self.source(path)
            hit = self.db.execute(
                "SELECT meta, body_start, declared_number FROM parsed WHERE engine=? AND digest=?",
                (self.engine, key)).fetchone()
            if hit is not None:
                meta, body = unpack(json.loads(hit[0])), text[hit[1]:]
                number = hit[2]
                self.stats.parse_hits += 1
            else:
                meta, body = parse_frontmatter(text)
                # Same lexical number extraction as upstream _declared_number.
                end = text.find("\n---\n", 3) if text.startswith("---\n") else -1
                match = _NUMBER_RE.search(text[4:end+1]) if end != -1 else None
                number = int(match.group(1)) if match else None
                self.stats.parsed += 1
                self.db.execute("INSERT INTO parsed VALUES (?,?,?,?,?)",
                                (self.engine, key, dump(pack(meta)), len(text)-len(body), number))
            self.documents[path] = (meta, body)
            self.numbers[path] = number
        return self.documents[path]

    def read(self, path):
        meta, body = self.load(path)
        return deepcopy(meta), body

    def declared_number(self, path):
        self.load(path)
        return self.numbers[Path(path)]

    def contribution(self, dependency, compute):
        hit = self.db.execute(
            "SELECT facts FROM contribution WHERE engine=? AND dependency=?",
            (self.engine, dependency)).fetchone()
        if hit is not None:
            self.stats.contribution_hits += 1
            return {(name, tuple(row)) for name, row in json.loads(hit[0])}
        facts = compute()
        self.stats.extracted += 1
        self.db.execute("INSERT INTO contribution VALUES (?,?,?)",
                        (self.engine, dependency, dump(sorted(facts, key=repr))))
        return facts


def document_facts(adr, prefix, references, sourced, shared, include_values):
    """Per-owner version of upstream facts.document_facts."""
    from luria.facts import Fact, field_rows, members
    from luria.contract import codes_of
    from luria.vocabulary_source import codes
    if include_values:
        for row in field_rows(adr.code, adr.meta):
            yield Fact("value", row)
    yield Fact("doc", (adr.code, prefix))
    yield Fact("status", (adr.code, adr.status_value))
    for field in shared:
        for member in members(adr.meta.get(field)):
            yield Fact("holds", (adr.code, field, member))
    for field in references:
        for target in codes_of(field, adr.meta.get(field.name)):
            yield Fact("ref_value", (adr.code, field.name, target))
    for v in sourced:
        for target in codes(v, adr.meta.get(v.field)):
            yield Fact("ref_value", (adr.code, v.field, target))


def reset_upstream():
    from luria import adr_index, aliases, config
    config._NUMBER_CACHE.clear()
    config.forget_documents()
    aliases.reset()
    adr_index.forget_documents()


def read_cached(root, filename, *, verify=False):
    """Return Snapshot and counters. Requires a stable, isolated source tree.

    All source bytes are hashed, but only misses are parsed/extracted.
    Alias/vocabulary changes conservatively invalidate contributions.
    Cross-document derivations key on the target's bytes or absence.
    """
    from luria import adr_index, aliases, config, referents
    from luria.contract import for_scheme
    from luria.facts import _invariant_fields, schema_facts
    from luria.pattern_rules import needs_values
    from luria.vocabulary_source import typed
    from .luria_adapter import read_project, ParityError

    root = Path(root).resolve()
    cache = SourceCache(filename, root)
    try:
        reset_upstream()
        # Upstream config is process-global. Scoped hooks are intentional;
        # this experimental adapter must not run concurrently in one process.
        with ExitStack() as stack:
            stack.enter_context(patch.object(adr_index, "read_document", cache.read))
            stack.enter_context(patch.object(aliases, "read_document", cache.read))
            stack.enter_context(patch.object(config, "_declared_number", cache.declared_number))
            cfg = stack.enter_context(config.rooted(root))
            patterns = {name: p.parsed for name, p in cfg.patterns.items()}
            include_values = needs_values(patterns)
            shared = _invariant_fields(cfg)
            schema = project(schema_facts(cfg))
            found = set(schema)
            alias_context = sorted((k, v.code, v.kind) for k, v in aliases.alias_map(cfg).items())
            sourced_context = [
                (prefix, v.field, sorted((k, item.get("code"))
                                         for k, item in v.values_by_name.items()))
                for prefix, scheme in cfg.schemes.items() for v in typed(scheme)
            ]
            config_path = root / "luria.yaml"
            context = fingerprint([
                hashlib.sha256(config_path.read_bytes()).hexdigest()
                if config_path.exists() else None,
                sorted(schema, key=repr), sorted(shared), include_values,
                alias_context, sourced_context,
            ])
            for prefix, scheme in cfg.schemes.items():
                references = [f for f in for_scheme(scheme).fields if f.reference is not None]
                sourced = typed(scheme)
                follows = [d.follow for d in scheme.derived if d.follow is not None]
                for path in [*scheme.documents().values(), *scheme.temp_documents().values()]:
                    source_digest, _ = cache.source(path)
                    dependencies = []
                    if follows:
                        meta, _ = cache.load(path)
                        for follow in follows:
                            code = follow.code(meta)
                            target = referents.path_of(code) if code else None
                            dependencies.append((code, cache.source(target)[0] if target else None))
                    key = fingerprint([context, prefix, str(path.relative_to(root)),
                                       source_digest, dependencies])
                    def compute():
                        adr = adr_index.Adr(path, scheme)
                        return project(document_facts(adr, prefix, references, sourced,
                                                      shared, include_values))
                    found.update(cache.contribution(key, compute))
            snapshot = Snapshot(frozenset(found), patterns)
        if verify:
            reset_upstream()
            expected = read_project(root)
            if snapshot.facts != expected.facts or snapshot.patterns != expected.patterns:
                missing = expected.facts - snapshot.facts
                extra = snapshot.facts - expected.facts
                raise ParityError(f"source cache mismatch: {len(missing)} missing, {len(extra)} extra; "
                                  f"examples {sorted(missing, key=repr)[:3]!r} / "
                                  f"{sorted(extra, key=repr)[:3]!r}")
        cache.db.commit()
        return snapshot, cache.stats
    finally:
        cache.db.close()
        reset_upstream()
