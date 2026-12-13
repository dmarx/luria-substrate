"""Explicit copy-and-upgrade of built-in native computation plans.

No source writes, no replay through semantic authoring APIs, no new
knowledge commits. Derived data is discarded and reconstructed from the
authoritative tuple set under one target SQLite transaction.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from time import perf_counter

from .kernel import (IncompatiblePlan, StaleHead, decode, encode, physical_manifest,
                     FORMATS, commit_times, valid_recorded_at)
from .value_pool import ValuePool
from .native import Record
from .text import TextRecord
from .ontology import OntologyRecord
from .realization import RealizationRecord

from .import_projection import ImportRecord
from .import_governance import GovernanceRecord

PLANS = {
    "native": Record,
    "text": TextRecord,
    "ontology": OntologyRecord,
    "realization": RealizationRecord,
    "import": ImportRecord,
    "governance": GovernanceRecord,
}
BASE = frozenset(("identity", "revision", "object_head", "event"))


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class MigrationReport:
    source_plan: str
    target_plan: str
    head: int
    base_facts: int
    commits: int
    authoritative_digest: str
    derived_counts: dict[str, int]
    database_bytes: int
    seconds: float
    source_storage: str
    target_storage: str


def _manifest(record):
    return record._store.logical_manifest


def _plans():
    # Exact installed built-in manifests. Custom extensions and unknown
    # evaluator versions must have an explicit migration of their own.
    result = {}
    for name, cls in PLANS.items():
        with cls() as record:
            manifest = _manifest(record)
            result[manifest] = name
            if name in ("realization", "import", "governance"):
                # The preceding built-in plans differ in the query
                # operator signature. Recognize that exact source signature;
                # never accept arbitrary custom manifests.
                prior = json.loads(manifest)
                query, = (op for op in prior["operators"] if op[0] == "query_result")
                if query[3] == "11":
                    query[3] = "10"
                    result[json.dumps(prior, separators=(",", ":"), ensure_ascii=True)] = name + "-v10"
                if query[3] == "10":
                    query[3] = "9"
                    result[json.dumps(prior, separators=(",", ":"), ensure_ascii=True)] = name + "-v9"
                if query[3] == "9":
                    query[3] = "8"
                    result[json.dumps(prior, separators=(",", ":"), ensure_ascii=True)] = name + "-v8"
                if query[3] == "8":
                    query[3] = "7"
                    result[json.dumps(prior, separators=(",", ":"), ensure_ascii=True)] = name + "-v7"
                if query[3] == "7":
                    query[3] = "6"
                    result[json.dumps(prior, separators=(",", ":"), ensure_ascii=True)] = name + "-v6"
                if query[3] == "6":
                    query[3] = "5"
                    result[json.dumps(prior, separators=(",", ":"), ensure_ascii=True)] = name + "-v5"
                if query[3] == "5":
                    query[3] = "4"
                    result[json.dumps(prior, separators=(",", ":"), ensure_ascii=True)] = name + "-v4"
                if query[3] == "4":
                    query[2] = [p for p in query[2] if p != "revision_of"]
                    query[3] = "3"
                    result[json.dumps(prior, separators=(",", ":"), ensure_ascii=True)] = name + "-v3"
                    query[2] = [p for p in query[2] if p not in ("outgoing", "incoming")]
                    for version in ("1", "2"):
                        query[3] = version
                        result[json.dumps(prior, separators=(",", ":"), ensure_ascii=True)] = name + "-v" + version
    return result


def _json(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _sidecars(path):
    return [Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")]


def _check_destination(path):
    if any(os.path.lexists(p) for p in (path, *_sidecars(path))):
        raise FileExistsError(f"destination or SQLite sidecar already exists: {path}")


def _read_source(source, expected_head):
    """Read an actual SQLite snapshot and verify log/projection consistency.

    This is a consistency check, not authentication or a full semantic
    audit of a potentially malicious database.
    """
    manifests = _plans()
    db = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, isolation_level=None)
    try:
        db.execute("BEGIN")
        source_storage, manifest = physical_manifest(db)
        if manifest not in manifests:
            raise IncompatiblePlan("only exact built-in native plans are supported")
        source_plan = manifests[manifest]
        plan = json.loads(manifest)
        arities = dict(plan["collections"])
        outputs = {op[1] for op in plan["operators"]}
        if set(arities) - outputs != BASE:
            raise IncompatiblePlan("authoritative collection contract changed")
        commits = list(db.execute(
            "SELECT revision,actor,reason,added,removed FROM commits ORDER BY revision"
        ))
        head = commits[-1][0] if commits else 0
        times = commit_times(db)
        if any(type(revision) is not int or not 1 <= revision <= head
               or not valid_recorded_at(timestamp) for revision, timestamp in times):
            raise MigrationError("invalid commit recording time metadata")
        if expected_head is not None and expected_head != head:
            raise StaleHead(f"expected {expected_head}, found {head}")

        def fact(name, row):
            if name not in BASE or type(row) not in (list, tuple):
                raise MigrationError("invalid authoritative fact")
            tup = tuple(row)
            if len(tup) != arities[name]:
                raise MigrationError(f"wrong arity: {name}")
            encode(tup)
            return name, tup

        base = set()
        sql = ("SELECT s.name,p.data FROM fact f LEFT JOIN symbol_pool s ON f.collection=s.id "
               "LEFT JOIN tuple_pool p ON f.row=p.id" if source_storage != "json"
               else "SELECT collection,row FROM fact")
        values = ValuePool(db) if source_storage == "interned" else None
        for name, raw in db.execute(sql):
            if name not in arities:
                raise MigrationError(f"unknown collection: {name}")
            if name in BASE:
                if values is not None:
                    raw = encode(values.decode(raw))
                item = fact(name, decode(raw))
                if encode(item[1]) != raw or item in base:
                    raise MigrationError("noncanonical or duplicate authoritative tuple")
                base.add(item)

        # A copied record retains exact commit rows, including actor,
        # rationale and resolved deltas. Never silently repair a mismatch.
        replay = set()
        for i, (revision, actor, reason, added, removed) in enumerate(commits, 1):
            if revision != i:
                raise MigrationError("noncontiguous commit log")
            a = [fact(*item) for item in json.loads(added)]
            d = [fact(*item) for item in json.loads(removed)]
            if (len(a) != len(set(a)) or len(d) != len(set(d)) or
                    set(a) & replay or not set(d) <= replay or set(a) & set(d)):
                raise MigrationError(f"invalid resolved delta at commit {revision}")
            # Identity, revision and event collections are append-only.
            if any(name != "object_head" for name, _ in d):
                raise MigrationError(f"historical fact retracted at commit {revision}")
            replay.difference_update(d)
            replay.update(a)
        if replay != base:
            raise MigrationError("authoritative facts disagree with commit log")

        # Validate native key invariants before materializing. The original
        # authoring API is responsible for higher-level semantic validity.
        identities = {}
        revisions = {}
        heads = {}
        events = set()
        for name, row in base:
            if name == "identity":
                oid, kind = row
                if oid in identities:
                    raise MigrationError("duplicate native identity")
                identities[oid] = kind
            elif name == "revision":
                oid, number, commit, payload = row
                if (oid, number) in revisions or type(number) is not int or number < 1 or not 1 <= commit <= head:
                    raise MigrationError("invalid native revision key")
                revisions[oid, number] = (commit, payload)
            elif name == "object_head":
                oid, number = row
                if oid in heads:
                    raise MigrationError("duplicate object head")
                heads[oid] = number
            else:
                events.add(row)
        if set(heads) != set(identities):
            raise MigrationError("identity/head mismatch")
        numbers = {}
        for (oid, number), (commit, _) in revisions.items():
            if oid not in identities:
                raise MigrationError("revision without identity")
            numbers.setdefault(oid, []).append(number)
        if set(numbers) != set(heads):
            raise MigrationError("identity/revision mismatch")
        for oid, number in heads.items():
            if type(number) is not int or sorted(numbers[oid]) != list(range(1, number + 1)):
                raise MigrationError("noncontiguous object revision history")
        seen_events = set()
        for commit, oid, operation, before, after in events:
            key = (oid, after)
            if (key not in revisions or revisions[key][0] != commit or key in seen_events
                    or before != after - 1
                    or (after == 1) != (operation == "create")):
                raise MigrationError("event/revision mismatch")
            seen_events.add(key)
        if seen_events != set(revisions):
            raise MigrationError("missing revision events")

        trail = db.execute(
            "SELECT value FROM metadata WHERE name='migration_history'"
        ).fetchone()
        trail = json.loads(trail[0]) if trail else []
        return source_plan, source_storage, head, base, commits, times, trail
    finally:
        db.close()


def migrate(source, destination, *, target="realization", expected_head=None, validate=None, storage=None):
    """Build a new database from a consistent source snapshot.

    The destination must not exist, and its basename must be reserved for
    this invocation. The source can continue to receive commits: the
    report identifies the captured head, not necessarily the latest head
    when publication finishes. Use expected_head to require a known input.

    validate is an optional trusted read-only candidate callback. A veto,
    failed build, or existing destination never replaces the source.
    Publication uses a same-filesystem hard link with no overwrite.
    """
    start = perf_counter()
    source = Path(source).resolve(strict=True)
    destination = Path(destination).absolute()
    if target not in PLANS:
        raise ValueError(f"unknown target plan: {target}")
    if expected_head is not None and (type(expected_head) is not int or expected_head < 0):
        raise ValueError("expected_head must be a nonnegative integer")
    _check_destination(destination)
    source_plan, source_storage, head, base, commits, times, trail = _read_source(source, expected_head)
    target_storage = source_storage if storage is None else storage
    if target_storage not in FORMATS:
        raise ValueError("unknown target storage format")
    order = tuple(PLANS)
    source_family = source_plan.rsplit("-v", 1)[0] if source_plan.endswith(("-v1", "-v2", "-v3", "-v4", "-v5", "-v6", "-v7", "-v8", "-v9", "-v10")) else source_plan
    if order.index(target) < order.index(source_family):
        raise IncompatiblePlan("downgrade is not supported")
    authority = [sorted(base, key=lambda item: (item[0], encode(item[1]))), commits]
    if times:
        authority.append(times)
    digest = hashlib.sha256(_json(authority).encode("ascii")).hexdigest()

    with tempfile.TemporaryDirectory(prefix=".luria-migrate-", dir=destination.parent) as tmp:
        path = Path(tmp) / "candidate.sqlite"
        with PLANS[target](path, storage=target_storage) as record:
            store = record._store
            db = store.db
            if set(store.collections) - store.outputs != BASE:
                raise IncompatiblePlan("target authoritative collection contract changed")
            db.execute("BEGIN IMMEDIATE")
            try:
                db.executemany("INSERT INTO commits VALUES (?,?,?,?,?)", commits)
                db.executemany("INSERT INTO commit_time VALUES (?,?)", times)
                if commit_times(db) != times:
                    raise MigrationError("target commit recording times differ")
                changed = set()
                for name, row in sorted(base, key=lambda item: (item[0], encode(item[1]))):
                    store._validate_row(name, row)
                    store._change(name, row, True, changed)
                # Empty target partitions and access indexes are built by
                # the same scheduler used for an initial native commit.
                for op in store.operators:
                    store._maintain(op, changed, initial=True)
                if isinstance(record, TextRecord):
                    record._rebuild_search()
                if store.base_at(head) != base:
                    raise MigrationError("target history replay differs")
                if { (name, row) for name in BASE for row in store.facts(name) } != base:
                    raise MigrationError("target authoritative projection differs")
                trail.append({"source_plan": source_plan, "target_plan": target,
                              "head": head, "authoritative_digest": digest,
                              "source_storage": source_storage, "target_storage": target_storage})
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('migration_history',?)",
                           (_json(trail),))
                if validate is not None:
                    validate(record)
                derived_counts = {name: len(store.facts(name)) for name in sorted(store.outputs)}
                db.commit()
            except BaseException:
                db.rollback()
                raise
            # Publication must include all WAL data in the single main file.
            busy, log, checkpointed = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            if busy or log != checkpointed:
                raise MigrationError("candidate WAL checkpoint incomplete")
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise MigrationError("candidate SQLite integrity check failed")
        if any(p.exists() for p in _sidecars(path)):
            raise MigrationError("candidate still has SQLite sidecars after close")
        size = path.stat().st_size
        # The destination is never created until every check has succeeded.
        # Hard links are atomic and fail if the name already exists. No
        # fallback to replacing an existing file.
        _check_destination(destination)
        os.link(path, destination)

    return MigrationReport(source_plan, target, head, len(base), len(commits),
                           digest, derived_counts, size, perf_counter() - start, source_storage, target_storage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--target", choices=tuple(PLANS), default="realization")
    parser.add_argument("--expected-head", type=int)
    parser.add_argument("--storage", choices=FORMATS)
    args = parser.parse_args()
    report = migrate(args.source, args.destination, target=args.target,
                     expected_head=args.expected_head, storage=args.storage)
    print(json.dumps(asdict(report), indent=2))


if __name__ == "__main__":
    main()
