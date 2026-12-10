"""Bounded native Nucleation benchmark. Run each measurement in a fresh process."""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import platform
import re
import resource
import sqlite3
import sys
import tempfile
from time import perf_counter

from .import_projection import ImportRecord
from .native_import import _id, _oracle, import_sample, native_held, read_sample, recover_source
from .source_cache import pack
from .text import Placement

SOURCE_REF = "44ca87077b4f7766f425fb6334bf59cd4f77aa4b"
READER_REF = "6a9d836918445dae08bdeeaad90b2daa9b8c6bb8"
CORE = (
    "ADR-048", "LEAD-001", "LIT-001", "LIT-022", "NOTE-001", "QUESTION-493",
    "CASE-006", "SYNTHESIS-050",
)
EXPANDED = CORE + (
    "ADR-004", "ADR-061", "ARG-001", "ARG-319", "CASE-165", "CLAIM-057",
    "CLAIM-478", "CLAIM-1993", "DISTINCTION-015", "LEAD-148", "LIT-392",
    "NOTE-322", "QUESTION-281", "TERM-017", "THEORY-043", "THEORY-2641",
)
SAMPLES = {"core": CORE, "expanded": EXPANDED}
SOURCE_DIGESTS = {
    "core": "5e4fa979710ead0b1fa79e547566378225011826dd08f1253e93faca72c2b84d",
    "expanded": "03a9fe38316bc569f54b872bfd7cccad663ca0173b2749e26993d81401e7d952",
}
CONFIG_DIGEST = "b619028f5e94ccc1e1c87fbb7cbc8c12869d9b146cd420cec7d64bdbe094159d"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(rows):
    data = json.dumps(rows, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def logical_digest(record):
    collections = json.loads(record._store.logical_manifest)["collections"]
    return digest({name: sorted(record.facts(name)) for name, _ in collections})


def _timed(operation):
    start = perf_counter()
    value = operation()
    return value, perf_counter() - start


def _wal(path):
    wal = path.with_name(path.name + "-wal")
    return wal.stat().st_size if wal.exists() else 0


def _checkpoint(db):
    require(db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0,
            "WAL checkpoint was busy")


def _read_batch(record, ids):
    return [(record.get(oid).payload, record.realize(oid).text) for oid in ids]


def _source_check(record, sample, expected):
    materials = []
    for code, doc in sorted(sample.docs.items()):
        raw, authored = recover_source(record, code)
        require(raw == doc.raw and pack(authored) == pack(doc.authored),
                f"source round trip differs: {code}")
        materials.append((doc.path, hashlib.sha256(raw).hexdigest()))
    require(native_held(record) == expected, "held rows differ from upstream Clingo")
    return digest(materials)


def _pool_rows(db):
    return {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("tuple_pool", "atom_pool")
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name = ?", (table,)).fetchone()}


def _read_workloads(reader, ids):
    baseline, cold = _timed(lambda: _read_batch(reader, ids))
    timings = {}
    for name, working_set in (("hot_4", ids[:4]), ("all", ids)):
        measured = []
        for _ in range(5):
            result, duration = _timed(lambda: _read_batch(reader, working_set))
            require(result == baseline[:len(working_set)], "warm read differs")
            measured.append(duration)
        timings[name] = measured
    cache = reader._store
    occupancy = None
    if cache._optimize:
        occupancy = {
            name: {"bytes": part.bytes, "budget_bytes": part.budget}
            for name, part in (("tokens", cache._read_tokens), ("decoded", cache._read_decoded))
        }
    return {"first_all_seconds": cold, "warm_seconds": timings, "cache": occupancy}


def _source_search(record, sample):
    # Compare every matching composition and span to an independent scan
    # for one common ASCII token in the exact imported body.
    pattern = re.compile(r"(?<![^\W_])the(?![^\W_])", re.IGNORECASE)
    expected = {}
    for code, doc in sample.docs.items():
        spans = tuple(match.span() for match in pattern.finditer(doc.text[doc.body_start:]))
        if spans:
            expected[record.resolve(code)] = spans
    timings = []
    for _ in range(5):
        hits, elapsed = _timed(lambda: record.search("the", kind="composition", limit=len(sample.docs)))
        require({hit.target: hit.selection.intervals for hit in hits} == expected,
                "FTS differs from the independent source scan")
        timings.append(elapsed)
    return {"term": "the", "documents": len(expected),
            "spans": sum(len(spans) for spans in expected.values()), "seconds": timings}


def _assert_search(record, query, expected_id, offset):
    hits = record.search(query, kind="composition")
    require([(h.target, record.read_selection(h.selection)) for h in hits] ==
            [(expected_id, (query,))], "FTS selection differs")
    require(hits[0].selection.intervals == ((offset, offset + len(query)),), "FTS offset differs")
    return hits


def _mutations(reader, writer, path, sample, held):
    # Churn the longest selected source. Preserve its original placements
    # while replacing the synthetic suffix across six consecutive edits.
    doc = max(sample.docs.values(), key=lambda doc: (len(doc.raw), doc.code))
    target = reader.resolve(doc.code)
    original = reader.realize(target).text
    pieces = [Placement(*row) for row in reader.get(target).data["text"]["pieces"]]
    rows = []
    markers = [f"nucbenchmarkphase{number}" for number in range(1, 7)]
    require(not any(reader.search(marker, kind="composition") for marker in markers),
            "benchmark search token already exists")

    def write(index):
        marker = markers[index]
        suffix = "\n" + marker + "\n"
        tx = writer.transaction(actor="benchmark", reason="Replace a disposable text suffix")
        fragment = tx.fragment(suffix, object_id=_id("benchmark", "fragment", marker))
        placement = Placement(_id("benchmark", "placement", marker), fragment, 0, len(suffix))
        tx.revise_composition(target, [*pieces, placement])
        commit, duration = _timed(tx.commit)
        rows.append({"kind": "edit", "pinned_reader": index < 2,
                     "commit_seconds": duration, "wal_bytes": _wal(path),
                     "operator_evaluations": sum(stats.evaluated for stats in commit.operators.values()),
                     "held_evaluations": commit.operators["import_held"].evaluated})

    with reader.snapshot() as head:
        require(head == 1, "expected a fresh import")
        for index in range(2):
            write(index)
            require(reader.head == head and reader.realize(target).text == original
                    and not reader.search(markers[index], kind="composition"),
                    "pinned reader observed external commit")
    for index in range(1, len(markers)):
        if index > 1:
            write(index)
        require(reader.head == index + 2
                and reader.realize(target).text == original + "\n" + markers[index] + "\n",
                "reader did not refresh after external commit")
        _assert_search(reader, markers[index], target, len(original) + 1)
        require(not reader.search(markers[index - 1], kind="composition"), "old FTS hit survived")
    require(native_held(reader) == held, "local text edits changed held rows")

    # Recompute the independent oracle with one normalized reference removed,
    # then restore that same asserted relation and compare the complete result.
    relation = sorted(reader.facts("asserted_relation"))[0]
    source, predicate, target_id, assertion = relation
    spec = reader.get(predicate).data["properties"][reader.resolve("@legacy/field/legacy-predicate")]
    reference = (reader.get(source).data["code"], spec["field"], reader.get(target_id).data["code"])
    require(reference in sample.references, "assertion has no source row")
    changed = _oracle(replace(sample, references=sample.references - {reference}))
    require(changed != held, "reference chosen for mutation makes no observable difference")
    for action, outcome in (("withdraw", changed), ("restore", held)):
        tx = writer.transaction(actor="benchmark", reason=f"{action} a disposable assertion")
        getattr(tx, action)(assertion)
        commit, duration = _timed(tx.commit)
        require(native_held(reader) == outcome, f"Clingo parity failed after {action}")
        rows.append({"kind": action, "commit_seconds": duration, "wal_bytes": _wal(path),
                     "operator_evaluations": sum(stats.evaluated for stats in commit.operators.values()),
                     "held_evaluations": commit.operators["import_held"].evaluated})
    return rows, markers[-1], target, len(original) + 1


def measure(root, tier, storage):
    sample, read_seconds = _timed(lambda: read_sample(
        root, namespace="dmarx/Nucleation", source_ref=SOURCE_REF, codes=SAMPLES[tier]))
    require(sample.config_hash == CONFIG_DIGEST, "configuration differs from the pinned source")
    held = _oracle(sample)
    result = {
        "tier": tier, "storage": storage, "source_ref": SOURCE_REF, "reader_ref": READER_REF,
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
        "platform": platform.platform(), "source_read_seconds": read_seconds,
        "config_digest": sample.config_hash, "source_documents": len(sample.universe),
        "normalized_field_rows": len(sample.values),
        "strata": [{"code": code, "scheme": doc.scheme, "bytes": len(doc.raw),
                    "references": sum(row[0] == code for row in sample.references),
                    "standing": doc.standing, "has_formerly": "formerly" in doc.authored,
                    "null_fields": sorted(str(key) for key, value in doc.authored.items() if value is None),
                    "list_fields": sorted(str(key) for key, value in doc.authored.items()
                                          if isinstance(value, list))}
                   for code, doc in sorted(sample.docs.items())],
    }
    with tempfile.TemporaryDirectory(prefix="nucleation-native-") as tmp:
        path = Path(tmp) / "record.db"
        with ImportRecord(path, storage=storage) as writer:
            db = writer._store.db
            db.execute("PRAGMA wal_autocheckpoint=0")
            _checkpoint(db)
            report, result["import_seconds"] = _timed(lambda: import_sample(writer, sample))
            require(not report["native_findings"], "unexpected findings on the pinned sample")
            result["reference_states"] = report["reference_states"]
            result["projection_gaps"] = {
                scheme: spec["projection_gaps"] for scheme, spec in report["contract_mapping"].items()
                if spec["projection_gaps"]
            }
            result["import_wal_bytes"] = _wal(path)
            _checkpoint(db)
            result["initial_bytes"] = path.stat().st_size
            result["initial_digest"] = logical_digest(writer)
            result["initial_pool_rows"] = _pool_rows(db)
            with ImportRecord(path, storage=storage) as reader:
                ids = [reader.resolve(code) for code in sorted(sample.docs)]
                result["reads"] = _read_workloads(reader, ids)
                result["source_digest"] = _source_check(reader, sample, held)
                require(result["source_digest"] == SOURCE_DIGESTS[tier],
                        "selected source files differ from the pinned sample")
                result["source_search"] = _source_search(reader, sample)
                churn, marker, target, offset = _mutations(reader, writer, path, sample, held)
                result["mutations"] = churn
                result["search_seconds"] = [
                    _timed(lambda: reader.search(marker, kind="composition"))[1] for _ in range(10)]
                _assert_search(reader, marker, target, offset)
                result["final_digest"] = logical_digest(reader)
            _checkpoint(db)
            result["final_bytes"] = path.stat().st_size
            result["final_pool_rows"] = _pool_rows(db)

        def reopen():
            with ImportRecord(path, storage=storage) as record:
                return record.head, record.realize(target).text

        (head, text), result["reopen_seconds"] = _timed(reopen)
        require(head == 9 and text[offset:].strip() == marker, "reopen did not retain final edit")
        with ImportRecord(path, storage=storage) as record:
            require(logical_digest(record) == result["final_digest"], "reopen changed logical state")
            require(_source_check(record, sample, held) == result["source_digest"],
                    "reopen changed source evidence")
            _assert_search(record, marker, target, offset)
            require(record._store.db.execute("PRAGMA integrity_check").fetchone() == ("ok",),
                    "SQLite integrity check failed")
    result["held_rows"] = sorted(held)
    result["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--tier", choices=SAMPLES, required=True)
    parser.add_argument("--storage", choices=("json", "compact", "interned"), required=True)
    args = parser.parse_args(argv)
    if sys.platform != "linux":
        parser.error("the benchmark reports Linux ru_maxrss in KiB")
    print(json.dumps(measure(args.source, args.tier, args.storage), sort_keys=True))


if __name__ == "__main__":
    main()
