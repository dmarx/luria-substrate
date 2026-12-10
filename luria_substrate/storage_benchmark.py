"""Reproducible storage workloads; synthetic data, not corpus estimates."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from .journal import Journal
from .realization import RealizationRecord, Segment
from .text import Placement
from .storage_probe import investigate


def synthetic(path, documents, words=480, *, storage="json", metrics=None):
    """Nonidentical prose-like bodies, duplicated metadata, graph, edits.

    Fixed seed and explicit IDs; text is sampled from a finite vocabulary
    and deliberately does not model actual corpus compression entropy.
    """
    rng = random.Random(731)
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    vocabulary = ["".join(rng.choices(alphabet, k=rng.randrange(4, 13)))
                  for _ in range(2048)]
    def id(*parts):
        return str(uuid5(NAMESPACE_URL, "luria-storage-fixture/" + "/".join(map(str, parts))))
    total = 0
    with RealizationRecord(path, storage=storage) as r:
        if metrics is not None:
            r._store.db.execute("PRAGMA wal_autocheckpoint=0")
            r._store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        start = perf_counter()
        tx = r.transaction(actor="benchmark", reason="synthetic document graph")
        typ = tx.define_type(object_id=id("type"), code="DOC")
        field = tx.define_field("json", object_id=id("field"))
        active = tx.create("term", object_id=id("term"))
        predicate = tx.define_predicate(object_id=id("predicate"), source_types=[typ], target_types=[typ])
        ids = []
        for i in range(documents):
            body = f"# Document {i}\n\n" + " ".join(rng.choices(vocabulary, k=words)) + "\n"
            metadata = {"title": f"Document {i}", "tags": ["system", "experiment"],
                        "summary": body[15:215], "version": 1}
            header = "---\n" + json.dumps(metadata) + "\n---\n"
            text = header + body
            total += len(text.encode("utf-8"))
            fragment = tx.fragment(text, object_id=id("fragment", i),
                                   authors=["fixture"], source=f"fixture:{i}")
            doc = tx.composition([Placement(id("placement", i), fragment, len(header), len(text))],
                                 object_id=id("doc", i), code=f"DOC-{i:06}",
                                 type_id=typ, standing=active,
                                 properties={field: {"authored": metadata, "interpreted": metadata}})
            ids.append(doc)
        for i in range(1, documents):
            tx.relate(ids[i], predicate, ids[i-1], object_id=id("edge", i, 0))
            if i >= 3:
                tx.relate(ids[i], predicate, ids[i-3], object_id=id("edge", i, 1))
        staged = perf_counter()
        tx.commit(strict=True)
        if metrics is not None:
            metrics["cold_stage_seconds"] = staged - start
            metrics["cold_commit_seconds"] = perf_counter() - staged
            metrics["cold_wal_bytes"] = Path(str(path)+"-wal").stat().st_size
            metrics["warm_commits"] = []
        for i in range(0, documents, max(1, documents//8)):
            if metrics is not None:
                r._store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            t0 = perf_counter()
            tx = r.transaction(actor="benchmark", reason="small local edit")
            tx.replace_range(ids[i], 2, 10, "Revised document")
            result = tx.commit(strict=True)
            if metrics is not None:
                metrics["warm_commits"].append({
                    "seconds": perf_counter()-t0,
                    "wal_bytes": Path(str(path)+"-wal").stat().st_size,
                    "evaluated": sum(s.evaluated for s in result.operators.values()),
                })
    return total


def summary(label, report):
    base = report["vacuumed_baseline"]
    result = {
        "workload": label, "original_bytes": report["physical"]["database_bytes"],
        "vacuumed_bytes": base["database_bytes"],
        "variants": {n: {"bytes": v["database_bytes"], "ratio": round(v["ratio"], 4),
                          "top_objects": [[obj, data["bytes"]] for obj, data in
                                          sorted(v["objects"].items(), key=lambda item: -item[1]["bytes"])[:5]]}
                     for n, v in report["variants"].items()},
        "synthetic_source_bytes": report.get("synthetic_source_bytes"),
        "top_objects": [[name, v["bytes"], v["overflow_bytes"]]
                        for name, v in sorted(base["objects"].items(),
                                              key=lambda item: -item[1]["bytes"])[:12]],
        "tuple_occurrence_bytes": report["logical"]["tuple_occurrences_bytes"],
        "distinct_tuple_bytes": report["logical"]["distinct_tuple_bytes"],
        "scalar_occurrence_bytes": report["logical"]["scalar_occurrences_bytes"],
        "distinct_scalar_bytes": report["logical"]["distinct_scalar_bytes"],
        "log_delta_bytes": report["logical"]["commit_log"]["encoded_delta_bytes"],
    }
    return result


def run(*, pilot=None, journal=Path("record/transactions"), sizes=(32, 128, 512), words=480):
    reports = {}
    with tempfile.TemporaryDirectory(prefix="luria-storage-workloads-") as tmp:
        root = Path(tmp)
        empty = root / "empty.db"
        with RealizationRecord(empty):
            pass
        reports["empty"] = investigate(empty)
        dogfood = root / "dogfood.db"
        with Journal(journal) as j:
            j.materialize(dogfood)
        reports["dogfood"] = investigate(dogfood)
        if pilot is not None:
            reports["real-pilot"] = investigate(pilot)
        for n in sizes:
            path = root / f"synthetic-{n}.db"
            source_bytes = synthetic(path, n, words)
            result = investigate(path)
            result["synthetic_source_bytes"] = source_bytes
            result["synthetic_documents"] = n
            reports[f"synthetic-{n}"] = result
    return {"sqlite_version": __import__("sqlite3").sqlite_version,
            "synthetic_words_per_document": words,
            "summaries": [summary(label, report) for label, report in reports.items()],
            "reports": reports}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot", type=Path)
    p.add_argument("--journal", type=Path, default=Path("record/transactions"))
    p.add_argument("--sizes", nargs="+", type=int, default=[32, 128, 512])
    p.add_argument("--words", type=int, default=480)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    if min(args.sizes) < 1 or args.words < 1:
        p.error("positive workload sizes required")
    result = run(pilot=args.pilot, journal=args.journal, sizes=args.sizes, words=args.words)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["summaries"], indent=2))


if __name__ == "__main__":
    main()
