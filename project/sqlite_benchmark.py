"""Paired #121 measurements on pinned logical projections. Run from the checkout."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import platform
import resource
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from luria_substrate import RealizationRecord
from luria_substrate.import_projection import ImportRecord
from luria_substrate.journal import entries, stage_entry
from luria_substrate.kernel import Collection, Reader, Store
from luria_substrate.native import PATHS, canonical
from luria_substrate.nucleation_native_benchmark import (
    CONFIG_DIGEST, EXPANDED, READER_REF, SOURCE_DIGESTS, SOURCE_REF, _oracle,
    _source_check, digest, import_sample, read_sample,
)
from luria_substrate.ontology import PATHS as ONTOLOGY_PATHS
from luria_substrate.project_record import resolve
from project.delegated_queries import WHOLE
from project.delegation_probe import oracle, scan
from project.reachability_pilot import emit, require, uid
from project.sqlite_pilot import PLANS, Review, read_views, review_plan, staged, union_plan


BASE = {"current": 5, "classification": 2, "asserted_edge": 3, "ontology_live": 2}
ACCESS = [p for p in PATHS + ONTOLOGY_PATHS
          if p.name in ("outgoing", "current_of", "ontology_live_of", "type_members")]


def export(record, codes, path, **metadata):
    spec = Review(*(resolve(record, x) for x in codes))
    live, edges = scan(record)
    require(record.facts("asserted_edge"), edges, "direct assertions")
    roots = sorted(x for _, x in record.lookup("type_members", (spec.root_type,)))
    gap_count = sum(len(oracle(live, edges, **spec.params(x))) for x in roots)
    data = {k: sorted(map(list, record.facts(k))) for k in BASE}
    path.write_text(canonical(dict(spec=asdict(spec), data=data)))
    emit(corpus=path.name, roots=len(roots), original_gaps=gap_count, codes=codes,
         rows={k: len(v) for k, v in data.items()}, projection=digest(data), **metadata)


def prepare(directory, nucleation):
    directory.mkdir(exist_ok=True, parents=True)
    prefix = entries("record/transactions")[:109]
    require(len(prefix), 109, "missing history")
    with RealizationRecord(**union_plan()) as r:
        for entry in prefix:
            stage_entry(r, entry.data).commit()
        binding = resolve(r, "QUERY-COMMITMENTS")
        compiled, = [json.loads(raw) for oid, status, raw in r.facts("pilot_union")
                     if oid == binding and status == "ok"]
        require(compiled, r.query_result(binding), "commitment union")
        export(r, ["DECISION", "depends-on", "evidence"], directory / "project",
               journal=prefix[-1].digest, union_members=len(compiled["members"]))
    sample = read_sample(nucleation.resolve(), namespace="dmarx/Nucleation",
                         source_ref=SOURCE_REF, codes=EXPANDED)
    require(sample.config_hash, CONFIG_DIGEST, "Nucleation configuration")
    with ImportRecord() as r:
        import_sample(r, sample)
        fingerprint = _source_check(r, sample, _oracle(sample))
        require(fingerprint, SOURCE_DIGESTS["expanded"], "Nucleation sample")
        export(r, ["ARG", "@legacy/predicate/ARG/concludes", "@legacy/predicate/CLAIM/grounds"],
               directory / "nucleation", source=SOURCE_REF, reader=READER_REF,
               documents=len(sample.docs), source_digest=fingerprint)


class CountDomains(Store):
    """Separate pass. Only partition discovery uses these paths in this plan."""
    def lookup(self, path, key=()):
        rows = super().lookup(path, key)
        if path in self.domains:
            self.scans.append((path, len(rows)))
        return rows


def explain(store, spec, roots):
    args = spec.params(roots[0])
    snapshot = staged(Reader(store, ("pilot_current", "pilot_edges")), spec, roots, explain=True)
    with sqlite3.connect(":memory:") as db:
        db.create_function("is_live", 1, bool)
        db.create_function("live_revision", 1, int)
        db.create_function("targets", 2, lambda x, p: "[]")
        sql = WHOLE.format(links="json_each(targets(r.id, :depends))",
                           witnesses="json_each(targets(r.id, :evidence))")
        keyed = [r[-1] for r in db.execute("EXPLAIN QUERY PLAN " + sql, args)]
    db.close()
    return dict(snapshot=snapshot, keyed=keyed)


def trial(path, mode, instrument, database):
    payload = json.loads(path.read_text())
    spec = Review(**payload["spec"])
    data = payload["data"]
    inputs = {(name, tuple(row)) for name, rows in data.items() for row in rows}
    roots = sorted(x for typ, x in data["classification"] if typ == spec.root_type)
    live = {x: n for x, _, n, _, raw in data["current"] if not json.loads(raw)["withdrawn"]}
    edges = set(map(tuple, data["asserted_edge"]))
    # Extra nodes isolate each perturbation from historical evidence. These are
    # synthetic projection deltas, never writes to either native source.
    premise, source = uid(1), uid(2)
    for x in (premise, source):
        require(any(row[0] == x for row in data["current"]), False, "fixture ID collision")
        live[x] = 1
        inputs.add(("current", (x, "entity", 1, 1, canonical(dict(withdrawn=False, successors=[])))))
        inputs.add(("ontology_live", (x, "entity")))

    plan = review_plan(spec, mode)
    cls = CountDomains if instrument else Store
    start = perf_counter_ns()
    store = cls(database, [Collection(k, n) for k, n in BASE.items()] + plan["collections"],
                ACCESS + plan["paths"], plan["operators"])
    with store:
        if instrument:
            store.domains = {op.domain.path for op in plan["operators"] if op.domain}
            store.scans = []
        store.apply(added=inputs, actor="pilot", reason="load projections")
        result = dict(setup_ns=perf_counter_ns() - start, steps=[])
        if instrument and mode == "bulk":
            result["explain"] = explain(store, spec, roots)

        def check():
            expected = [(r, "ok", sorted(oracle(live, edges, **spec.params(r)))) for r in roots]
            require(read_views(store, roots), expected, "ordered results")
            parents = {}
            for root, _, members in expected:
                for pair in members:
                    parents.setdefault(pair, []).append(root)
            require(store.facts("pilot_count"),
                    {(x, n, len(rs), canonical(rs)) for (x, n), rs in parents.items()}, "counts")

        check()
        evidence = {(premise, spec.evidence, source)}
        for share in (1, len(roots)):
            links = {(r, spec.depends, premise) for r in roots[:share]}
            for demand in (1, len(roots)):
                selected = roots[:demand]
                for step, change, insert in (("link", links, True), ("support", evidence, True),
                                             ("retract", evidence, False), ("unlink", links, False)):
                    if instrument:
                        store.scans.clear()
                    delta = [("asserted_edge", row) for row in change]
                    start = perf_counter_ns()
                    commit = store.apply(added=delta if insert else (), removed=() if insert else delta,
                                         actor="pilot", reason=step)
                    committed = perf_counter_ns()
                    first = read_views(store, selected)
                    read = perf_counter_ns()
                    repeat = read_views(store, selected)
                    end = perf_counter_ns()
                    info = dict(share=share, demand=demand, edit=step)
                    if instrument:
                        info.update(scans=list(store.scans),
                                    evaluated={k: v.evaluated for k, v in commit.operators.items()},
                                    removed={k: v.removed for k, v in commit.operators.items()})
                    else:
                        info.update(commit=committed-start, first=read-committed, repeat=end-read)
                    require(first, repeat, "repeated reads")
                    (edges.update if insert else edges.difference_update)(change)
                    check()
                    result["steps"].append(info)
        wal = Path(str(database) + "-wal")
        result["wal_bytes"] = wal.stat().st_size if wal.exists() else 0
    result["db_bytes"] = database.stat().st_size
    result["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    emit(**result)


def benchmark(directory, rounds):
    emit(python=platform.python_version(), sqlite=sqlite3.sqlite_version,
         system=platform.platform(), rounds=rounds, unit="ns",
         files={p.name: sha256(p.read_bytes()).hexdigest() for p in
                Path("project").glob("sqlite_*.py")})
    # Williams design for five arms. Reverse alternate blocks to balance
    # ordered neighbors. Each arm occupies every position once per block.
    offsets = (0, 1, -1, 2, -2)
    require(len(PLANS), len(offsets), "counterbalancing design")
    for block in range(-1, rounds):
        for i in range(1 if block == -1 else len(PLANS)):
            for corpus in ("project", "nucleation"):
                path = directory / corpus
                for position, offset in enumerate(offsets if block % 2 == 0 else offsets[::-1]):
                    mode = PLANS[(i + offset) % len(PLANS)]
                    cmd = [sys.executable, "-m", "project.sqlite_benchmark", "trial", str(path), mode]
                    if block < 0:
                        cmd.append("--instrument")
                    sample = json.loads(subprocess.check_output(cmd))
                    emit(corpus=corpus, mode=mode, block=block, pair=i, position=position, **sample)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    prep = actions.add_parser("prepare")
    prep.add_argument("directory", type=Path)
    prep.add_argument("nucleation", type=Path)
    bench = actions.add_parser("measure")
    bench.add_argument("directory", type=Path)
    bench.add_argument("rounds", type=int)
    worker = actions.add_parser("trial")
    worker.add_argument("path", type=Path)
    worker.add_argument("mode", choices=PLANS)
    worker.add_argument("--instrument", action="store_true")
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.directory, args.nucleation)
    elif args.action == "measure":
        if args.rounds < 1:
            parser.error("rounds must be positive")
        benchmark(args.directory, args.rounds)
    else:
        with TemporaryDirectory() as tmp:
            trial(args.path, args.mode, args.instrument, Path(tmp) / "trial.db")
