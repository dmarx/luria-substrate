"""Render the #121 tables from the paired JSONL recorded by sqlite_benchmark."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median, quantiles
import sys

from project.reachability_pilot import require
from project.sqlite_pilot import PLANS


def commits(sample, edits, single):
    values = [s["commit"] for s in sample["steps"]
              if s["edit"] in edits and (s["share"] == 1) == single]
    require(len(values), 4, "two directions times two read sets")
    return median(values)


def summarize(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    config, = [r for r in rows if "rounds" in r]
    pairs = {(b, i) for b in range(config["rounds"]) for i in range(len(PLANS))}
    for corpus in ("project", "nucleation"):
        data = defaultdict(dict)
        work = {}
        for row in rows:
            if row.get("corpus") != corpus or "block" not in row:
                continue
            mode = row["mode"]
            if row["block"] < 0:
                work[mode] = row["steps"]
                continue
            key = row["block"], row["pair"]
            if key in data[mode]:
                raise ValueError("duplicate sample")
            data[mode][key] = row
        require(set(data), set(PLANS), "arms")
        print(f"### {corpus.capitalize()}\n")
        print("| Plan | Topology, one | Topology, all | Evidence, one | Evidence, all |")
        print("|---|---:|---:|---:|---:|")
        for mode in PLANS:
            series = data[mode]
            require(set(series), pairs, "matched trials")
            require(Counter(r["position"] for r in series.values()),
                    Counter({i: config["rounds"] for i in range(len(PLANS))}), "balanced order")
            cells = []
            for edits in ({"link", "unlink"}, {"support", "retract"}):
                for single in (True, False):
                    values = [commits(series[k], edits, single) for k in sorted(pairs)]
                    cell = f"{median(values)/1e6:.2f}"
                    if mode != "python":
                        baseline = "split_python" if mode == "split" else "python"
                        ratios = [x / commits(data[baseline][k], edits, single)
                                  for x, k in zip(values, sorted(pairs), strict=True)]
                        lo, _, hi = quantiles(ratios, method="inclusive")
                        cell += f" · {median(ratios):.2f}× [{lo:.2f}–{hi:.2f}]"
                    cells.append(cell)
            print("|", mode, "|", " | ".join(cells), "|")
        print("\n| Plan | Setup ms | Read one µs | Read all µs | Peak MiB | DB MiB | WAL MiB | Evaluations | Scans / rows |")
        print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for mode in PLANS:
            trials = data[mode].values()
            def typical(field):
                return median(r[field] for r in trials)

            def latency(single):
                return " / ".join(str(round(median(
                    s[f] for r in trials for s in r["steps"] if (s["demand"] == 1) == single
                ) / 1000)) for f in ("first", "repeat"))

            scans = [n for s in work[mode] for _, n in s["scans"]]
            evaluations = sum(sum(s["evaluated"].values()) for s in work[mode])
            print(f"| {mode} | {typical('setup_ns')/1e6:.0f} | {latency(True)} | {latency(False)} | "
                  f"{typical('peak_rss_kib')/1024:.1f} | {typical('db_bytes')/2**20:.2f} | "
                  f"{typical('wal_bytes')/2**20:.2f} | {evaluations} | {len(scans)} / {sum(scans)} |")
        print()


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))
