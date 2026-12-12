"""Native knowledge objects over the transactional incremental kernel.

The authoritative base is identity, immutable revisions, head pointers and
semantic events. All current query collections are derived. The public
mutation boundary is Record.transaction(), not Store.apply().
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Callable
from uuid import UUID, uuid4

from .kernel import AccessPath, Collection, Commit, Domain, Operator, Row, StaleHead, Store

KINDS = frozenset(("entity", "type", "field", "term", "predicate", "relation"))
EDITABLE = frozenset(("code", "type_id", "standing", "properties", "relation"))


class InvalidMutation(ValueError):
    pass


def _id(value):
    if type(value) is not str:
        raise InvalidMutation("object IDs must be canonical UUID strings")
    try:
        if str(UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise InvalidMutation(f"not a canonical UUID: {value!r}")


def _json_value(value):
    """JSON values, with no coercion of tuples, nonstring keys or NaN."""
    t = type(value)
    if t in (str, int, bool, type(None)):
        return
    if t is float and math.isfinite(value):
        return
    if t is list:
        for item in value:
            _json_value(item)
        return
    if t is dict and all(type(k) is str for k in value):
        for item in value.values():
            _json_value(item)
        return
    raise InvalidMutation(f"not a supported JSON value: {value!r}")


def canonical(value):
    _json_value(value)
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False)


def _copy(value):
    return json.loads(canonical(value))


COLLECTIONS = tuple(Collection(name, arity) for name, arity in (
    ("identity", 2), ("revision", 4), ("object_head", 2), ("event", 5),
    ("current", 5), ("public_code", 2), ("classification", 2),
    ("standing", 2), ("property", 3), ("asserted_relation", 4),
    ("asserted_edge", 3), ("successor", 2),
))
PATHS = tuple(AccessPath(name, collection, columns) for name, collection, columns in (
    ("identities", "identity", ()), ("identity_of", "identity", (0,)),
    ("revision_of", "revision", (0, 1)), ("history_of", "revision", (0,)),
    ("head_of", "object_head", (0,)), ("events_at", "event", (0,)),
    ("current_of", "current", (0,)), ("code_of", "public_code", (0,)),
    ("type_members", "classification", (0,)), ("standing_members", "standing", (0,)),
    ("property_of", "property", (0, 1)),
    ("relation_of", "asserted_relation", (3,)),
    ("outgoing", "asserted_edge", (0, 1)), ("incoming", "asserted_edge", (1, 2)),
    ("successors_of", "successor", (0,)),
))
DOMAIN = Domain("identities", (), (0,))


def _current(key, reader):
    (object_id,) = key
    (_, kind), = reader.lookup("identity_of", key)
    (_, number), = reader.lookup("head_of", key)
    (_, _, commit, payload), = reader.lookup("revision_of", (object_id, number))
    return {(object_id, kind, number, commit, payload)}


def _projection(name):
    def evaluate(key, reader):
        (object_id,) = key
        (_, _, _, _, payload), = reader.lookup("current_of", key)
        data = json.loads(payload)
        if name == "public_code":
            return {(data["code"], object_id)} if data["code"] is not None else set()
        if name == "successor":
            return {(object_id, successor) for successor in data["successors"]}
        if data["withdrawn"]:
            return set()
        if name == "classification":
            return {(data["type_id"], object_id)} if data["type_id"] else set()
        if name == "standing":
            return {(data["standing"], object_id)} if data["standing"] else set()
        if name == "property":
            return {(object_id, field, canonical(value))
                    for field, value in data["properties"].items()}
        if name == "asserted_relation":
            relation = data["relation"]
            return {(*relation, object_id)} if relation is not None else set()
        raise ValueError(name)
    return evaluate


def _edge(key, reader):
    return {(source, predicate, target)
            for source, predicate, target, _ in reader.lookup("relation_of", key)}


OPERATORS = (
    Operator("current", "current", ("identity_of", "head_of", "revision_of"),
             _current, DOMAIN),
    *(Operator(name, name, ("current_of",), _projection(name), DOMAIN)
      for name in ("public_code", "classification", "standing", "property",
                   "asserted_relation", "successor")),
    Operator("asserted_edge", "asserted_edge", ("relation_of",), _edge, DOMAIN),
)


@dataclass(frozen=True)
class ObjectRevision:
    """An immutable value; data returns a fresh decoded mapping."""
    id: str
    kind: str
    number: int
    commit: int
    payload: str

    @property
    def data(self) -> dict:
        return json.loads(self.payload)


@dataclass(frozen=True)
class SemanticEvent:
    commit: int
    object_id: str
    operation: str
    before: int | None
    after: int


@dataclass(frozen=True)
class CommitInfo:
    revision: int
    actor: str
    reason: str
    events: tuple[SemanticEvent, ...]
    recorded_at: str | None = None


class Record:
    """Native linear history. The underlying Store is a trusted implementation detail.

    Separate file/manifest from Markdown projections. No raw fact mutation
    API is provided by Record. This is an embedded, single-connection API;
    use a different instance per process/thread.
    """
    def __init__(self, filename: str | Path = ":memory:", *,
                 collections=(), paths=(), operators=(), storage="json"):
        """Optional trusted operators may extend derived state, not base facts.

        Definitions form part of the persistent plan; supply the identical
        versioned plan on reopen. Existing native collections cannot be
        replaced. Extensions run after native projections.
        """
        collections, paths, operators = tuple(collections), tuple(paths), tuple(operators)
        names = {c.name for c in collections}
        outputs = {o.output for o in operators}
        if names != outputs:
            raise InvalidMutation("extension collections must all be derived")
        self._store = Store(filename, COLLECTIONS + collections,
                            PATHS + paths, OPERATORS + operators, storage=storage)

    def close(self):
        self._store.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def head(self):
        return self._store.head

    @contextmanager
    def snapshot(self):
        """Coherent current reads on this connection; yield the pinned head.

        Nested calls (including candidate validation) share the surrounding
        transaction. Do not attempt a mutation within a snapshot.
        """
        db = self._store.db
        if db.in_transaction:
            yield self.head
            return
        with self._store.read_scope():
            db.execute("BEGIN")
            try:
                yield self.head
            finally:
                db.rollback()

    def get(self, object_id) -> ObjectRevision | None:
        rows = self._store.lookup("current_of", (_id(object_id),))
        if not rows:
            return None
        row, = rows
        return ObjectRevision(*row)

    def history(self, object_id) -> tuple[ObjectRevision, ...]:
        key = (_id(object_id),)
        # History and identity are immutable once published. Use one
        # snapshot if the caller needs a coherent multi-query read.
        rows = self._store.lookup("history_of", key)
        if not rows:
            return ()
        (_, kind), = self._store.lookup("identity_of", key)
        return tuple(ObjectRevision(oid, kind, n, commit, payload)
                     for oid, n, commit, payload in sorted(rows, key=lambda r: r[1]))

    def at(self, object_id, commit: int) -> ObjectRevision | None:
        if type(commit) is not int or not 0 <= commit <= self.head:
            raise ValueError("unknown record revision")
        return next((r for r in reversed(self.history(object_id)) if r.commit <= commit), None)

    def resolve(self, code) -> str | None:
        rows = self._store.lookup("code_of", (code,))
        if not rows:
            return None
        (_, object_id), = rows
        return object_id

    def facts(self, collection: str) -> frozenset[Row]:
        """Inspect a named logical collection; not a mutation interface."""
        return self._store.facts(collection)

    def lookup(self, path: str, key: Row = ()) -> frozenset[Row]:
        return self._store.lookup(path, key)

    def commit_info(self, revision: int) -> CommitInfo:
        row = self._store.db.execute(
            "SELECT c.actor, c.reason, t.recorded_at FROM commits c "
            "LEFT JOIN commit_time t USING(revision) WHERE c.revision=?", (revision,)
        ).fetchone()
        if row is None:
            raise ValueError("unknown commit")
        events = tuple(SemanticEvent(c, oid, op, before or None, after)
                       for c, oid, op, before, after in sorted(
                           self._store.lookup("events_at", (revision,))))
        return CommitInfo(revision, row[0], row[1], events, row[2])

    def transaction(self, *, actor: str, reason: str, expected_head: int | None = None):
        return Transaction(self, actor, reason, self.head if expected_head is None else expected_head)


@dataclass(frozen=True)
class Command:
    operation: str
    kind: str | None
    payload: str


class Transaction:
    """Stage one mutation per identity; resolve all references against the final batch.

    Optimistic whole-record head checking. Validation callbacks are trusted,
    read-only functions and may raise to roll back the candidate.
    """
    def __init__(self, record, actor, reason, expected_head):
        if any(type(v) is not str or not v.strip() for v in (actor, reason)):
            raise InvalidMutation("actor and reason are required")
        if type(expected_head) is not int or expected_head < 0:
            raise InvalidMutation("invalid expected head")
        self.record = record
        self.actor, self.reason = actor, reason
        self.expected_head = expected_head
        self._commands: dict[str, Command] = {}
        self._closed = False
        self._recorded_at = None

    def _stage(self, oid, op, kind, data):
        if self._closed:
            raise InvalidMutation("transaction already closed")
        _id(oid)
        if oid in self._commands:
            raise InvalidMutation("one mutation per identity per transaction")
        self._commands[oid] = Command(op, kind, canonical(data))
        return oid

    def create(self, kind="entity", *, object_id=None, code=None, type_id=None,
               standing=None, properties=None, relation=None):
        if type(kind) is not str or kind not in KINDS:
            raise InvalidMutation(f"unknown kernel kind: {kind}")
        oid = str(uuid4()) if object_id is None else object_id
        return self._stage(oid, "create", kind, {
            "code": code, "type_id": type_id, "standing": standing,
            "properties": {} if properties is None else properties,
            "relation": relation, "withdrawn": False, "successors": [],
        })

    def relate(self, source, predicate, target, **kwargs):
        return self.create("relation", relation=[source, predicate, target], **kwargs)

    def revise(self, object_id, **changes):
        if not changes or not changes.keys() <= EDITABLE:
            raise InvalidMutation("revise needs editable fields; lifecycle uses explicit operations")
        self._stage(object_id, "revise", None, changes)

    def withdraw(self, object_id, *, release_code=False):
        """Withdraw an identity, optionally releasing its current public code."""
        self._stage(object_id, "withdraw", None, {"release_code": True} if release_code else {})

    def supersede(self, object_id, successors):
        successors = list(successors)
        if not successors or len(set(_id(s) for s in successors)) != len(successors):
            raise InvalidMutation("supersession requires distinct successor identities")
        self._stage(object_id, "supersede", None, {"successors": sorted(successors)})

    def restore(self, object_id):
        self._stage(object_id, "restore", None, {})

    def _resolve(self):
        record = self.record
        parent = self.expected_head
        before = {}
        after = {}
        for oid, cmd in self._commands.items():
            old = record.get(oid)
            before[oid] = old
            changes = json.loads(cmd.payload)
            if cmd.operation == "create":
                if old is not None:
                    raise InvalidMutation(f"identity already exists: {oid}")
                kind, number, data = cmd.kind, 1, changes
            else:
                if old is None:
                    raise InvalidMutation(f"unknown identity: {oid}")
                kind, number, data = old.kind, old.number + 1, old.data
                if cmd.operation == "restore":
                    if not data["withdrawn"]:
                        raise InvalidMutation("restore requires a withdrawn object")
                    data.update(withdrawn=False, successors=[])
                else:
                    if data["withdrawn"]:
                        raise InvalidMutation("withdrawn object must be restored before editing")
                    if cmd.operation == "revise":
                        data.update(changes)
                    elif cmd.operation in ("withdraw", "supersede"):
                        data.update(withdrawn=True, successors=changes.get("successors", []))
                        if cmd.operation == "withdraw" and changes.get("release_code"):
                            data["code"] = None
                if canonical(data) == old.payload:
                    raise InvalidMutation(f"no change to object: {oid}")
            after[oid] = ObjectRevision(oid, kind, number, parent + 1, canonical(data))

        external = {}
        def lookup(oid):
            _id(oid)
            if oid in after:
                return after[oid]
            if oid not in external:
                external[oid] = record.get(oid)
            if external[oid] is None:
                raise InvalidMutation(f"unresolved identity: {oid}")
            return external[oid]

        def expect(oid, kind):
            target = lookup(oid)
            if target.kind != kind:
                raise InvalidMutation(f"{oid} is {target.kind}, expected {kind}")
            return target

        claimed = {}
        for oid, rev in after.items():
            data = rev.data
            code = data["code"]
            if code is not None:
                if type(code) is not str or not code or code.strip() != code:
                    raise InvalidMutation("public code must be a nonempty trimmed string")
                if code in claimed:
                    raise InvalidMutation(f"duplicate public code: {code}")
                claimed[code] = oid
                existing = record.resolve(code)
                if existing is not None and existing != oid and existing not in after:
                    raise InvalidMutation(f"public code already assigned: {code}")
            if data["type_id"] is not None:
                expect(data["type_id"], "type")
            if data["standing"] is not None:
                expect(data["standing"], "term")
            if type(data["properties"]) is not dict:
                raise InvalidMutation("properties must map field identities to JSON values")
            for field in data["properties"]:
                expect(field, "field")
            rel = data["relation"]
            if rev.kind == "relation":
                if type(rel) is not list or len(rel) != 3:
                    raise InvalidMutation("relation requires [source, predicate, target]")
                lookup(rel[0])
                expect(rel[1], "predicate")
                lookup(rel[2])
            elif rel is not None:
                raise InvalidMutation("only relation objects can carry relationship endpoints")
            for successor in data["successors"]:
                if successor == oid:
                    raise InvalidMutation("self-supersession")
                target = expect(successor, rev.kind)
                if target.data["withdrawn"]:
                    raise InvalidMutation("successor must be live in the candidate")
        self._validate_extra(before, after, lookup)
        return before, after

    def _validate_extra(self, before, after, lookup):
        """Subclass hook for additional kernel kinds, under the read snapshot."""
        if any(rev.kind not in KINDS for rev in after.values()):
            raise InvalidMutation("unsupported native kind")

    def commit(self, *, validate: Callable[[Record], None] | None = None,
               recorded_at: str | None = None) -> Commit:
        # Direct callers may supply a time; absent evidence remains unknown.
        # Journal replay supplies the original timestamp, never a new clock reading.
        if self._recorded_at is not None and recorded_at not in (None, self._recorded_at):
            raise InvalidMutation("cannot replace a staged recording time")
        recorded_at = self._recorded_at if self._recorded_at is not None else recorded_at
        if self._closed or not self._commands:
            raise InvalidMutation("transaction closed or empty")
        self._closed = True
        record = self.record
        store = record._store
        # Resolve against a coherent read snapshot, then use the kernel's
        # expected-head lease under its write lock. No stale plan can publish.
        store.db.execute("BEGIN")
        try:
            if record.head != self.expected_head:
                raise StaleHead(f"expected {self.expected_head}, found {record.head}")
            before, after = self._resolve()
        finally:
            store.db.rollback()
        added, removed = set(), set()
        for oid, rev in after.items():
            old = before[oid]
            if old is None:
                added.add(("identity", (oid, rev.kind)))
            else:
                removed.add(("object_head", (oid, old.number)))
            added.update({
                ("revision", (oid, rev.number, rev.commit, rev.payload)),
                ("object_head", (oid, rev.number)),
                ("event", (rev.commit, oid, self._commands[oid].operation,
                           old.number if old is not None else 0, rev.number)),
            })
        return store.apply(added=added, removed=removed, actor=self.actor,
                           reason=self.reason, expected_head=self.expected_head,
                           recorded_at=recorded_at,
                           validate=(lambda _: validate(record)) if validate else None)
