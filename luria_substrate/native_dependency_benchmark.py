"""Bounded paired-arm benchmark over actual native project journal history.

The caller schedules fresh processes on one worker. Timing includes native
transaction resolution and Store maintenance, not journal parsing, final
validation or state digesting. Use a pinned journal prefix.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import resource
import sqlite3
import tempfile
import time

from .journal import entries, stage_entry
from .realization import RealizationRecord
from .kernel_baseline import logical


def digest(store):
    facts, partitions, dependencies, contributions = logical(store)
    state = [
        [[name, sorted(rows)] for name, rows in sorted(facts.items())],
        sorted(partitions), sorted(dependencies), sorted(contributions),
        list(store.db.execute("SELECT * FROM commits ORDER BY revision")),
    ]
    return hashlib.sha256(json.dumps(state, ensure_ascii=True,
                                     separators=(",", ":")).encode("ascii")).hexdigest()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--journal", type=Path, default=Path("record/transactions"))
    p.add_argument("--head", type=int, default=60)
    p.add_argument("--storage", choices=("json", "compact", "interned"), default="json")
    p.add_argument("--dependency-difference", action="store_true")
    p.add_argument("--sql-trace", action="store_true")
    a = p.parse_args(argv)
    stream = entries(a.journal)
    if not 1 <= a.head <= min(len(stream), 100):
        p.error("head outside bounded project-history pilot")
    stream = stream[:a.head]
    counts = Counter()
    def trace(sql):
        words = sql.upper().split()
        if words and "DEPENDENCY" in words:
            counts[words[0]] += 1
    samples = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "replay.db"
        with RealizationRecord(path, storage=a.storage) as r:
            store = r._store
            # Benchmark-only switch on trusted Store; no public native API
            # or persistent plan alteration needed for the experiment.
            store._dependency_difference = a.dependency_difference
            if a.sql_trace:
                store.db.set_trace_callback(trace)
            before = store.db.total_changes
            start = time.perf_counter_ns()
            try:
                for entry in stream:
                    t0 = time.perf_counter_ns()
                    result = stage_entry(r, entry.data).commit()
                    samples.append({"head":result.revision,
                                    "ms":(time.perf_counter_ns()-t0)/1e6,
                                    "evaluated":sum(s.evaluated for s in result.operators.values())})
            finally:
                elapsed = (time.perf_counter_ns()-start)/1e6
                store.db.set_trace_callback(None)
            changes = store.db.total_changes-before
            wal = Path(str(path)+"-wal")
            wal_bytes = wal.stat().st_size if wal.exists() else 0
            assert r.head == a.head
            assert not r.findings() and not r.obligations()
            state_digest = digest(store)
        with RealizationRecord(path, storage=a.storage) as reopened:
            assert digest(reopened._store) == state_digest
            assert reopened.head == a.head
    print(json.dumps({"head":a.head,"journal_digest":stream[-1].digest,
                      "storage":a.storage,"difference":a.dependency_difference,
                      "traced":a.sql_trace,"ms":elapsed,"samples":samples,
                      "dependency_statements":dict(counts) if a.sql_trace else None,
                      "total_changes":changes,"wal_bytes":wal_bytes,
                      "state_digest":state_digest,"python":platform.python_version(),
                      "sqlite":sqlite3.sqlite_version,"platform":platform.platform(),
                      "peak_rss_native_units":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},
                     sort_keys=True))


if __name__ == "__main__":
    main()
