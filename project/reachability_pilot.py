"""Run the isolated query experiment. See reports/query-reachability.md."""
import argparse
from hashlib import sha256
from itertools import count, permutations, product
import json
from pathlib import Path
import platform
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from uuid import UUID

from luria_substrate import RealizationRecord
from luria_substrate.journal import entries, stage_entry
from luria_substrate.kernel import Collection, FORMATS, Operator, Reader
from luria_substrate.project_record import resolve
from project.query_reachability import ENGINES, READS, select


def emit(**row):
    print(json.dumps(row, sort_keys=True), flush=True)


def require(actual, expected, label):
    if actual != expected:
        raise AssertionError((label, actual, expected))


def uid(i):
    return str(UUID(int=i))


ROOT, PRED = uid(1), uid(2)
MODES = tuple(product(("incoming", "outgoing"), (False, True)))


def oracle(record, root, predicate, direction, recursive):
    """Full scan of current payloads, ignoring every membership and adjacency index."""
    live = {}
    for oid, kind, _, _, payload in record.facts("current"):
        data = json.loads(payload)
        if not data["withdrawn"]:
            live[oid] = kind, data
    types = {oid for oid, (kind, _) in live.items() if kind == "type"}
    if root not in types or predicate not in live or live[predicate][0] != "predicate":
        return None
    pairs = set()
    for kind, data in live.values():
        if kind == "relation":
            a, p, b = data["relation"]
            if p == predicate and a in types and b in types:
                pairs.add((b, a) if direction == "incoming" else (a, b))
    reached = {root}
    while True:
        following = reached | {b for a, b in pairs if a in reached}
        if following == reached or not recursive:
            break
        reached = following
    following.remove(root)
    return sorted(following), sorted(oid for oid, (_, d) in live.items()
                                     if d["type_id"] in following)


def plan():
    # Single partition per selector, fixed parameters for this disposable plan.
    for engine in ENGINES:
        for direction, recursive in MODES:
            name = f"{engine.__name__}_{direction}_{'closure' if recursive else 'direct'}"

            def evaluate(key, reader, f=engine, d=direction, transitive=recursive):
                result = select(reader, f, ROOT, PRED, d, transitive)
                return {(json.dumps(result),)}

            yield Operator(name, name, READS, evaluate)


def transaction(record, reason):
    return record.transaction(actor="reachability pilot", reason=reason)


def verify(path, storage):
    ops = tuple(plan())
    by_mode = dict(zip(product(ENGINES, MODES), ops, strict=True))

    def open_record():
        return RealizationRecord(path, storage=storage, operators=ops,
                                 collections=[Collection(op.output, 1) for op in ops])

    def compare(record, step, commit=None):
        counts = []
        for direction, recursive in MODES:
            mode = direction, recursive
            expected = oracle(record, ROOT, PRED, *mode)
            keys = []
            work = []
            for engine in ENGINES:
                op = by_mode[engine, mode]
                label = storage, step, op.name
                require(record.facts(op.output), {(json.dumps(expected),)}, label)
                reader = Reader(record, READS)
                require(select(reader, engine, ROOT, PRED, *mode), expected, label)
                keys.append(reader.dependencies)
                if commit:
                    work.append(commit.operators[op.name].evaluated)
            require(keys, [keys[0]] * len(keys), (step, mode, "read keys"))
            if commit:
                require(work, [work[0]] * len(work), (step, mode, "work"))
                counts.append(work[0])
        return counts

    history = {}

    def apply(tx, step, counts):
        actual = compare(record, step, tx.commit())
        require(actual, counts, step)
        history[step] = actual

    none = [0, 0, 0, 0]
    all_modes = [1, 1, 1, 1]
    incoming = [1, 1, 0, 0]
    nested = [0, 1, 0, 0]
    with open_record() as record:
        tx = transaction(record, "empty root with disconnected types")
        tx.define_type(object_id=ROOT)
        tx.define_predicate(object_id=PRED)
        a, b, c, other = [tx.define_type() for _ in range(4)]
        tx.create(type_id=ROOT)
        tx.create(type_id=c)
        apply(tx, "empty", all_modes)

        tx = transaction(record, "new empty adjacent type")
        first = tx.relate(a, PRED, ROOT)
        apply(tx, "empty subtype", incoming)
        tx = transaction(record, "second independent assertion")
        second = tx.relate(a, PRED, ROOT)
        apply(tx, "duplicate support", none)
        tx = transaction(record, "edge remains")
        tx.withdraw(first)
        apply(tx, "one support remains", none)
        tx = transaction(record, "outside reachable component")
        tx.relate(other, PRED, b)
        tx.create(type_id=other)
        apply(tx, "disconnected", none)

        # Validation sees new members. Rejection must leave the negative read
        # intact across reopen, so a later first member wakes the same queries.
        before = record.head
        tx = transaction(record, "reject first member and a new path")
        tx.create(type_id=a)
        tx.relate(c, PRED, a)

        class Rejected(Exception):
            pass

        def reject(candidate):
            compare(candidate, "candidate")
            raise Rejected

        try:
            tx.commit(validate=reject)
        except Rejected:
            require(record.head, before, "rollback")
        else:
            raise AssertionError("accepted rejected transaction")
        compare(record, "rollback")

    with open_record() as record:
        compare(record, "reopen")
        tx = transaction(record, "rolled back path must be forgotten")
        tx.create(type_id=c)
        apply(tx, "unreachable member", none)
        tx = transaction(record, "first member after reopen")
        member = tx.create(type_id=a)
        apply(tx, "first member", incoming)
        tx = transaction(record, "last member disappears")
        tx.withdraw(member)
        apply(tx, "empty again", incoming)
        tx = transaction(record, "repopulate")
        tx.restore(member)
        apply(tx, "restore member", incoming)
        tx = transaction(record, "two hops")
        tx.relate(c, PRED, a)
        apply(tx, "nested edge", nested)
        tx = transaction(record, "second path through b")
        tx.relate(b, PRED, ROOT)
        tx.relate(c, PRED, b)
        apply(tx, "diamond", incoming)
        tx = transaction(record, "retire a while c remains reachable via b")
        tx.withdraw(a)
        apply(tx, "retired", incoming)
        tx = transaction(record, "assertion survives retirement")
        tx.restore(a)
        apply(tx, "restored", incoming)
        tx = transaction(record, "cycle containing the root")
        tx.relate(ROOT, PRED, c)
        apply(tx, "cycle", [0, 1, 1, 1])
        tx = transaction(record, "last support for a to root")
        tx.withdraw(second)
        apply(tx, "last support", [1, 1, 0, 1])
        tx = transaction(record, "non-type target")
        tx.relate(ROOT, PRED, tx.create())
        apply(tx, "non-type", [0, 0, 1, 1])
        for oid, name in [(ROOT, "root"), (PRED, "predicate")]:
            tx = transaction(record, "unavailable input")
            tx.withdraw(oid)
            apply(tx, "withdraw " + name, all_modes)
            tx = transaction(record, "available input")
            tx.restore(oid)
            apply(tx, "restore " + name, all_modes)
    emit(storage=storage, evaluated_per_engine=history, modes=MODES,
         rollback_and_reopen="passed")


