"""Read-only storage accounting and experimental compact-layout comparison.

All compact layouts are disposable measurements, NOT databases that Store
can open. They preserve exact kernel tuples and ordered commit deltas.
They keep FTS5 unchanged and do not implement incremental writes.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from time import perf_counter
import zlib

from .kernel import decode, encode, physical_manifest, commit_times


# Column roles: symbol, tuple/key, and (for commits) plain values.
TABLES = {
    "fact": ("s", "r"),
    "access_entry": ("s", "r", "r"),
    "partition": ("s", "r"),
    "dependency": ("s", "r", "s", "r"),
    "contribution": ("s", "r", "r"),
}
COLS = {
    "fact": ("collection", "row"),
    "access_entry": ("path", "key", "row"),
    "partition": ("op", "key"),
    "dependency": ("op", "partition_key", "path", "read_key"),
    "contribution": ("op", "partition_key", "row"),
}
VARIANTS = ("row_ids", "scalar_ids", "compressed_scalars", "compressed_history")
PACKED_HISTORY = {"packed_history", "compressed_history"}
MAX_COMPRESSED_ATOM_BYTES = 1 << 20


def _decompress_atom(data):
    reader = zlib.decompressobj()
    raw = reader.decompress(data, MAX_COMPRESSED_ATOM_BYTES + 1)
    if (len(raw) > MAX_COMPRESSED_ATOM_BYTES or not reader.eof
            or reader.unused_data or reader.unconsumed_tail):
        raise ValueError("invalid or oversized compressed atom")
    return raw


def _size(s):
    return len(s.encode("utf-8"))


def _open(path):
    return sqlite3.connect(Path(path).resolve(strict=True).as_uri() + "?mode=ro",
                           uri=True, isolation_level=None)


def page_profile(db):
    """Actual b-tree/overflow page allocation, not just length of values."""
    groups = {}
    for name, kind, pages, allocated, payload, unused in db.execute(
        "SELECT name,pagetype,count(*),sum(pgsize),sum(payload),sum(unused) "
        "FROM dbstat GROUP BY name,pagetype ORDER BY name,pagetype"
    ):
        row = groups.setdefault(name, {"pages": 0, "bytes": 0, "payload": 0,
                                       "unused": 0, "overflow_bytes": 0})
        row["pages"] += pages
        row["bytes"] += allocated
        row["payload"] += payload
        row["unused"] += unused
        if kind == "overflow":
            row["overflow_bytes"] += allocated
    page_size = db.execute("PRAGMA page_size").fetchone()[0]
    page_count = db.execute("PRAGMA page_count").fetchone()[0]
    free = db.execute("PRAGMA freelist_count").fetchone()[0]
    return {"page_size": page_size, "page_count": page_count,
            "database_bytes": page_size * page_count, "freelist_bytes": page_size * free,
            "unattributed_bytes": page_size * page_count - sum(v["bytes"] for v in groups.values()),
            "objects": groups}


def _logical_profile(db):
    tables = {}
    tuple_bytes = 0
    distinct_tuples = set()
    scalar_bytes = 0
    distinct_scalars = set()
    for table, roles in TABLES.items():
        rows = 0
        raw_bytes = 0
        for row in db.execute(f"SELECT * FROM {table}"):
            rows += 1
            raw_bytes += sum(_size(v) for v in row)
            for role, value in zip(roles, row):
                if role == "r":
                    tuple_bytes += _size(value)
                    distinct_tuples.add(value)
                    for cell in decode(value):
                        # JSON representation distinguishes integer from string.
                        s = json.dumps(cell, ensure_ascii=True, separators=(",", ":"))
                        scalar_bytes += _size(s)
                        distinct_scalars.add(s)
        tables[table] = {"rows": rows, "logical_utf8_bytes": raw_bytes}
    collections = {}
    for collection, rows, size in db.execute(
            "SELECT collection,count(*),sum(length(CAST(row AS BLOB))) FROM fact GROUP BY collection"):
        collections[collection] = {"rows": rows, "encoded_row_bytes": size}
    log = db.execute("SELECT count(*),coalesce(sum(length(CAST(added AS BLOB)) + "
                     "length(CAST(removed AS BLOB))),0) FROM commits").fetchone()
    return {"tables": tables, "collections": collections,
            "commit_log": {"commits": log[0], "encoded_delta_bytes": log[1]},
            "tuple_occurrences_bytes": tuple_bytes,
            "distinct_tuple_count": len(distinct_tuples),
            "distinct_tuple_bytes": sum(map(_size, distinct_tuples)),
            "scalar_occurrences_bytes": scalar_bytes,
            "distinct_scalar_count": len(distinct_scalars),
            "distinct_scalar_bytes": sum(map(_size, distinct_scalars))}


def _varints(values):
    out = bytearray()
    for value in values:
        if type(value) is not int or value < 0:
            raise ValueError("expected unsigned integer")
        while value >= 128:
            out.append((value & 127) | 128)
            value >>= 7
        out.append(value)
    return bytes(out)


def _unvarints(raw):
    value = shift = 0
    for b in raw:
        value |= (b & 127) << shift
        if b < 128:
            yield value
            value = shift = 0
        else:
            shift += 7
    if shift:
        raise ValueError("truncated varint")


class Pools:
    """Exact equality via byte-keyed maps; SQL indexes model durable lookup.

    Whole rows use a unique SHA-256 key to avoid indexing large BLOBs twice.
    Scalar-ID rows use a short uniquely indexed varint sequence instead.
    Digest uniqueness is not a production collision policy; a collision
    fails the experiment rather than silently aliasing unequal values.
    """
    def __init__(self, db, variant):
        self.db = db
        self.scalar = variant != "row_ids"
        self.compressed = variant in ("compressed_scalars", "compressed_history")
        self.symbols = {}
        self.atoms = {}
        self.rows = {}
        db.execute("CREATE TABLE packed_symbol(id INTEGER PRIMARY KEY,value TEXT UNIQUE NOT NULL)")
        if self.scalar:
            db.execute("CREATE TABLE packed_atom(id INTEGER PRIMARY KEY,digest BLOB UNIQUE NOT NULL,"
                       "codec INTEGER NOT NULL,data BLOB NOT NULL)")
            db.execute("CREATE TABLE packed_tuple(id INTEGER PRIMARY KEY,data BLOB UNIQUE NOT NULL)")
        else:
            db.execute("CREATE TABLE packed_tuple(id INTEGER PRIMARY KEY,digest BLOB UNIQUE NOT NULL,"
                       "data BLOB NOT NULL)")

    def symbol(self, value):
        if value not in self.symbols:
            self.symbols[value] = self.db.execute(
                "INSERT INTO packed_symbol(value) VALUES (?)", (value,)).lastrowid
        return self.symbols[value]

    def atom(self, value):
        raw = json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        if raw not in self.atoms:
            codec, data = 0, raw
            if self.compressed and 128 <= len(raw) <= MAX_COMPRESSED_ATOM_BYTES:
                compressed = zlib.compress(raw, level=3)
                if len(compressed) + 8 < len(raw):
                    codec, data = 1, compressed
            self.atoms[raw] = self.db.execute(
                "INSERT INTO packed_atom(digest,codec,data) VALUES (?,?,?)",
                (hashlib.sha256(raw).digest(), codec, data)).lastrowid
        return self.atoms[raw]

    def row(self, value):
        if value not in self.rows:
            if self.scalar:
                data = _varints(self.atom(v) for v in decode(value))
                rid = self.db.execute("INSERT INTO packed_tuple(data) VALUES (?)", (data,)).lastrowid
            else:
                data = value.encode("utf-8")
                rid = self.db.execute("INSERT INTO packed_tuple(digest,data) VALUES (?,?)",
                                      (hashlib.sha256(data).digest(), data)).lastrowid
            self.rows[value] = rid
        return self.rows[value]


def _read_pools(db, scalar):
    symbols = dict(db.execute("SELECT id,value FROM packed_symbol"))
    if scalar:
        atoms = {}
        for i, digest, codec, raw in db.execute("SELECT id,digest,codec,data FROM packed_atom"):
            if codec == 1:
                raw = _decompress_atom(raw)
            elif codec != 0:
                raise ValueError("unknown atom codec")
            if hashlib.sha256(raw).digest() != digest:
                raise ValueError("atom digest mismatch")
            atoms[i] = json.loads(raw)
        tuples = {i: encode(tuple(atoms[j] for j in _unvarints(raw)))
                  for i, raw in db.execute("SELECT id,data FROM packed_tuple")}
    else:
        tuples = {}
        for i, digest, raw in db.execute("SELECT id,digest,data FROM packed_tuple"):
            if hashlib.sha256(raw).digest() != digest:
                raise ValueError("tuple digest mismatch")
            tuples[i] = raw.decode("utf-8")
    return symbols, tuples


def verify_layout(source, candidate, variant):
    """Compare every decoded table row, not counts or hashes alone."""
    symbols, tuples = _read_pools(candidate, variant != "row_ids")
    for table, roles in TABLES.items():
        original = set(source.execute(f"SELECT * FROM {table}"))
        restored = {
            tuple((symbols if role == "s" else tuples)[v] for role, v in zip(roles, row))
            for row in candidate.execute(f"SELECT * FROM packed_{table}")
        }
        if original != restored:
            raise ValueError(f"layout mismatch: {table}")
    original = list(source.execute("SELECT * FROM commits ORDER BY revision"))
    if variant in PACKED_HISTORY:
        restored = []
        for rev, actor, reason, added, removed in candidate.execute(
                "SELECT * FROM packed_commits ORDER BY revision"):
            def expand(blob):
                vals = list(_unvarints(blob))
                if len(vals) % 2:
                    raise ValueError("invalid packed delta")
                return json.dumps([(symbols[s], decode(tuples[t]))
                                   for s, t in zip(vals[::2], vals[1::2])])
            restored.append((rev, actor, reason, expand(added), expand(removed)))
    else:
        restored = list(candidate.execute("SELECT * FROM commits ORDER BY revision"))
    if original != restored:
        raise ValueError("layout mismatch: commit log")
    if commit_times(source) != commit_times(candidate):
        raise ValueError("layout mismatch: commit recording times")
    # FTS and its object mapping are unmodified. Verify stored text and
    # watermark, plus index/shadow tables, rather than just hit counts.
    for table, in source.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                  "AND (name LIKE 'text_search_%' OR name='text_search')"):
        if Counter(source.execute(f"SELECT * FROM {table}")) != Counter(
                candidate.execute(f"SELECT * FROM {table}")):
            raise ValueError(f"layout mismatch: {table}")


def _build(source, candidate, variant):
    pools = Pools(candidate, variant)
    for table, roles in TABLES.items():
        cols = COLS[table]
        definitions = ",".join(f"{c} INTEGER NOT NULL" for c in cols)
        # Match the old key and secondary index order using compact handles.
        candidate.execute(f"CREATE TABLE packed_{table}({definitions},"
                          f"PRIMARY KEY({','.join(cols)})) WITHOUT ROWID")
        values = []
        for row in source.execute(f"SELECT * FROM {table} ORDER BY {','.join(cols)}"):
            values.append(tuple((pools.symbol if role == "s" else pools.row)(v)
                                for role, v in zip(roles, row)))
        candidate.executemany(f"INSERT INTO packed_{table} VALUES ({','.join('?' for _ in roles)})",
                              values)
    candidate.execute("CREATE INDEX packed_dependency_reverse ON "
                      "packed_dependency(op,path,read_key,partition_key)")
    candidate.execute("CREATE INDEX packed_contribution_support ON packed_contribution(op,row)")
    if variant in PACKED_HISTORY:
        candidate.execute("CREATE TABLE packed_commits(revision INTEGER PRIMARY KEY,actor TEXT NOT NULL,"
                          "reason TEXT NOT NULL,added BLOB NOT NULL,removed BLOB NOT NULL)")
        for rev, actor, reason, added, removed in source.execute("SELECT * FROM commits"):
            def pack(raw):
                delta = json.loads(raw)
                return _varints(v for name, row in delta
                                for v in (pools.symbol(name), pools.row(encode(tuple(row)))))
            candidate.execute("INSERT INTO packed_commits VALUES (?,?,?,?,?)",
                              (rev, actor, reason, pack(added), pack(removed)))
        candidate.execute("DROP TABLE commits")
    for table in ("dependency", "contribution", "partition", "access_entry", "fact"):
        candidate.execute(f"DROP TABLE {table}")
    # Fail closed if anyone attempts to open this as a native database.
    candidate.execute("UPDATE metadata SET value=? WHERE name='plan'",
                      ("storage-experiment:" + variant,))
    return {"symbols": len(pools.symbols), "tuples": len(pools.rows), "atoms": len(pools.atoms)}


def investigate(path, *, variants=VARIANTS):
    """Compare same-page-size VACUUMed layouts on a consistent source snapshot.

    Scratch files are deleted. Source is read-only. Each experimental layout
    retains the same logical content but is not a production migration.
    """
    path = Path(path)
    with tempfile.TemporaryDirectory(prefix="luria-storage-") as tmp:
        baseline = Path(tmp) / "baseline.db"
        original = _open(path)
        src = sqlite3.connect(baseline, isolation_level=None)
        try:
            original.execute("BEGIN")
            before = page_profile(original)
            original.backup(src)
            original.rollback()
            src.execute("VACUUM")
            storage, _ = physical_manifest(src)
            if storage != "json" and variants:
                raise ValueError("non-JSON databases require --profile-only; static experiments start from JSON storage")
            report = {"input": path.name, "storage": storage, "physical": before,
                      "logical": _logical_profile(src) if storage == "json" else None,
                      "vacuumed_baseline": page_profile(src), "variants": {}}
            report["input_file_bytes"] = path.stat().st_size
            report["input_wal_bytes"] = (Path(str(path)+"-wal").stat().st_size
                                         if Path(str(path)+"-wal").exists() else 0)
            for variant in variants:
                if variant not in (*VARIANTS, "packed_history"):
                    raise ValueError(f"unknown variant: {variant}")
                candidate_path = Path(tmp) / f"{variant}.db"
                db = sqlite3.connect(candidate_path, isolation_level=None)
                try:
                    start = perf_counter()
                    src.backup(db)
                    db.execute("PRAGMA foreign_keys=OFF")
                    db.execute("BEGIN")
                    counts = _build(src, db, variant)
                    db.commit()
                    db.execute("VACUUM")
                    verify_layout(src, db, variant)
                    if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                        raise ValueError("candidate integrity check failed")
                    profile = page_profile(db)
                    profile.update(counts=counts, verified=True,
                                   build_verify_seconds=perf_counter()-start)
                    profile["ratio"] = profile["database_bytes"] / report["vacuumed_baseline"]["database_bytes"]
                    report["variants"][variant] = profile
                finally:
                    db.close()
            return report
        finally:
            src.close()
            original.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--profile-only", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(investigate(args.database, variants=() if args.profile_only else VARIANTS), indent=2))


if __name__ == "__main__":
    main()
