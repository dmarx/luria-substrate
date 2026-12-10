"""Profile native read paths and measure cache ablation on disposable records.

Run in fresh processes. Wall times exclude cProfile and SQL trace overhead;
SQL counts and function timings are separate diagnostic passes.
"""
from __future__ import annotations

import argparse
from collections import Counter
import cProfile
import json
import os
from pathlib import Path
import pstats
import resource
import tempfile
from time import perf_counter

from .realization import RealizationRecord
from .storage_benchmark import synthetic
from .journal import Journal


def measure(storage, workload, documents=128):
    with tempfile.TemporaryDirectory(prefix="read-profile-") as tmp:
        path = Path(tmp)/"record.db"
        start = perf_counter()
        if workload == "dogfood":
            with Journal("record/transactions", storage=storage) as j:
                j.materialize(path)
        else:
            synthetic(path, documents, storage=storage)
        build_seconds = perf_counter()-start
        with RealizationRecord(path, storage=storage) as r:
            ids = sorted(oid for oid, kind in r.facts("identity")
                         if kind == "composition" and r.get(oid).data["code"])
            query = "counterfeit" if workload == "dogfood" else "Document"
            def point():
                for _ in range(5):
                    for oid in ids:
                        r.get(oid)
                        r.realize(oid)
            def search():
                for _ in range(20):
                    assert r.search(query, kind="composition")
            result = {"storage": storage, "workload": workload, "documents": len(ids),
                      "cache_disabled": os.environ.get("LURIA_INTERNED_CACHE") == "0",
                      "build_seconds": build_seconds, "operations": {}}
            for name, operation in (("point", point), ("search", search)):
                elapsed = []
                for _ in range(3):
                    start = perf_counter()
                    operation()
                    elapsed.append(perf_counter()-start)
                counts = Counter()
                def trace(sql):
                    if "FROM atom_pool" in sql:
                        counts["atom_select"] += 1
                    elif "FROM tuple_pool" in sql:
                        counts["tuple_select"] += 1
                    elif "data_version" in sql:
                        counts["data_version"] += 1
                    elif sql.startswith("SELECT"):
                        counts["other_select"] += 1
                    else:
                        counts["other"] += 1
                r._store.db.set_trace_callback(trace)
                try:
                    operation()
                finally:
                    r._store.db.set_trace_callback(None)
                profile = cProfile.Profile()
                profile.runcall(operation)
                stats = pstats.Stats(profile)
                functions = []
                for (filename, lineno, function), (primitive, calls, self_time, cumulative, _) in stats.stats.items():
                    functions.append({"function": f"{Path(filename).name}:{lineno}:{function}",
                                      "calls": calls, "self_seconds": self_time,
                                      "cumulative_seconds": cumulative})
                result["operations"][name] = {
                    "wall_seconds": elapsed, "sql_counts": dict(counts),
                    "profile_top": sorted(functions, key=lambda x:-x["self_seconds"])[:15],
                }
            result["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if r._store._optimize:
                result["cache_accounted_bytes"] = r._store._read_tokens.bytes + r._store._read_decoded.bytes
            return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--storage", choices=("compact","interned"), required=True)
    p.add_argument("--workload", choices=("dogfood","synthetic"), required=True)
    p.add_argument("--documents", type=int, default=128)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    result = measure(args.storage, args.workload, args.documents)
    args.output.write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