def snapshot():
    # Pin the historical comparison even after new journal entries land.
    prefix = entries(Path("record/transactions"))[:107]
    require(len(prefix), 107, "historical journal length")
    with RealizationRecord() as record:
        for entry in prefix:
            stage_entry(record, entry.data).commit()
        root = resolve(record, "COMMITMENT")
        predicate = resolve(record, "conceptual-subtype-of")
        saved = record.query_result(resolve(record, "QUERY-COMMITMENTS"))["members"]
        args = root, predicate, "incoming", True
        expected = oracle(record, *args)
        require(expected[0], sorted(resolve(record, x) for x in ("GOAL", "REQUIREMENT")), "types")
        require(expected[1], sorted(saved), "historical membership")
        for engine in ENGINES:
            require(select(Reader(record, READS), engine, *args), expected, engine.__name__)
        emit(head=record.head, journal=prefix[-1].digest, members=len(saved),
             member_digest=sha256(json.dumps(sorted(saved)).encode()).hexdigest())


def measure(sizes, rounds):
    import clingo
    emit(python=platform.python_version(), sqlite=sqlite3.sqlite_version,
         clingo=clingo.__version__, platform=platform.platform(), rounds=rounds,
         files={p.name: sha256(p.read_bytes()).hexdigest() for p in
                (Path(__file__), Path(__file__).with_name("query_reachability.py"))})
    params = PRED, "incoming", True
    with RealizationRecord() as record:
        # Disjoint roots keep all cases on the same warm Store.
        tx = transaction(record, "chains and stars with one member per reachable type")
        tx.define_predicate(object_id=PRED)
        cases = []
        ids = map(uid, count(3))
        for size, shape in product(sizes, ("chain", "star")):
            root = parent = tx.define_type(object_id=next(ids))
            for _ in range(size):
                node = tx.define_type(object_id=next(ids))
                tx.create(type_id=node, object_id=next(ids))
                tx.relate(node, PRED, parent, object_id=next(ids))
                if shape == "chain":
                    parent = node
            cases.append((root, size, shape))
        tx.commit()
        expected = {}
        for root, size, shape in cases:
            expected[root] = oracle(record, root, *params)
            require(tuple(map(len, expected[root])), (size, size), shape)
            for engine in ENGINES:
                reader = Reader(record, READS)
                require(select(reader, engine, root, *params), expected[root], shape)
                emit(size=size, shape=shape, engine=engine.__name__, keys=len(reader.dependencies))
        for block in range(rounds):
            for order in permutations(ENGINES):
                for root, size, shape in cases:
                    times = {}
                    for engine in order:
                        reader = Reader(record, READS)
                        start = perf_counter_ns()
                        actual = select(reader, engine, root, *params)
                        times[engine.__name__] = perf_counter_ns() - start
                        require(actual, expected[root], (shape, engine.__name__))
                    emit(block=block, order=list(times), shape=shape, size=size, ns=times)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "snapshot", "measure"))
    parser.add_argument("--sizes", type=int, nargs="+")
    parser.add_argument("--rounds", type=int)
    options = parser.parse_args()
    if options.action == "verify":
        with TemporaryDirectory() as tmp:
            for storage in FORMATS:
                verify(Path(tmp) / (storage + ".db"), storage)
    elif options.action == "snapshot":
        snapshot()
    else:
        if not options.sizes or min(options.sizes) < 1 or not options.rounds or options.rounds < 1:
            parser.error("measure requires positive --sizes and --rounds")
        measure(options.sizes, options.rounds)
