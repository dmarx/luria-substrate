"""Compare same-plan copy rebuild and an offline reachability experiment."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import platform
import resource
import sqlite3
import tempfile
from time import perf_counter

from .import_projection import ImportRecord
from .kernel import FORMATS, encode, physical_manifest, commit_times
from .value_pool import ValuePool
from .migration import migrate
from .native_import import _id, import_sample, native_held, read_sample
from .nucleation_native_benchmark import READER_REF, SOURCE_REF, _checkpoint, _timed, _wal, digest, require
from .realization import Segment
from .storage_probe import COLS, TABLES, _open, investigate
from .storage_reclamation import sweep_backup
from .text import Placement

CODES = ("ADR-048", "LEAD-001", "LIT-001", "LIT-022", "NOTE-001", "QUESTION-493")


def logical_state(db):
    """Decode all live tuples, empty reads, contributions and ordered commits."""
    storage, _ = physical_manifest(db)
    data = {table: list(db.execute(f"SELECT {','.join(COLS[table])} FROM {table}"))
            for table in TABLES}
    if storage != "json":
        live = {value for table, rows in data.items() for row in rows
                for role, value in zip(TABLES[table], row) if role == "r"}
        raw = {oid: payload for oid, payload in db.execute("SELECT id,data FROM tuple_pool")
               if oid in live}
        if storage == "interned":
            tuples = {oid: encode(row) for oid, row in zip(raw, ValuePool(db).decode_many(raw.values()))}
        else:
            tuples = raw
        symbols = dict(db.execute("SELECT id,name FROM symbol_pool"))
        data = {table: [tuple((symbols if role == "s" else tuples)[value]
                             for role, value in zip(TABLES[table], row))
                        for row in rows] for table, rows in data.items()}
    return {**{table: sorted(rows) for table, rows in data.items()},
            "commits": list(db.execute("SELECT * FROM commits ORDER BY revision")),
            "commit_time": commit_times(db),
            "text": list(db.execute(
                "SELECT k.object_id,s.body FROM text_search_key k JOIN text_search s "
                "ON k.rowid=s.rowid ORDER BY k.object_id"))}


def _comparison_digest(state, capture_pieces):
    """Normalize only the fresh placement IDs allocated by capture()."""
    replacements = {piece[0]: _id("churn", "capture-placement", index)
                    for index, piece in enumerate(capture_pieces)}

    def stable(value):
        if isinstance(value, str):
            for old, new in replacements.items():
                value = value.replace(old, new)
        return value

    tables = {}
    for table, rows in state.items():
        normalized = [tuple(stable(value) for value in row) for row in rows]
        tables[table] = normalized if table == "commits" else sorted(normalized)
    return digest(tables)


def _pool_counts(db):
    names = {name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    return {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            for name in ("tuple_pool", "atom_pool") if name in names}


def _churn(record, file, rounds):
    target = record.resolve("NOTE-001")
    doc = record.get(target)
    pieces = [Placement(*row) for row in doc.data["text"]["pieces"]]
    tx = record.transaction(actor="benchmark", reason="Create a live view")
    view = tx.view([Segment(_id("churn", "segment"), target, "follow")], object_id=_id("churn", "view"))
    tx.commit()
    tx = record.transaction(actor="benchmark", reason="Capture the original text")
    capture = tx.capture(view, object_id=_id("churn", "capture"))
    tx.commit()
    original = record.realize(capture).text
    assertion = sorted(record.facts("asserted_relation"))[0][3]
    held = native_held(record)
    db = record._store.db
    db.execute("PRAGMA wal_autocheckpoint=0")
    _checkpoint(db)
    baseline = {"database_bytes": file.stat().st_size, "pools": _pool_counts(db)}
    rows = []
    for n in range(rounds):
        tx = record.transaction(actor="benchmark", reason="Churn text and assertion")
        marker = f"storagechurntoken{n}"
        label = "\n" + marker + "\n"
        fragment = tx.fragment(label, object_id=_id("churn", "fragment", n))
        tx.revise_composition(target, [*pieces, Placement(_id("churn", "piece", n),
                                                        fragment, 0, len(label))])
        if n % 2:
            tx.restore(assertion)
        else:
            tx.withdraw(assertion)
        _, elapsed = _timed(tx.commit)
        rows.append({"seconds": elapsed, "wal_bytes": _wal(file)})
        if (n + 1) % 12 == 0:
            _checkpoint(db)
    require(native_held(record) == held, "final held set differs after restore")
    require(record.realize(capture).text == original, "capture changed during churn")
    return baseline, rows, target, capture, original, marker


def _check_open(file, storage, target, capture, original, marker):
    start = perf_counter()
    with ImportRecord(file, storage=storage) as record:
        require(record.realize(target).text.endswith(marker + "\n"), "current text differs after reopen")
        reopen = perf_counter() - start
        require(record.realize(capture).text == original, "historical capture differs after reopen")
        require(record.freshness(capture) == "stale", "capture freshness differs after reopen")
        hits = record.search(marker, kind="composition")
        require([(hit.target, record.read_selection(hit.selection)) for hit in hits] ==
                [(target, (marker,))], "FTS selection differs after reopen")
        warm = []
        for _ in range(10):
            _, elapsed = _timed(lambda: (record.get(target), record.realize(target)))
            warm.append(elapsed)
        return {"reopen_seconds": reopen, "warm_read_seconds": warm}


def _compact_copy(source, destination):
    with_source = _open(source)
    db = sqlite3.connect(destination, isolation_level=None)
    try:
        _, backup = _timed(lambda: with_source.backup(db))
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA wal_autocheckpoint=0")
        before = perf_counter()
        removed = sweep_backup(db)
        sweep = perf_counter() - before
        sweep_wal_bytes = _wal(destination)
        _, vacuum = _timed(lambda: db.execute("VACUUM"))
        vacuum_wal_bytes = _wal(destination)
        _checkpoint(db)
        require(db.execute("PRAGMA integrity_check").fetchone() == ("ok",), "swept copy is corrupt")
        return {"removed": removed, "backup_seconds": backup,
                "sweep_seconds": sweep, "vacuum_seconds": vacuum,
                "sweep_wal_bytes": sweep_wal_bytes, "vacuum_wal_bytes": vacuum_wal_bytes,
                "database_bytes": destination.stat().st_size, "pools": _pool_counts(db)}
    finally:
        db.close()
        with_source.close()


def measure(source_tree, storage, rounds):
    require(rounds >= 2 and rounds % 2 == 0, "round count must be even and at least two")
    sample = read_sample(source_tree, namespace="dmarx/Nucleation", source_ref=SOURCE_REF, codes=CODES)
    with tempfile.TemporaryDirectory(prefix="storage-churn-") as tmp:
        root = Path(tmp)
        file = root / "churn.db"
        with ImportRecord(file, storage=storage) as record:
            _, imported = _timed(lambda: import_sample(record, sample))
            baseline, mutations, target, capture, original, marker = _churn(record, file, rounds)
            _checkpoint(record._store.db)
            before = logical_state(record._store.db)
            comparison = _comparison_digest(before, record.get(capture).data["text"]["pieces"])
            pools = _pool_counts(record._store.db)
        report = {
            "storage": storage, "rounds": rounds, "codes": CODES, "source_ref": SOURCE_REF,
            "reader_ref": READER_REF,
            "source_digest": digest([(code, digest(doc.raw.hex()))
                                     for code, doc in sorted(sample.docs.items())]),
            "platform": platform.platform(), "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version, "import_seconds": imported, "baseline": baseline,
            "mutations": mutations, "churned_bytes": file.stat().st_size, "churned_pools": pools,
            "logical_digest": digest(before), "history_digest": digest(before["commits"]),
            "comparison_digest": comparison,
            "original_reads": _check_open(file, storage, target, capture, original, marker),
        }
        rebuilt = root / "rebuilt.db"
        migration = migrate(file, rebuilt, target="import")
        candidates = {"rebuild": rebuilt}
        report["rebuild"] = {"seconds": migration.seconds, "database_bytes": migration.database_bytes}
        if storage != "json":
            swept = root / "swept.db"
            report["sweep"] = _compact_copy(file, swept)
            candidates["sweep"] = swept
        for name, candidate in candidates.items():
            report[name].update(_check_open(candidate, storage, target, capture, original, marker))
            with ImportRecord(candidate, storage=storage) as record:
                require(logical_state(record._store.db) == before, f"{name} logical state differs")
                report[name]["pools"] = _pool_counts(record._store.db)
        report["peak_rss_before_static_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if storage == "json":
            names = ("scalar_ids", "compressed_scalars", "packed_history", "compressed_history")
            layouts = investigate(file, variants=names)["variants"]
            report["static_layouts"] = {
                name: {key: data[key] for key in ("database_bytes", "build_verify_seconds", "verified")}
                for name, data in layouts.items()
            }
        report["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--storage", choices=FORMATS, required=True)
    parser.add_argument("--rounds", type=int, default=48)
    args = parser.parse_args(argv)
    print(json.dumps(measure(args.source, args.storage, args.rounds), sort_keys=True))


if __name__ == "__main__":
    main()
