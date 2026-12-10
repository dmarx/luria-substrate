"""Operational compact storage benchmark, one fresh process per workload/format.

Runs on disposable records. Reports observed times, checkpointed size,
WAL file size with auto-checkpoint disabled, and process peak RSS on Linux.
No timing thresholds; correctness is exercised by differential tests.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import resource
import statistics
import tempfile
from time import perf_counter

from .journal import Journal
from .realization import RealizationRecord
from .storage_benchmark import synthetic
from .storage_probe import investigate

PILOT_CODES = ("ADR-007", "ADR-035", "ADR-019", "ADR-009",
               "DP-006", "DP-012", "DP-017", "DP-018")
PILOT_REF = "6a9d836918445dae08bdeeaad90b2daa9b8c6bb8"


def measure(storage, workload, *, documents=128, words=480, pilot=None, journal="record/transactions"):
    result = {"storage": storage, "workload": workload, "documents": documents if workload == "synthetic" else None}
    with tempfile.TemporaryDirectory(prefix="compact-runtime-") as tmp:
        path = Path(tmp) / "record.db"
        start = perf_counter()
        if workload == "synthetic":
            result["source_bytes"] = synthetic(path, documents, words, storage=storage, metrics=result)
            query = "Document"
        elif workload == "dogfood":
            with Journal(journal, storage=storage) as j:
                result["journal_replay_seconds"] = perf_counter() - start
                t0 = perf_counter()
                j.materialize(path)
                result["materialize_seconds"] = perf_counter() - t0
            query = "counterfeit"
        else:
            from .native_import import read_sample, import_sample
            sample = read_sample(pilot, namespace="dmarx/luria", source_ref=PILOT_REF, codes=PILOT_CODES)
            result["read_source_seconds"] = perf_counter() - start
            with RealizationRecord(path, storage=storage) as r:
                r._store.db.execute("PRAGMA wal_autocheckpoint=0")
                r._store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                t0 = perf_counter()
                report = import_sample(r, sample)
                result["cold_import_seconds"] = perf_counter() - t0
                result["cold_wal_bytes"] = Path(str(path)+"-wal").stat().st_size
                result["source_bytes"] = report["source_bytes"]
                result["verified_held_edges"] = report["held_edges"]
            query = "status"
        result["build_seconds"] = perf_counter() - start
        result["checkpointed_bytes"] = path.stat().st_size
        with RealizationRecord(path, storage=storage) as r:
            db = r._store.db
            db.execute("PRAGMA wal_autocheckpoint=0")
            result["head"] = r.head
            ids = sorted(oid for oid, kind in r.facts("identity")
                         if kind == "composition" and r.get(oid).data["code"])
            # Point reads / realization (warm process, repeated existing data).
            t0 = perf_counter()
            for _ in range(5):
                for oid in ids:
                    assert r.get(oid) is not None
                    r.realize(oid)
            result["point_read_count"] = len(ids)*5
            result["point_read_realize_seconds"] = perf_counter()-t0
            t0 = perf_counter()
            for _ in range(20):
                hits = r.search(query, kind="composition")
                assert hits
            result["search_20_seconds"] = perf_counter()-t0
            result["search_last_hits"] = len(hits)
            if workload != "synthetic":
                result["warm_commits"] = []
                # Local revisions on disposable copies; never change the journal.
                for oid in ids[:8]:
                    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    t0 = perf_counter()
                    tx = r.transaction(actor="benchmark", reason="disposable local edit")
                    tx.replace_range(oid, 0, 0, " ")
                    commit = tx.commit(strict=True)
                    result["warm_commits"].append({
                        "seconds": perf_counter()-t0,
                        "wal_bytes": Path(str(path)+"-wal").stat().st_size,
                        "evaluated": sum(s.evaluated for s in commit.operators.values()),
                    })
            result["final_head"] = r.head
            if storage != "json":
                result["tuple_pool_rows"] = db.execute("SELECT count(*) FROM tuple_pool").fetchone()[0]
            if storage == "interned":
                result["atom_pool_rows"] = dict(db.execute("SELECT kind,count(*) FROM atom_pool GROUP BY kind"))
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert not list(db.execute("PRAGMA foreign_key_check"))
        result["final_checkpointed_bytes"] = path.stat().st_size
        result["peak_rss_kib_before_profile"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        report = investigate(path, variants=())
        result["vacuumed_bytes"] = report["vacuumed_baseline"]["database_bytes"]
        result["warm_median_seconds"] = statistics.median(x["seconds"] for x in result["warm_commits"])
        result["warm_median_wal_bytes"] = statistics.median(x["wal_bytes"] for x in result["warm_commits"])
        result["sqlite_version"] = __import__("sqlite3").sqlite_version
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--storage", choices=("json", "compact", "interned"), required=True)
    p.add_argument("--workload", choices=("synthetic", "dogfood", "pilot"), required=True)
    p.add_argument("--documents", type=int, default=128)
    p.add_argument("--words", type=int, default=480)
    p.add_argument("--pilot", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    if a.workload == "pilot" and a.pilot is None:
        p.error("--pilot required")
    result = measure(a.storage, a.workload, documents=a.documents, words=a.words, pilot=a.pilot)
    raw = json.dumps(result, indent=2)
    a.output.write_text(raw+"\n", encoding="utf-8")
    print(raw)


if __name__ == "__main__":
    main()
