"""Transactional, keyed incremental maintenance. Experimental, not a Luria replacement."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
import os
import hashlib
import json
import re
from datetime import datetime
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from .value_pool import ValuePool, SCALAR_SCHEMA
from .read_cache import WeightedLRU

Scalar = str | int
Row = tuple[Scalar, ...]
Fact = tuple[str, Row]
Key = tuple[str, Row]


def valid_recorded_at(value):
    try:
        return (type(value) is str
                and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", value) is not None
                and datetime.fromisoformat(value[:-1] + "+00:00").utcoffset().total_seconds() == 0)
    except (ValueError, TypeError, AttributeError):
        return False

# The optional, revision-keyed table leaves the five-column semantic commit
# log intact for legacy readers and packed-history experiments.
COMMIT_TIME_SCHEMA = """
CREATE TABLE IF NOT EXISTS commit_time (
    revision INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL
)
"""


def commit_times(db):
    """Read the recorded times without writing to a legacy database."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commit_time'").fetchone():
        return []
    return list(db.execute("SELECT revision,recorded_at FROM commit_time ORDER BY revision"))


def encode(row: Row) -> str:
    if not isinstance(row, tuple) or any(type(x) not in (str, int) for x in row):
        raise TypeError("rows and keys must be tuples of strings or integers")
    return json.dumps(row, ensure_ascii=True, separators=(",", ":"))


def decode(value: str) -> Row:
    return tuple(json.loads(value))


@dataclass(frozen=True)
class Collection:
    name: str
    arity: int


@dataclass(frozen=True)
class AccessPath:
    name: str
    collection: str
    columns: tuple[int, ...]


@dataclass(frozen=True)
class Domain:
    path: str
    key: Row
    columns: tuple[int, ...]


@dataclass(frozen=True)
class Operator:
    name: str
    output: str
    reads: tuple[str, ...]
    evaluate: Callable[[Row, Reader], Iterable[Row]]
    domain: Domain | None = None
    version: str = "1"


@dataclass(frozen=True)
class OperatorStats:
    evaluated: int
    removed: int
    inserted: int
    retracted: int


@dataclass(frozen=True)
class TraceEvent:
    """Logical maintenance event, not epistemic justification."""
    operator: str
    kind: str
    partition: Row | None = None
    access: Key | None = None
    row: Row | None = None


@dataclass(frozen=True)
class MaintenanceTrace:
    events: tuple[TraceEvent, ...]
    omitted: int


class _Trace:
    def __init__(self, limit: int):
        self.limit = limit
        self.events: list[TraceEvent] = []
        self.omitted = 0

    def emit(self, operator: str, kind: str, **fields):
        if len(self.events) < self.limit:
            self.events.append(TraceEvent(operator, kind, **fields))
        else:
            self.omitted += 1

    def freeze(self) -> MaintenanceTrace:
        return MaintenanceTrace(tuple(self.events), self.omitted)


@dataclass(frozen=True)
class Commit:
    revision: int
    base_inserted: int
    base_retracted: int
    operators: dict[str, OperatorStats]
    trace: MaintenanceTrace | None = None


class StaleHead(RuntimeError):
    pass


class IncompatiblePlan(RuntimeError):
    pass


class Reader:
    """Transaction-local tracked reads, including empty results."""

    def __init__(self, store: Store, allowed: tuple[str, ...]):
        self._store = store
        self._allowed = frozenset(allowed)
        self.dependencies: set[Key] = set()

    def lookup(self, path: str, key: Row = ()) -> frozenset[Row]:
        if path not in self._allowed:
            raise ValueError(f"undeclared access path: {path}")
        result = self._store.lookup(path, key)
        self.dependencies.add((path, key))
        return result


SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata (
    name TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS commits (
    revision INTEGER PRIMARY KEY,
    actor TEXT NOT NULL, reason TEXT NOT NULL,
    added TEXT NOT NULL, removed TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact (
    collection TEXT NOT NULL, row TEXT NOT NULL,
    PRIMARY KEY(collection, row)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS access_entry (
    path TEXT NOT NULL, key TEXT NOT NULL, row TEXT NOT NULL,
    PRIMARY KEY(path, key, row)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS partition (
    op TEXT NOT NULL, key TEXT NOT NULL,
    PRIMARY KEY(op, key)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dependency (
    op TEXT NOT NULL, partition_key TEXT NOT NULL,
    path TEXT NOT NULL, read_key TEXT NOT NULL,
    PRIMARY KEY(op, partition_key, path, read_key),
    FOREIGN KEY(op, partition_key) REFERENCES partition(op, key)
        ON DELETE CASCADE
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS dependency_reverse
    ON dependency(op, path, read_key, partition_key);
CREATE TABLE IF NOT EXISTS contribution (
    op TEXT NOT NULL, partition_key TEXT NOT NULL, row TEXT NOT NULL,
    PRIMARY KEY(op, partition_key, row),
    FOREIGN KEY(op, partition_key) REFERENCES partition(op, key)
        ON DELETE CASCADE
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS contribution_support
    ON contribution(op, row);
"""


# A separate physical version; old readers see a deliberately incompatible
# plan marker rather than silently interpreting integer handles as JSON.
COMPACT_MARKER = "compact-rows-v1"
INTERNED_MARKER = "interned-values-v1"
FORMATS = ("json", "compact", "interned")
MARKERS = {"compact": COMPACT_MARKER, "interned": INTERNED_MARKER}
COMPACT_SCHEMA = (SCHEMA.replace("collection TEXT", "collection INTEGER")
                  .replace("row TEXT", "row INTEGER")
                  .replace("path TEXT", "path INTEGER")
                  .replace("key TEXT", "key INTEGER")
                  .replace("op TEXT", "op INTEGER")
                  .replace("collection INTEGER NOT NULL", "collection INTEGER NOT NULL REFERENCES symbol_pool(id)")
                  .replace("path INTEGER NOT NULL", "path INTEGER NOT NULL REFERENCES symbol_pool(id)")
                  .replace("op INTEGER NOT NULL", "op INTEGER NOT NULL REFERENCES symbol_pool(id)")
                  .replace("row INTEGER NOT NULL", "row INTEGER NOT NULL REFERENCES tuple_pool(id)")
                  .replace("key INTEGER NOT NULL", "key INTEGER NOT NULL REFERENCES tuple_pool(id)")) + """
CREATE TABLE IF NOT EXISTS tuple_pool (
    id INTEGER PRIMARY KEY, digest BLOB NOT NULL, data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tuple_digest ON tuple_pool(digest);
CREATE TABLE IF NOT EXISTS symbol_pool (
    id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL
);
"""


INTERNED_SCHEMA = COMPACT_SCHEMA.replace(
    "id INTEGER PRIMARY KEY, digest BLOB NOT NULL, data TEXT NOT NULL",
    "id INTEGER PRIMARY KEY, data BLOB UNIQUE NOT NULL"
).replace("CREATE INDEX IF NOT EXISTS tuple_digest ON tuple_pool(digest);", "") + SCALAR_SCHEMA


def tuple_digest(raw: str) -> bytes:
    return hashlib.sha256(raw.encode("ascii")).digest()


def physical_manifest(db):
    """Return (physical format, logical manifest), rejecting unknown formats."""
    meta = dict(db.execute("SELECT name,value FROM metadata"))
    storage = meta.get("physical_format", "json")
    if storage == "json":
        if meta.get("plan") in MARKERS.values() or "logical_plan" in meta:
            raise IncompatiblePlan("inconsistent physical metadata")
        return storage, meta.get("plan")
    if storage in MARKERS and meta.get("plan") == MARKERS[storage] and "logical_plan" in meta:
        return storage, meta["logical_plan"]
    raise IncompatiblePlan("unknown or inconsistent physical format")


class Store:
    """A single-writer database with atomic base and maintained state.

    Operators must be pure, deterministic, versioned, and supplied in
    dependency order. Recursive groups are not supported by this scheduler.
    """

    def __init__(self, filename: str | Path, collections: Iterable[Collection],
                 paths: Iterable[AccessPath], operators: Iterable[Operator], *,
                 storage: str = "json", dependency_difference: bool = False):
        if type(dependency_difference) is not bool:
            raise ValueError("dependency_difference must be boolean")
        # Experimental maintenance strategy, not a logical plan or format.
        self._dependency_difference = dependency_difference
        if storage not in FORMATS:
            raise ValueError("unknown storage format")
        self.storage = storage
        self._token_cache = None
        self._optimize = storage == "interned" and os.environ.get("LURIA_INTERNED_CACHE") != "0"
        self._read_depth = 0
        self._read_epoch = None
        self._read_tokens = WeightedLRU(4 << 20) if self._optimize else None
        self._read_decoded = WeightedLRU(8 << 20) if self._optimize else None
        self._fast_tokens = None
        collections, paths, operators = tuple(collections), tuple(paths), tuple(operators)
        self.collections = {c.name: c for c in collections}
        self.paths = {p.name: p for p in paths}
        self.operators = operators
        if len(self.collections) != len(collections) or len(self.paths) != len(paths):
            raise ValueError("duplicate collection or access path")
        if len({o.name for o in operators}) != len(operators):
            raise ValueError("duplicate operator")
        if any(c.arity < 1 for c in collections):
            raise ValueError("collections must have positive arity")
        self.outputs = {o.output for o in operators}
        if len(self.outputs) != len(operators) or not self.outputs <= self.collections.keys():
            raise ValueError("each derived collection needs exactly one producer")
        self.by_collection = {name: [] for name in self.collections}
        for p in paths:
            arity = self.collections[p.collection].arity
            if any(i < 0 or i >= arity for i in p.columns):
                raise ValueError(f"invalid index columns: {p.name}")
            self.by_collection[p.collection].append(p)
        available = self.collections.keys() - self.outputs
        for o in operators:
            inputs = set(o.reads)
            if o.domain:
                d = o.domain
                inputs.add(d.path)
                path = self.paths[d.path]
                encode(d.key)
                if len(d.key) != len(path.columns):
                    raise ValueError("domain key arity mismatch")
                if any(i < 0 or i >= self.collections[path.collection].arity for i in d.columns):
                    raise ValueError("domain projection out of bounds")
            if any(self.paths[p].collection not in available for p in inputs):
                raise ValueError(f"operator not in dependency order: {o.name}")
            available.add(o.output)
        manifest = json.dumps({
            "format": 1,
            "collections": [(c.name, c.arity) for c in collections],
            "paths": [(p.name, p.collection, p.columns) for p in paths],
            "operators": [
                (o.name, o.output, o.reads, o.version,
                 (o.domain.path, o.domain.key, o.domain.columns) if o.domain else None)
                for o in operators
            ],
        }, separators=(",", ":"), ensure_ascii=True)
        self.db = sqlite3.connect(str(filename), isolation_level=None)
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("BEGIN IMMEDIATE")
            # Check format before creating any data structures. All schema
            # creation and metadata publication occur under the write lease.
            exists = self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='metadata'").fetchone()
            previous = None
            if exists:
                actual_storage, previous = physical_manifest(self.db)
                if previous is not None and actual_storage != storage:
                    raise IncompatiblePlan("physical format differs; use explicit storage or migrate")
                if previous is not None and previous != manifest:
                    raise IncompatiblePlan("plan changed; rebuild into a new database")
            if previous is None:
                for statement in ({"json": SCHEMA, "compact": COMPACT_SCHEMA, "interned": INTERNED_SCHEMA}[storage]).split(";"):
                    if statement.strip():
                        self.db.execute(statement)
                if storage != "json":
                    self.db.executemany("INSERT INTO metadata VALUES (?,?)", (
                        ("plan", MARKERS[storage]), ("physical_format", storage),
                        ("logical_plan", manifest)))
                    names = sorted(set(self.collections) | set(self.paths) | {o.name for o in operators})
                    self.db.executemany("INSERT INTO symbol_pool VALUES (?,?)", enumerate(names, 1))
                else:
                    self.db.execute("INSERT INTO metadata VALUES ('plan', ?)", (manifest,))
            self.db.execute(COMMIT_TIME_SCHEMA)
            self.logical_manifest = manifest
            self._symbols = (dict(self.db.execute("SELECT name,id FROM symbol_pool"))
                             if storage != "json" else {})
            if storage != "json" and set(self._symbols) != (
                    set(self.collections) | set(self.paths) | {o.name for o in operators}):
                raise IncompatiblePlan("physical symbol dictionary differs")
            self._values = ValuePool(self.db, optimize=self._optimize) if storage == "interned" else None
            self.db.commit()
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def head(self) -> int:
        return self.db.execute("SELECT coalesce(max(revision),0) FROM commits").fetchone()[0]

    def _symbol(self, name):
        return self._symbols[name] if self.storage != "json" else name

    @contextmanager
    def read_scope(self):
        """Cache only immutable positive handles and decoded physical tuples.

        An outer autocommit scope may span a Record.snapshot. A caller-owned
        SQL transaction never uses or populates the committed cache. The
        native snapshot contract prohibits writes inside a read scope.
        """
        if not self._optimize or self._read_depth or self.db.in_transaction:
            yield
            return
        epoch = (self.db.total_changes, self.db.execute("PRAGMA data_version").fetchone()[0])
        if epoch != self._read_epoch:
            self._read_tokens.clear()
            self._read_decoded.clear()
            self._read_epoch = epoch
        self._read_depth = 1
        self._fast_tokens = self._read_tokens
        self._values.decoded_cache = self._read_decoded
        self._values.scalar_cache = None
        try:
            yield
        finally:
            self._fast_tokens = None
            self._values.decoded_cache = None
            self._read_depth = 0

    def _token(self, row, *, create=False):
        if self._optimize:
            # Preserve the existing row type contract before Python equality
            # can alias bool and int. Scalar encoding handles surrogate pairs.
            if not isinstance(row, tuple) or any(type(x) not in (str, int) for x in row):
                raise TypeError("rows and keys must be tuples of strings or integers")
            cache = self._fast_tokens
            if cache is not None:
                found = cache.get(row)
                if found is not None:
                    return found
            token = self._values.token(row, create)
            if cache is not None and token is not None:
                cache.put(row, token)
            return token
        raw = encode(row)
        if self.storage == "json":
            return raw
        cache = self._token_cache if len(raw) <= 1024 else None
        if cache is not None and raw in cache:
            cache.move_to_end(raw)
            return cache[raw]
        def remember(value):
            if cache is not None:
                cache[raw] = value
                if len(cache) > 4096:
                    cache.popitem(last=False)
            return value
        if self._values is not None:
            token = self._values.token(row, create)
            return remember(token) if token is not None else None
        digest = tuple_digest(raw)
        # Hash collisions are allowed. Only exact canonical bytes are
        # equal; no physical ID or hash participates in logical identity.
        for i, data in self.db.execute("SELECT id,data FROM tuple_pool WHERE digest=?", (digest,)):
            if data == raw:
                return remember(i)
        if not create:
            return None
        if not self.db.in_transaction:
            raise RuntimeError("tuple allocation requires a write transaction")
        return remember(self.db.execute("INSERT INTO tuple_pool(digest,data) VALUES (?,?)",
                                        (digest, raw)).lastrowid)

    def _decode_token(self, token):
        if self.storage == "json":
            return decode(token)
        row = self.db.execute("SELECT data FROM tuple_pool WHERE id=?", (token,)).fetchone()
        if row is None:
            raise RuntimeError("missing physical tuple")
        return self._decode_data(row[0])

    def _decode_data(self, raw):
        return self._values.decode(raw) if self._values is not None else decode(raw)

    def _decode_rows(self, cursor):
        data = (row[0] for row in cursor)
        if self._values is not None:
            return frozenset(self._values.decode_many(data))
        return frozenset(decode(raw) for raw in data)

    def facts(self, collection: str) -> frozenset[Row]:
        with self.read_scope():
            return self._facts(collection)

    def _facts(self, collection: str) -> frozenset[Row]:
        if collection not in self.collections:
            raise KeyError(collection)
        sql = ("SELECT p.data FROM fact f JOIN tuple_pool p ON f.row=p.id WHERE f.collection=?"
               if self.storage != "json" else "SELECT row FROM fact WHERE collection=?")
        return self._decode_rows(self.db.execute(sql, (self._symbol(collection),)))

    def lookup(self, path: str, key: Row = ()) -> frozenset[Row]:
        with self.read_scope():
            return self._lookup(path, key)

    def _lookup(self, path: str, key: Row = ()) -> frozenset[Row]:
        p = self.paths[path]
        if len(key) != len(p.columns):
            raise ValueError("access key arity mismatch")
        token = self._token(key)
        if token is None:
            return frozenset()
        sql = ("SELECT p.data FROM access_entry a JOIN tuple_pool p ON a.row=p.id WHERE a.path=? AND a.key=?"
               if self.storage != "json" else "SELECT row FROM access_entry WHERE path=? AND key=?")
        return self._decode_rows(self.db.execute(sql, (self._symbol(path), token)))

    def _validate_row(self, collection: str, row: Row):
        encode(row)
        if len(row) != self.collections[collection].arity:
            raise ValueError(f"wrong row arity for {collection}: {row}")

    def _contains(self, collection: str, row: Row) -> bool:
        return self.db.execute(
            "SELECT 1 FROM fact WHERE collection=? AND row=?", (self._symbol(collection), self._token(row))
        ).fetchone() is not None

    def _change(self, collection: str, row: Row, insert: bool, changed: set[Key]) -> bool:
        if self._contains(collection, row) == insert:
            return False
        raw = self._token(row, create=insert)
        symbol = self._symbol(collection)
        if insert:
            self.db.execute("INSERT INTO fact VALUES (?,?)", (symbol, raw))
        else:
            self.db.execute("DELETE FROM fact WHERE collection=? AND row=?", (symbol, raw))
        for path in self.by_collection[collection]:
            key = tuple(row[i] for i in path.columns)
            params = (self._symbol(path.name), self._token(key, create=insert), raw)
            if insert:
                self.db.execute("INSERT INTO access_entry VALUES (?,?,?)", params)
            else:
                self.db.execute("DELETE FROM access_entry WHERE path=? AND key=? AND row=?", params)
            changed.add((path.name, key))
        return True

    def _partition_keys(self, op: Operator) -> set[str | int]:
        return {r[0] for r in self.db.execute("SELECT key FROM partition WHERE op=?", (self._symbol(op.name),))}

    def supporting_partitions(self, operator: str, row: Row) -> tuple[Row, ...]:
        """Current contribution owners; use a snapshot for multi-call consistency."""
        op = next((o for o in self.operators if o.name == operator), None)
        if op is None:
            raise ValueError(f"unknown operator: {operator}")
        self._validate_row(op.output, row)
        with self.read_scope():
            token = self._token(row)
            if token is None:
                return ()
            return tuple(sorted((self._decode_token(r[0]) for r in self.db.execute(
                "SELECT partition_key FROM contribution WHERE op=? AND row=?",
                (self._symbol(operator), token)
            )), key=encode))

    def _maintain(self, op: Operator, changed: set[Key], initial: bool,
                  trace: _Trace | None = None) -> OperatorStats:
        db = self.db
        symbol = self._symbol(op.name)
        dirty: set[str | int] = set()
        removed: set[str | int] = set()
        if initial or op.domain is None or (op.domain.path, op.domain.key) in changed:
            old_keys = self._partition_keys(op)
            if op.domain is None:
                new_keys = {self._token((), create=True)}
            else:
                d = op.domain
                new_keys = {
                    self._token(tuple(row[i] for i in d.columns), create=True)
                    for row in self.lookup(d.path, d.key)
                }
            dirty.update(new_keys - old_keys)
            removed = old_keys - new_keys
            if trace is not None:
                for kind, tokens in (("created", new_keys - old_keys), ("retired", removed)):
                    for token in sorted(tokens, key=lambda t: encode(self._decode_token(t))):
                        trace.emit(op.name, kind, partition=self._decode_token(token),
                                   access=(op.domain.path, op.domain.key) if op.domain else None)
        if not initial:
            keys = (sorted(changed, key=lambda k: (k[0], encode(k[1])))
                    if trace is not None else changed)
            for path, key in keys:
                if path in op.reads:
                    matches = (r[0] for r in db.execute(
                        "SELECT partition_key FROM dependency WHERE op=? AND path=? AND read_key=?",
                        (symbol, self._symbol(path), self._token(key))
                    ))
                    if trace is None:
                        dirty.update(matches)
                    else:
                        partitions = sorted(matches, key=lambda t: encode(self._decode_token(t)))
                        dirty.update(partitions)
                        for token in partitions:
                            if token not in removed:
                                trace.emit(op.name, "invalidated", partition=self._decode_token(token),
                                           access=(path, key))
        dirty -= removed
        touched: set[Row] = set()
        ordered = (sorted(removed | dirty, key=lambda t: encode(self._decode_token(t)))
                   if trace is not None else sorted(removed | dirty))
        for key in ordered:
            old = {self._decode_token(r[0]) for r in db.execute(
                "SELECT row FROM contribution WHERE op=? AND partition_key=?", (symbol, key)
            )}
            if key in removed:
                db.execute("DELETE FROM partition WHERE op=? AND key=?", (symbol, key))
                touched.update(old)
                if trace is not None:
                    for row in sorted(old, key=encode):
                        trace.emit(op.name, "contribution_retracted",
                                   partition=self._decode_token(key), row=row)
                continue
            if trace is not None:
                trace.emit(op.name, "evaluated", partition=self._decode_token(key))
            reader = Reader(self, op.reads)
            new = set(op.evaluate(self._decode_token(key), reader))
            for row in new:
                self._validate_row(op.output, row)
            db.execute("INSERT OR IGNORE INTO partition VALUES (?,?)", (symbol, key))
            if self._dependency_difference:
                # Compare physical keys within this write transaction. Tokens
                # are canonical and collision-safe in every supported format.
                previous = set(db.execute(
                    "SELECT path,read_key FROM dependency WHERE op=? AND partition_key=?",
                    (symbol, key)))
                current = {(self._symbol(path), self._token(read_key, create=True))
                           for path, read_key in reader.dependencies}
                db.executemany(
                    "DELETE FROM dependency WHERE op=? AND partition_key=? AND path=? AND read_key=?",
                    [(symbol, key, path, read_key) for path, read_key in previous - current])
                db.executemany("INSERT INTO dependency VALUES (?,?,?,?)",
                               [(symbol, key, path, read_key) for path, read_key in current - previous])
            else:
                db.execute("DELETE FROM dependency WHERE op=? AND partition_key=?", (symbol, key))
                db.executemany("INSERT INTO dependency VALUES (?,?,?,?)", [
                    (symbol, key, self._symbol(path), self._token(read_key, create=True))
                    for path, read_key in reader.dependencies
                ])
            db.executemany("DELETE FROM contribution WHERE op=? AND partition_key=? AND row=?", [
                (symbol, key, self._token(row)) for row in old - new
            ])
            db.executemany("INSERT INTO contribution VALUES (?,?,?)", [
                (symbol, key, self._token(row, create=True)) for row in new - old
            ])
            if trace is not None:
                for kind, rows in (("contribution_retracted", old - new),
                                   ("contribution_inserted", new - old)):
                    for row in sorted(rows, key=encode):
                        trace.emit(op.name, kind, partition=self._decode_token(key), row=row)
            touched.update(old ^ new)
        # Publish only net set changes after ALL partitions have been updated.
        inserted = retracted = 0
        for row in sorted(touched, key=encode):
            supported = db.execute(
                "SELECT 1 FROM contribution WHERE op=? AND row=? LIMIT 1",
                (symbol, self._token(row))
            ).fetchone() is not None
            if self._change(op.output, row, supported, changed):
                if supported:
                    inserted += 1
                else:
                    retracted += 1
                if trace is not None:
                    trace.emit(op.name, "output_inserted" if supported else "output_retracted", row=row)
            elif trace is not None:
                trace.emit(op.name, "output_retained" if supported else "output_absent", row=row)
        return OperatorStats(len(dirty), len(removed), inserted, retracted)

    def apply(self, *, added: Iterable[Fact] = (), removed: Iterable[Fact] = (),
              actor: str, reason: str, expected_head: int | None = None,
              validate: Callable[[Store], None] | None = None,
              trace_limit: int = 0, recorded_at: str | None = None) -> Commit:
        """Apply a batch atomically; validation may raise to reject the whole batch.

        Duplicate insertions and absent removals are no-ops. A fact may not
        appear in both sets. Only base collections can be mutated directly.
        The commit log records resolved base changes, not derived facts.
        A positive trace_limit returns at most that many logical events after
        commit, with an omitted-event count. Zero disables tracing. Traces
        are ephemeral diagnostics and do not enter the authoritative log.
        """
        if recorded_at is not None and not valid_recorded_at(recorded_at):
            raise ValueError("recorded_at must be a UTC timestamp with at most microsecond precision")
        if type(trace_limit) is not int or trace_limit < 0:
            raise ValueError("trace_limit must be a nonnegative integer")
        trace = _Trace(trace_limit) if trace_limit else None
        added, removed = set(added), set(removed)
        if added & removed:
            raise ValueError("same fact added and removed")
        for collection, row in added | removed:
            self._validate_row(collection, row)
            if collection in self.outputs:
                raise ValueError("cannot author derived facts")
        if self._read_depth:
            raise RuntimeError("cannot write inside a read scope")
        self.db.execute("BEGIN IMMEDIATE")
        if self._optimize:
            self._fast_tokens = WeightedLRU(4 << 20)
        self._token_cache = OrderedDict() if self.storage != "json" else None
        if self._values is not None:
            self._values.begin()
        try:
            parent = self.head
            if expected_head is not None and expected_head != parent:
                raise StaleHead(f"expected {expected_head}, found {parent}")
            changed: set[Key] = set()
            actual_add, actual_remove = [], []
            for collection, row in sorted(removed, key=lambda f: (f[0], encode(f[1]))):
                if self._change(collection, row, False, changed):
                    actual_remove.append((collection, row))
            for collection, row in sorted(added, key=lambda f: (f[0], encode(f[1]))):
                if self._change(collection, row, True, changed):
                    actual_add.append((collection, row))
            stats = {op.name: self._maintain(op, changed, parent == 0, trace) for op in self.operators}
            revision = parent + 1
            self.db.execute("INSERT INTO commits VALUES (?,?,?,?,?)", (
                revision, actor, reason, json.dumps(actual_add), json.dumps(actual_remove)
            ))
            if recorded_at is not None:
                self.db.execute("INSERT INTO commit_time VALUES (?,?)", (revision, recorded_at))
            if validate is not None:
                validate(self)
            self.db.commit()
            return Commit(revision, len(actual_add), len(actual_remove), stats,
                          trace.freeze() if trace is not None else None)
        except BaseException:
            self.db.rollback()
            raise
        finally:
            self._token_cache = None
            self._fast_tokens = None
            if self._values is not None:
                self._values.end()

    def base_at(self, revision: int) -> frozenset[Fact]:
        """Reconstruct authoritative base tuples by replay (linear history)."""
        if not 0 <= revision <= self.head:
            raise ValueError("unknown revision")
        state: set[Fact] = set()
        for added, removed in self.db.execute(
            "SELECT added, removed FROM commits WHERE revision<=? ORDER BY revision", (revision,)
        ):
            state.difference_update((c, tuple(r)) for c, r in json.loads(removed))
            state.update((c, tuple(r)) for c, r in json.loads(added))
        return frozenset(state)
