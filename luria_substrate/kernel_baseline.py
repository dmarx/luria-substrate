"""Measurement-only baseline for keyed maintenance (#75).

Run in separate processes per storage/workload, e.g.
python -m luria_substrate.kernel_baseline --storage interned --size 256 --reads 32
No timing assertions. The optional dependency difference strategy is experimental.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import platform
import resource
import sqlite3
import statistics
import tempfile
import time

from .kernel import AccessPath, Collection, Domain, Operator, Store


COLLECTIONS = tuple(Collection(name, arity) for name, arity in (
    ("member", 2), ("value", 2), ("switch", 2), ("shared", 1), ("out", 3),
))
PATHS = tuple(AccessPath(name, collection, columns) for name, collection, columns in (
    ("members", "member", ()), ("values", "value", (0,)),
    ("switches", "switch", (0,)), ("shared_all", "shared", ()),
))


def plan(reads):
    def evaluate(key, reader):
        subject, = key
        branch = int(bool(reader.lookup("switches", key)))
        shared = sum(v for v, in reader.lookup("shared_all"))
        # All reads tracked, including absent keys. Switching changes the set.
        total = sum(v for i in range(reads)
                    for _, v in reader.lookup("values", (subject * reads * 2 + branch * reads + i,)))
        return {(subject, total, shared)}
    return (Operator("out", "out", ("values", "switches", "shared_all"), evaluate,
                     Domain("members", (), (0,)), version=f"1:{reads}"),)


def logical(store):
    names = {store._symbol(n): n for n in
             set(store.collections) | set(store.paths) | {o.name for o in store.operators}}
    decode = store._decode_token
    db = store.db
    return (
        {n: store.facts(n) for n in store.collections},
        {(names[o], decode(k)) for o, k in db.execute("SELECT op,key FROM partition")},
        {(names[o], decode(k), names[p], decode(r)) for o, k, p, r in db.execute(
            "SELECT op,partition_key,path,read_key FROM dependency")},
        {(names[o], decode(k), decode(r)) for o, k, r in db.execute(
            "SELECT op,partition_key,row FROM contribution")},
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage", choices=("json", "compact", "interned"), default="json")
    parser.add_argument("--size", type=int, default=128)
    parser.add_argument("--reads", type=int, default=16)
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--dependency-difference", action="store_true")
    parser.add_argument("--no-sql-trace", action="store_true")
    args = parser.parse_args(argv)
    if not (2 <= args.size <= 4096 and 1 <= args.reads <= 256
            and 1 <= args.rounds <= 30 and args.size * args.reads <= 100000):
        parser.error("fixture outside bounded size/read/round limits")
    ops = plan(args.reads)
    state = {("member", (i, 0)) for i in range(args.size)}
    state |= {("member", (0, 1)), ("shared", (0,))}
    state |= {("value", (i * args.reads * 2, 1)) for i in range(args.size)}
    measurements = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "baseline.db"

        def open_store():
            return Store(path, COLLECTIONS, PATHS, ops, storage=args.storage,
                         dependency_difference=args.dependency_difference)

        def measure(store, case, added, removed=(), veto=False):
            added, removed = set(added), set(removed)
            counts = Counter()
            def trace(sql):
                # Count statements, never retain expanded SQL or payloads.
                normalized = sql.lstrip().upper()
                verb = normalized.split(None, 1)[0]
                counts[verb] += 1
                for table in ("DEPENDENCY", "PARTITION", "CONTRIBUTION", "ACCESS_ENTRY"):
                    if table in normalized.split():
                        counts[verb + ":" + table] += 1
            class Veto(Exception):
                pass
            def reject(_):
                raise Veto()
            store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            before = store.db.total_changes
            head = store.head
            if not args.no_sql_trace:
                store.db.set_trace_callback(trace)
            start = time.perf_counter_ns()
            try:
                try:
                    result = store.apply(added=added, removed=removed, actor="benchmark",
                                         reason=case, expected_head=head,
                                         validate=reject if veto else None)
                except Veto:
                    if not veto:
                        raise
                    result = None
                else:
                    if veto:
                        raise AssertionError("veto ignored")
            finally:
                elapsed = (time.perf_counter_ns() - start) / 1e6
                store.db.set_trace_callback(None)
            wal = Path(str(path) + "-wal")
            measurements.append({
                "case": case, "ms": elapsed,
                "ms_instrumented": elapsed if not args.no_sql_trace else None,
                "sql_statements": dict(counts) if not args.no_sql_trace else None, "sqlite_total_changes_delta": store.db.total_changes - before,
                "wal_bytes": wal.stat().st_size if wal.exists() else 0,
                "operators": {n: vars(s) for n, s in result.operators.items()} if result else None,
            })
            if veto:
                assert store.head == head
            return result

        with open_store() as store:
            measure(store, "initial", state)
            for i in range(args.rounds):
                # Stable read set, one changed value.
                key = 0
                old, new = ("value", (key, i + 1)), ("value", (key, i + 2))
                measure(store, "stable_reads", {new}, {old})
                state.remove(old)
                state.add(new)
                # Changed read set, branch adds/removes tracked empty keys.
                switch = ("switch", (0, 1))
                for add, remove in (({switch}, set()), (set(), {switch})):
                    measure(store, "changed_reads", add, remove)
                    state.difference_update(remove)
                    state.update(add)
                # Duplicate projected domain row: no partition creation/removal.
                duplicate = ("member", (0, 1))
                measure(store, "domain_duplicate_remove", (), {duplicate})
                state.remove(duplicate)
                measure(store, "domain_duplicate_add", {duplicate})
                state.add(duplicate)
                member = ("member", (args.size, 0))
                measure(store, "domain_create", {member})
                state.add(member)
                measure(store, "domain_retire", (), {member})
                state.remove(member)
                old, new = ("shared", (i,)), ("shared", (i + 1,))
                measure(store, "shared_fanout", {new}, {old})
                state.remove(old)
                state.add(new)
            before = logical(store)
            history = tuple(store.db.execute("SELECT * FROM commits ORDER BY revision"))
            measure(store, "veto", {("shared", (-1,))}, veto=True)
            assert logical(store) == before
            assert tuple(store.db.execute("SELECT * FROM commits ORDER BY revision")) == history
        with open_store() as store:
            assert logical(store) == before
            assert store.base_at(store.head) == state
            assert tuple(store.db.execute("SELECT * FROM commits ORDER BY revision")) == history
        with Store(":memory:", COLLECTIONS, PATHS, ops, storage=args.storage) as fresh:
            fresh.apply(added=state, actor="benchmark", reason="fresh")
            assert logical(fresh) == before
            # Independent arithmetic oracle, not just identical evaluator replay.
            members = {i for name, (i, _) in (f for f in state if f[0] == "member")}
            expected = {(i, args.rounds + 1 if i == 0 else 1, args.rounds) for i in members}
            assert fresh.facts("out") == expected
    groups = {}
    for m in measurements:
        groups.setdefault(m["case"], []).append(m["ms"])
    print(json.dumps({
        "parameters": vars(args), "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version, "platform": platform.platform(),
        "peak_rss_native_units": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "rss_note": "KiB on Linux, bytes on macOS; includes verification",
        "verified": True, "timing_note": ("SQL trace callback disabled; per-case checkpoint excluded"
                                           if args.no_sql_trace else
                                           "SQL trace callback enabled; not uninstrumented latency"),
        "summary": {k: {"median_ms": statistics.median(v), "max_ms": max(v), "n": len(v)}
                    for k, v in groups.items()},
        "measurements": measurements,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
