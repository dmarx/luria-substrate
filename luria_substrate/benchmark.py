"""Replay real Git snapshots through the persistent Luria projection.

Run in an isolated temporary worktree. The original checkout is never edited.
Each snapshot runs in a fresh subprocess so warm means a durable, reopened
database, not a warm Python process. All paths written are scratch outputs.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from time import perf_counter


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def database_bytes(path):
    return sum(p.stat().st_size for p in (path, Path(str(path) + "-wal"),
                                         Path(str(path) + "-shm")) if p.exists())


def digest(facts):
    payload = json.dumps(sorted(facts, key=repr), ensure_ascii=True,
                         separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def worker(args):
    from importlib.metadata import version
    from .luria_adapter import open_record, read_project, sync, reference, assert_equivalent

    t0 = perf_counter()
    source_stats = None
    if args.cached_ingest:
        from .source_cache import read_cached
        snapshot, source_stats = read_cached(args.project, Path(str(args.database) + ".sources"))
    else:
        snapshot = read_project(args.project)
    t1 = perf_counter()
    db = open_record(args.database, snapshot.patterns)
    t2 = perf_counter()
    try:
        previous = db.head
        result = sync(db, snapshot, actor="benchmark", reason=args.revision)
        t3 = perf_counter()
        output_facts = {(name, row) for name in db.outputs for row in db.facts(name)}
        output_counts = {name: 0 for name in sorted(db.outputs)}
        for name, _ in output_facts:
            output_counts[name] += 1
        t4 = perf_counter()
        # Report the incremental/cold run before the optional expensive oracle.
        # The parent captures these records even if the oracle times out.
        counts = {}
        for name, _ in snapshot.facts:
            counts[name] = counts.get(name, 0) + 1
        row = {
            "event": "maintenance", "revision": args.revision, "mode": args.mode,
            "previous_head": previous, "commit": asdict(result),
            "base_facts": len(snapshot.facts), "fact_counts": counts,
            "fact_digest": digest(snapshot.facts), "outputs": output_counts,
            "output_digest": digest(output_facts),
            "pattern_count": len(snapshot.patterns),
            "source_cache": asdict(source_stats) if source_stats is not None else None,
            "source_cache_bytes": database_bytes(Path(str(args.database) + ".sources")),
            "seconds": {"ingest": t1-t0, "open": t2-t1,
                        "reconcile_maintain": t3-t2, "count_outputs": t4-t3},
            "python": platform.python_version(), "luria": version("luria"),
            "clingo": version("clingo"),
        }
        # Closing includes SQLite's final connection checkpoint cost.
    finally:
        close_start = perf_counter()
        db.close()
    row["seconds"]["close"] = perf_counter()-close_start
    row["database_bytes"] = database_bytes(args.database)
    try:
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        row["peak_rss_bytes"] = rss if sys.platform == "darwin" else rss * 1024
    except ImportError:
        row["peak_rss_bytes"] = None
    print(json.dumps(row, sort_keys=True), flush=True)
    if args.compare:
        t5 = perf_counter()
        if args.cached_ingest:
            fresh = read_project(args.project)
            if fresh.facts != snapshot.facts or fresh.patterns != snapshot.patterns:
                raise RuntimeError("cached source extraction differs from full upstream read")
            print(json.dumps({"event": "source_parity", "revision": args.revision,
                              "status": "equal", "seconds": perf_counter()-t5}), flush=True)
            t5 = perf_counter()
        expected = reference(snapshot)
        t6 = perf_counter()
        with open_record(args.database, snapshot.patterns) as check:
            assert_equivalent(check, expected, snapshot.patterns)
        print(json.dumps({"event": "parity", "revision": args.revision,
                          "mode": args.mode, "status": "equal",
                          "seconds": {"clingo": t6-t5,
                                      "compare": perf_counter()-t6}}, sort_keys=True),
              flush=True)


def run_worker(worktree, db, revision, mode, compare, timeout, emit, cached_ingest=False):
    command = [sys.executable, "-m", "luria_substrate.benchmark", "_worker",
               str(worktree), str(db), revision, mode]
    if compare:
        command.append("--compare")
    if cached_ingest:
        command.append("--cached-ingest")
    try:
        run = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or ""
        if isinstance(output, bytes):
            output = output.decode(errors="replace")
        for line in output.splitlines():
            if line.startswith("{"):
                emit(json.loads(line))
        emit({"event": "failure", "revision": revision, "mode": mode,
              "reason": "worker timeout", "timeout_seconds": timeout})
        raise RuntimeError(f"{mode} worker timed out at {revision}") from exc
    records = []
    for line in run.stdout.splitlines():
        if line.startswith("{"):
            row = json.loads(line)
            records.append(row)
            emit(row)
        else:
            print(line, file=sys.stderr)
    if run.stderr:
        print(run.stderr, file=sys.stderr, end="")
    if run.returncode:
        emit({"event": "failure", "revision": revision, "mode": mode,
              "reason": "worker exit", "returncode": run.returncode})
        raise RuntimeError(f"{mode} worker failed at {revision}")
    return next(row for row in records if row["event"] == "maintenance")


def replay(args):
    repo = args.project.resolve()
    revisions = [git(repo, "rev-parse", "--verify", f"{r}^{{commit}}")
                 for r in args.revisions]
    if len(set(revisions)) != len(revisions):
        raise ValueError("duplicate revision")
    for older, newer in zip(revisions, revisions[1:]):
        subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor",
                        older, newer], check=True)
    # Exclusive creation prevents accidentally truncating a prior benchmark.
    with args.output.open("x", encoding="utf-8") as report:
        def emit(row):
            text = json.dumps(row, sort_keys=True)
            report.write(text + "\n")
            report.flush()
            print(text, flush=True)

        emit({"event": "run", "revisions": revisions, "cold": args.cold,
              "compare": args.compare, "cached_ingest": args.cached_ingest, "platform": platform.platform(),
              "python": platform.python_version(), "timeout_seconds": args.timeout})
        with tempfile.TemporaryDirectory(prefix="luria-replay-") as temp:
            scratch = Path(temp)
            worktree = scratch / "checkout"
            db = scratch / "warm.sqlite"
            subprocess.run(["git", "-C", str(repo), "worktree", "add",
                            "--detach", str(worktree), revisions[0]], check=True)
            try:
                for i, revision in enumerate(revisions):
                    if i:
                        subprocess.run(["git", "-C", str(worktree), "checkout",
                                        "--detach", revision], check=True)
                    changed = (len([p for p in git(repo, "diff", "--name-only", "-z",
                                       revisions[i-1], revision).split("\0") if p])
                               if i else None)
                    emit({"event": "checkout", "revision": revision,
                          "changed_paths": changed})
                    compare = args.compare == "all" or (
                        args.compare == "last" and i == len(revisions)-1)
                    warm = run_worker(worktree, db, revision, "baseline" if not i else "warm",
                               compare, args.timeout, emit, args.cached_ingest)
                    if args.cold and i:
                        cold = run_worker(worktree, scratch / f"cold-{i}.sqlite",
                                          revision, "cold", False, args.timeout, emit, args.cached_ingest)
                        equal = all(warm[k] == cold[k] for k in ("fact_digest", "output_digest"))
                        emit({"event": "cold_comparison", "revision": revision, "equal": equal})
                        if not equal:
                            raise RuntimeError("warm and cold digests disagree")
            finally:
                subprocess.run(["git", "-C", str(repo), "worktree", "remove",
                                "--force", str(worktree)], check=True)
        emit({"event": "complete"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("replay")
    run.add_argument("project", type=Path)
    run.add_argument("revisions", nargs="+")
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--cached-ingest", action="store_true")
    run.add_argument("--cold", action="store_true", help="fresh DB at each noninitial revision")
    run.add_argument("--compare", choices=("none", "last", "all"), default="none")
    run.add_argument("--timeout", type=float, default=1200, help="seconds per worker")
    w = sub.add_parser("_worker")
    w.add_argument("project", type=Path)
    w.add_argument("database", type=Path)
    w.add_argument("revision")
    w.add_argument("mode", choices=("baseline", "warm", "cold"))
    w.add_argument("--cached-ingest", action="store_true")
    w.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    if args.command == "replay":
        if args.timeout <= 0:
            parser.error("--timeout must be positive")
        replay(args)
    else:
        worker(args)


if __name__ == "__main__":
    main()
