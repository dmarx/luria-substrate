"""Git-portable native transactions, replayed by the RealizationRecord API.

The journal is the interchange form of the native authoring commands, not
a parallel Markdown/metadata record. SQLite is the materialized working
record. This first transport deliberately serializes contributions; a
concurrent append requires explicit rebase/review, never last-writer-wins.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from .native import EDITABLE, KINDS as NATIVE_KINDS, InvalidMutation, canonical
from .text import TEXT_KINDS
from .ontology import EXTRA_KINDS
from .realization import KINDS as VIEW_KINDS, RealizationRecord
from .kernel import StaleHead

KINDS = NATIVE_KINDS | TEXT_KINDS | EXTRA_KINDS | VIEW_KINDS
ENVELOPE = {"code", "type_id", "standing", "properties", "relation",
            "withdrawn", "successors"}
EXTENSIONS = {"text", "ontology", "realization"}


class JournalError(RuntimeError):
    pass


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise JournalError(f"duplicate JSON key {key}")
        result[key] = value
    return result


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class Entry:
    path: Path
    digest: str
    data: dict


def _decode_entry(raw, expected_head, parent):
    data = json.loads(raw, object_pairs_hook=_unique)
    if (type(data) is not dict or set(data) != {"format", "parent", "expected_head",
            "actor", "reason", "commands"} or type(data["format"]) is not int
            or data["format"] != 1 or type(data["expected_head"]) is not int
            or data["expected_head"] != expected_head or data["parent"] != parent):
        raise JournalError("invalid transaction header or parent")
    if type(data["commands"]) is not list or not data["commands"]:
        raise JournalError("empty or invalid transaction")
    canonical(data)
    return data


def entries(directory):
    directory = Path(directory)
    if not directory.is_dir():
        raise JournalError(f"missing transaction directory: {directory}")
    result = []
    for number, path in enumerate(sorted(directory.glob("*.json")), 1):
        if path.name != f"{number:06}.json" or not path.is_file() or path.is_symlink():
            raise JournalError(f"invalid transaction sequence: {path}")
        raw = path.read_bytes()
        try:
            data = _decode_entry(raw, number - 1, result[-1].digest if result else None)
        except JournalError as exc:
            raise JournalError(f"{exc}: {path}") from exc
        result.append(Entry(path, _hash(raw), data))
    return result


def _stage(tx, command):
    """Decode the exact native staged-command envelope, not arbitrary Python.

    Public native methods perform convenience lowering (UUID allocation,
    placements and capture manifests). Those resolved commands are replayed
    here with envelope checks and the normal candidate structural validator.
    This is trusted local interchange, not an authorization boundary.
    """
    if type(command) is not dict or set(command) != {"id", "operation", "kind", "data"}:
        raise JournalError("invalid native command envelope")
    oid, op, kind, data = (command[k] for k in ("id", "operation", "kind", "data"))
    if type(data) is not dict:
        raise JournalError("command data must be an object")
    if op == "create":
        if (type(kind) is not str or kind not in KINDS or not ENVELOPE <= data.keys()
                or not data.keys() <= ENVELOPE | EXTENSIONS
                or data["withdrawn"] is not False or data["successors"] != []):
            raise JournalError("invalid create envelope")
        return tx._stage(oid, op, kind, data)
    if kind is not None:
        raise JournalError("only creation declares a kernel kind")
    if op == "revise":
        if not data or not data.keys() <= EDITABLE | EXTENSIONS:
            raise JournalError("invalid revision envelope")
        return tx._stage(oid, op, None, data)
    if op == "supersede" and set(data) == {"successors"} and type(data["successors"]) is list:
        return tx.supersede(oid, data["successors"])
    if op == "withdraw" and (not data or
                             (set(data) == {"release_code"} and data["release_code"] is True)):
        return tx.withdraw(oid, release_code=data.get("release_code", False))
    if op == "restore" and not data:
        return tx.restore(oid)
    raise JournalError(f"unknown or malformed operation: {op}")


def stage_entry(record, data):
    tx = record.transaction(actor=data["actor"], reason=data["reason"],
                            expected_head=data["expected_head"])
    for command in data["commands"]:
        _stage(tx, command)
    return tx


def _bytes(data):
    # One command per line: review the semantic edits rather than SQL pages.
    header = {k: v for k, v in data.items() if k != "commands"}
    start = json.dumps(header, ensure_ascii=True, indent=2)[:-2]
    rows = ",\n".join("    " + canonical(row) for row in data["commands"])
    return (start + ',\n  "commands": [\n' + rows + "\n  ]\n}\n").encode("ascii")


class Journal:
    """Materialized native record with an append-only Git transaction transport."""

    def __init__(self, directory, *, validate=None, storage="json"):
        self.directory = Path(directory)
        self.validate = validate
        self.record = RealizationRecord(storage=storage)
        self._closed = False
        try:
            self._entries = entries(self.directory)
            for entry in self._entries:
                stage_entry(self.record, entry.data).commit()
            # Current publication policy applies to the current record, not
            # retroactively to every historical revision of that record.
            if self._entries and validate is not None:
                validate(self.record)
        except BaseException:
            self.close()
            raise

    @property
    def digest(self):
        return self._entries[-1].digest if self._entries else None

    def close(self):
        if not self._closed:
            self.record.close()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def append(self, tx):
        """Commit a staged native transaction and publish one new journal file.

        A candidate is validated before publication. The path is reserved
        atomically; no existing entry is overwritten. If publication fails,
        discard this materialized working record and reopen the journal.
        Do not concurrently rewrite earlier entries; Git review governs them.
        """
        if self._closed or tx.record is not self.record or tx._closed:
            raise JournalError("transaction must belong to this live journal")
        if self.record.head != len(self._entries) or tx.expected_head != len(self._entries):
            raise StaleHead("working record is not at journal head")
        if not tx._commands:
            raise InvalidMutation("empty transaction")
        if [e.digest for e in entries(self.directory)] != [e.digest for e in self._entries]:
            raise StaleHead("journal changed; reopen and rebase")
        data = {"format": 1, "parent": self.digest, "expected_head": tx.expected_head,
                "actor": tx.actor, "reason": tx.reason,
                "commands": [{"id": oid, "operation": cmd.operation, "kind": cmd.kind,
                              "data": json.loads(cmd.payload)}
                             for oid, cmd in tx._commands.items()]}
        raw = _bytes(data)
        path = self.directory / f"{len(self._entries)+1:06}.json"
        # Validate the *serialized* transaction, not a separate hand-coded
        # interpretation. This also closes the original staged transaction.
        replay = stage_entry(self.record, data)
        tx._closed = True
        result = replay.commit(validate=self.validate)
        try:
            with tempfile.TemporaryDirectory(prefix=".transaction-", dir=self.directory) as tmp:
                candidate = Path(tmp) / "entry"
                with candidate.open("xb") as out:
                    out.write(raw)
                    out.flush()
                    os.fsync(out.fileno())
                os.link(candidate, path)
        except BaseException:
            self.close()
            raise
        self._entries.append(Entry(path, _hash(raw), data))
        return result

    def materialize(self, destination):
        """Publish a separate SQLite snapshot; the journal stays authoritative."""
        if self._closed or self.record.head != len(self._entries):
            raise JournalError("working record is not at journal head")
        dest = Path(destination)
        def check():
            if any(os.path.lexists(str(dest) + suffix) for suffix in ("", "-wal", "-shm", "-journal")):
                raise FileExistsError(dest)
        check()
        with tempfile.TemporaryDirectory(prefix=".record-", dir=dest.parent) as tmp:
            candidate = Path(tmp) / "record.sqlite"
            db = sqlite3.connect(candidate)
            try:
                self.record._store.db.backup(db)
                if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise JournalError("materialized database failed integrity check")
            finally:
                db.close()
            check()
            os.link(candidate, dest)
