"""Bounded logical columnar experiment; fresh process per worker."""
import argparse
import json
import platform
import resource
import sqlite3
import statistics
import tempfile
from pathlib import Path
from time import perf_counter
from uuid import UUID

from .columnar import encode, decode, fields, logical_digest, rows, tables
from .journal import Journal, entries
from .project_record import check
from .native import canonical
from .realization import RealizationRecord
from .text import Placement


def fixture(r, n):
    tx = r.transaction(actor="benchmark", reason="native synthetic documents")
    field = tx.define_field("json", object_id=str(UUID(int=1)))
    docs = []
    for i in range(n):
        text = f"Document {i:05}: α native knowledge. " * (4 + i % 8)
        f = tx.fragment(text, authors=["benchmark"], object_id=str(UUID(int=2+i*3)))
        docs.append(tx.composition([Placement(str(UUID(int=4+i*3)), f, 0, len(text))],
                   object_id=str(UUID(int=3+i*3)), code=f"BENCH-{i:05}",
                   properties={field: {"n": i, "tags": ["a", "a", "b"]}}))
    tx.commit()
    # Deterministically revise metadata in small batches, retaining history.
    for offset in range(0, min(n, 32), 8):
        tx = r.transaction(actor="benchmark", reason="bounded native churn")
        for i, oid in enumerate(docs[offset:offset+8], offset):
            tx.revise(oid, properties={field: {"n": i, "tags": ["a", "a", "b"], "revised": True}})
        tx.commit()


SQL = 'SELECT i.kind, count(*) FROM revision r JOIN identity i ON r.id=i.id GROUP BY i.kind ORDER BY i.kind'


def elapsed(fn):
    t = perf_counter()
    value = fn()
    return value, (perf_counter()-t)*1000


def measure(r, txs, digest, workload):
    import duckdb
    import pyarrow as pa
    data, select_ms = elapsed(lambda: rows(r, transactions=txs))
    ts, typed_ms = elapsed(lambda: tables(data, head=r.head, journal_digest=digest))
    def native_query():
        kinds = dict(r.facts("identity"))
        counts = {}
        for oid, *_ in r.facts("revision"):
            counts[kinds[oid]] = counts.get(kinds[oid], 0)+1
        return sorted(counts.items())
    expected = native_query()
    def query_metrics(fn):
        first, cold = elapsed(fn)
        assert first == expected
        times = []
        for _ in range(9):
            value, ms = elapsed(fn)
            assert value == expected
            times.append(ms)
        return {"first_ms": cold, "warm_median_ms": statistics.median(times)}
    result = {"workload": workload, "head": r.head, "identities": len(data["identity"]), "revisions": len(data["revision"]),
              "logical_digest": logical_digest(data), "journal_digest": digest, "selection_ms": select_ms,
              "typed_table_ms": typed_ms, "native_query": query_metrics(native_query),
              "versions": {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
                           "arrow": pa.__version__, "duckdb": duckdb.__version__},
              "machine": platform.machine(), "platform": platform.platform(),
              "cpu": next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                           if line.startswith("model name")), "unknown")}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for fmt in ("arrow", "parquet"):
            raw, encode_ms = elapsed(lambda: {n: encode(t, fmt) for n, t in ts.items()})
            restored, decode_ms = elapsed(lambda: {n: decode(b, fmt) for n, b in raw.items()})
            assert all(restored[n].equals(t, check_metadata=True) for n, t in ts.items())
            with duckdb.connect(config={"threads": 1}) as con:
                if fmt == "parquet":
                    for n, b in raw.items():
                        p = tmp / f"{n}.parquet"
                        p.write_bytes(b)
                        con.read_parquet(str(p)).create_view(n)
                else:
                    for n, table in restored.items():
                        con.register(n, table)
                query = query_metrics(lambda: con.execute(SQL).fetchall())
            result[fmt] = {"bytes": sum(map(len, raw.values())), "encode_ms": encode_ms,
                           "decode_ms": decode_ms, "query": query}
        # SQLite comparison is a logical extract, not the substrate layout.
        path = tmp / "logical.sqlite"
        with sqlite3.connect(path) as con:
            def load():
                for n, vals in data.items():
                    cols = fields(n)
                    spec = ", ".join(f'"{c}" '+("INTEGER" if t in ("i","b") else "TEXT") for c,t in cols)
                    con.execute(f'CREATE TABLE "{n}" ({spec})')
                    con.executemany(f'INSERT INTO "{n}" VALUES ('+",".join("?" for _ in cols)+")",
                                    [tuple(canonical(v) if isinstance(v, list) else v for v in row) for row in vals])
                con.commit()
            _, load_ms = elapsed(load)
            query = query_metrics(lambda: con.execute(SQL).fetchall())
        result["sqlite_projection"] = {"bytes": path.stat().st_size, "load_ms": load_ms, "query": query}
    result["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--journal", type=Path, default=Path("record/transactions"))
    p.add_argument("--synthetic", type=int, choices=(128, 512))
    args = p.parse_args()
    if args.synthetic:
        with RealizationRecord() as r:
            fixture(r, args.synthetic)
            result = measure(r, (), None, f"synthetic-{args.synthetic}")
    else:
        with Journal(args.journal, validate=check) as j:
            result = measure(j.record, entries(args.journal), j.digest, "project")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
