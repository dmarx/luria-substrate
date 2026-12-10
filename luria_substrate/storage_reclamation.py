"""Experimental physical reachability sweep for an isolated SQLite backup.

This helper is used by the churn benchmark. A verified copy rebuild remains
the published migration path.
"""
from __future__ import annotations

from .kernel import physical_manifest, tuple_digest
from .storage_probe import COLS, TABLES
from . import value_pool


def _roots(db):
    expected = {(table, column) for table, roles in TABLES.items()
                for column, role in zip(COLS[table], roles) if role == "r"}
    actual = set()
    for table, in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'"):
        for _, _, target, column, _, _, _, _ in db.execute(
            "SELECT * FROM pragma_foreign_key_list(?)", (table,)
        ):
            if target == "tuple_pool":
                actual.add((table, column))
    if actual != expected:
        raise ValueError("unexpected tuple reference schema")
    for table, column in sorted(expected):
        db.execute(f"INSERT OR IGNORE INTO live_tuples SELECT {column} FROM {table}")


def _interned_roots(db):
    db.execute("CREATE TEMP TABLE live_atoms(id INTEGER PRIMARY KEY)")
    tuples = db.execute("SELECT data FROM tuple_pool JOIN live_tuples USING (id)")
    for raw, in tuples:
        db.executemany("INSERT OR IGNORE INTO live_atoms VALUES (?)",
                       ((aid,) for aid in value_pool.handles(raw)))
    if db.execute("SELECT 1 FROM live_atoms LEFT JOIN atom_pool USING (id) "
                  "WHERE atom_pool.id IS NULL LIMIT 1").fetchone():
        raise ValueError("missing reachable atom")
    db.execute("CREATE TEMP TABLE live_leaves(id INTEGER PRIMARY KEY)")
    for kind, digest, raw in db.execute(
        "SELECT kind,digest,data FROM atom_pool JOIN live_atoms USING (id)"
    ):
        if value_pool.atom_digest(raw) != digest:
            raise ValueError("reachable atom digest mismatch")
        if kind == 2:
            for leaf in value_pool._skeleton_parts(raw):
                if type(leaf) is bytes:
                    continue
                row = db.execute("SELECT kind,digest,data FROM atom_pool WHERE id=?", (leaf,)).fetchone()
                if row is None or row[0] != 1 or value_pool.atom_digest(row[2]) != row[1]:
                    raise ValueError("invalid reachable structured leaf")
                db.execute("INSERT OR IGNORE INTO live_leaves VALUES (?)", (leaf,))
    db.execute("INSERT OR IGNORE INTO live_atoms SELECT id FROM live_leaves")
    db.execute("DROP TABLE live_leaves")


def sweep_backup(db, *, validate=None):
    """Remove only unreachable handles inside one transaction on a private copy.

    The caller owns the backup connection and keeps it isolated from Store
    readers and writers. Commits embed canonical values and use no physical
    handles in the supported formats. Symbol IDs are retained.
    """
    storage, _ = physical_manifest(db)
    if storage not in {"compact", "interned"}:
        raise ValueError("reclamation requires a pooled physical format")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("BEGIN IMMEDIATE")
    try:
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("backup has invalid physical references")
        db.execute("CREATE TEMP TABLE live_tuples(id INTEGER PRIMARY KEY)")
        _roots(db)
        if storage == "interned":
            _interned_roots(db)
        else:
            for digest, raw in db.execute(
                "SELECT digest,data FROM tuple_pool JOIN live_tuples USING (id)"
            ):
                if tuple_digest(raw) != digest:
                    raise ValueError("reachable tuple digest mismatch")
        # Keep surviving handle numbers stable. No Store cache may outlive
        # this scratch operation because later allocations can reuse IDs.
        removed = {"tuples": db.execute(
            "DELETE FROM tuple_pool WHERE id NOT IN (SELECT id FROM live_tuples)"
        ).rowcount}
        if storage == "interned":
            removed["atoms"] = db.execute(
                "DELETE FROM atom_pool WHERE id NOT IN (SELECT id FROM live_atoms)"
            ).rowcount
            db.execute("DROP TABLE live_atoms")
        db.execute("DROP TABLE live_tuples")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("sweep broke physical references")
        if validate is not None:
            validate(db)
        db.commit()
        return removed
    except BaseException:
        db.rollback()
        raise
