"""Dependency experiments for fixed review queries. See reports/delegated-queries.md."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import platform
import sqlite3
from tempfile import TemporaryDirectory

from luria_substrate import RealizationRecord
from luria_substrate.journal import entries, stage_entry
from luria_substrate.kernel import AccessPath, Collection, Domain, FORMATS, Operator, Reader
from luria_substrate.project_record import resolve
from project.delegated_queries import ENGINES, Inputs, ONE, PREMISES, bulk, sqlite
from project.reachability_pilot import emit, require, transaction, uid


READS = ("outgoing", "current_of")


def oracle(live, edges, root, depends, evidence):
    """Independent set expansion. Edges and live revisions come from raw payloads."""
    reached = {root} if root in live else set()
    while True:
        more = {y for x, p, y in edges if x in reached and p == depends and y in live}
        if more <= reached:
            break
        reached.update(more)
    covered = {x for x, p, y in edges if p == evidence and y in live}
    return {(x, live[x]) for x in reached - covered - {root}}


def scan(record):
    live, edges = {}, set()
    for oid, kind, revision, _, payload in record.facts("current"):
        data = json.loads(payload)
        if not data["withdrawn"] and not data["successors"]:
            live[oid] = revision
        if kind == "relation" and not data["withdrawn"]:
            edges.add(tuple(data["relation"]))
    return live, edges


def run(store, engine, params):
    reader = Reader(store, READS)
    result = engine(Inputs(reader), params)
    return result, reader.dependencies


# Small enough to compare every ordered pair of states, including compound edits.
OPTIONS = (("r", "d", "a"), ("r", "d", "b"), ("a", "d", "b"), ("b", "d", "a"),
           ("a", "e", "s"), ("a", "e", "t"), ("b", "e", "s"))
PARAMS = dict(root="r", depends="d", evidence="e")


class Fixture:
    """Logical lookup responses only. The separate mutation run uses actual stores."""
    def __init__(self, mask):
        bits = iter(bool(mask & (1 << i)) for i in range(len(OPTIONS) + 4))
        edges = {edge for edge in OPTIONS if next(bits)}
        s_live, t_live, b_live, b_revised = bits
        live = {"r": 1, "a": 1}
        if t_live:
            live["t"] = 1
        if s_live:
            live["s"] = 1
        if b_live:
            live["b"] = 1 + b_revised
        self.answer = oracle(live, edges, **PARAMS)
        self.rows = defaultdict(set)
        for edge in edges:
            self.rows["outgoing", edge[:2]].add(edge)
        for x in "rabst":
            payload = json.dumps(dict(withdrawn=x not in live, successors=[]))
            self.rows["current_of", (x,)].add((x, "entity", 1 + (x == "b" and b_revised), 1, payload))

    def lookup(self, path, key):
        return frozenset(self.rows.get((path, key), ()))


def exhaustive():
    fixtures = [Fixture(i) for i in range(1 << (len(OPTIONS) + 4))]
    # Each bit denotes a destination snapshot. Equality of the recorded responses
    # is the certificate that a cached answer can be reused for this transition.
    keys = set().union(*(f.rows.keys() for f in fixtures))
    responses, answers = defaultdict(int), defaultdict(int)
    for i, f in enumerate(fixtures):
        for k in keys:
            responses[k, f.lookup(*k)] |= 1 << i
        answers[frozenset(f.answer)] |= 1 << i
    all_states = (1 << len(fixtures)) - 1
    for engine in ENGINES:
        skipped = harmful = unnecessary = changed = 0
        for i, f in enumerate(fixtures):
            result, reads = run(f, engine, PARAMS)
            require(result, f.answer, (engine.__name__, i))
            equal_answer = answers[frozenset(result)]
            identical = nonempty_only = all_states
            for k in reads:
                same = responses[k, f.lookup(*k)]
                identical &= same
                if f.lookup(*k):
                    nonempty_only &= same
            require(identical & ~equal_answer, 0, ("missed change", engine.__name__, i))
            skipped += identical.bit_count()
            changed += (all_states ^ equal_answer).bit_count()
            unnecessary += (equal_answer & ~identical).bit_count()
            harmful += (nonempty_only & ~equal_answer).bit_count()
        if harmful == 0:
            raise AssertionError("empty-read control failed to discriminate")
        emit(engine=engine.__name__, states=len(fixtures), transitions=len(fixtures)**2,
             safe_reuse=skipped, changed_answer=changed, invalidated_equal_answer=unnecessary,
             missed_changes=0, missed_without_empty_reads=harmful)


def real_record():
    prefix = entries("record/transactions")[:108]
    require(len(prefix), 108, "historical head")
    with RealizationRecord() as record:
        for entry in prefix:
            stage_entry(record, entry.data).commit()
        live, edges = scan(record)
        roots = sorted(x for _, x in record.lookup("type_members", (resolve(record, "DECISION"),)))
        params = dict(depends=resolve(record, "depends-on"), evidence=resolve(record, "evidence"))
        findings = []
        totals = defaultdict(list)
        for root in roots:
            expected = oracle(live, edges, root, **params)
            for engine in ENGINES:
                result, reads = run(record, engine, dict(root=root, **params))
                require(result, expected, (engine.__name__, root))
                totals[engine.__name__].append(len(reads))
            for premise, rev in sorted(expected):
                findings.append([record.get(root).data["code"], record.get(premise).data["code"], rev])
        emit(head=record.head, digest=prefix[-1].digest, decisions=len(roots),
             roots=[record.get(x).data["code"] for x in roots], read_counts=totals, findings=findings)


def maintenance(path, storage):
    root, depends, evidence = map(uid, range(1, 4))
    params = dict(root=root, depends=depends, evidence=evidence)
    # Track distinct reads per operator invocation separately from timing.
    counts = defaultdict(list)

    def operator(name, engine, sql=None, domain=None):
        def evaluate(key, reader):
            inputs = Inputs(reader)
            args = dict(params, premise=key[0]) if key else params
            output = engine(inputs, args, sql) if sql else engine(inputs, args)
            counts[name].append(len(reader.dependencies))
            return output
        reads = ("outgoing", "ontology_live_of") if sql == PREMISES else READS
        return Operator(name, name, reads, evaluate, domain)

    ops = [operator(f.__name__, f) for f in ENGINES]

    def snapshot(key, reader):
        result = bulk(reader, params)
        counts["bulk"].append(len(reader.dependencies))
        return result

    ops.append(Operator("bulk", "bulk", ("all_current", "all_edges"), snapshot))
    ops.extend([operator("closure", sqlite, PREMISES),
                operator("per_node", sqlite, ONE, Domain("nodes", (), (0,)))])

    def open_record():
        return RealizationRecord(path, storage=storage, operators=ops,
                                 collections=[Collection(o.name, 1 if o.name == "closure" else 2)
                                              for o in ops],
                                 paths=[AccessPath("nodes", "closure", ()),
                                        AccessPath("all_current", "current", ()),
                                        AccessPath("all_edges", "asserted_edge", ())])

    def compare(record, step):
        live, edges = scan(record)
        expected = oracle(live, edges, **params)
        reachable = oracle(live, edges, root, depends, None)
        require(record.facts("closure"), {(x,) for x, _ in reachable}, (step, "closure"))
        for name in [f.__name__ for f in ENGINES] + ["per_node", "bulk"]:
            require(record.facts(name), expected, (storage, step, name))

    def apply(tx, step):
        counts.clear()
        commit = tx.commit()
        compare(record, step)
        for op in ops:
            require(commit.operators[op.name].evaluated, len(counts[op.name]), (step, op.name))
        require(counts["bulk"], [2], (step, "coarse reads"))
        emit(storage=storage, step=step, reads_by_invocation=dict(counts),
             dropped=commit.operators["per_node"].removed)

    with open_record() as record:
        tx = transaction(record, "shared descendant, cycle, and detached component")
        tx.define_predicate(object_id=depends)
        tx.define_predicate(object_id=evidence)
        tx.create(object_id=root)
        a, b, c, s, t, outside = [tx.create(object_id=uid(i)) for i in range(4, 10)]
        for x, y in ((root, a), (root, b), (a, c), (b, c), (c, a)):
            tx.relate(x, depends, y)
        apply(tx, "diamond")
        tx = transaction(record, "unreachable premise")
        tx.relate(outside, evidence, s)
        apply(tx, "outside")
        require(sum(len(v) for k, v in counts.items() if k != "bulk"), 0, "outside reevaluation")

        # Roll back both an expanded domain and an anti-join change. Exercise
        # the previously empty key after reopen to check persisted dependencies.
        class Veto(Exception):
            pass

        def reject(candidate):
            compare(candidate, "veto")
            raise Veto

        head = record.head
        tx = transaction(record, "rejected graph and evidence changes")
        tx.relate(c, evidence, s)
        tx.relate(c, depends, outside)
        try:
            tx.commit(validate=reject)
        except Veto:
            require(record.head, head, "veto")
        else:
            raise AssertionError("missing veto")
        compare(record, "rollback")

    with open_record() as record:
        compare(record, "reopen")
        tx = transaction(record, "first support after reopen")
        edge = tx.relate(c, evidence, s)
        apply(tx, "first")
        require((len(counts["closure"]), len(counts["per_node"])), (0, 1), "split")
        tx = transaction(record, "duplicate assertion")
        duplicate = tx.relate(c, evidence, s)
        apply(tx, "duplicate")
        require(sum(len(v) for k, v in counts.items() if k != "bulk"), 0, "duplicate reran")
        tx = transaction(record, "second distinct witness")
        tx.relate(c, evidence, t)
        apply(tx, "second")
        tx = transaction(record, "later witness disappears while first is live")
        tx.withdraw(t)
        apply(tx, "shadowed")
        tx = transaction(record, "no live witnesses")
        tx.withdraw(s)
        apply(tx, "none live")
        tx = transaction(record, "second witness becomes necessary")
        tx.restore(t)
        apply(tx, "second restored")
        tx = transaction(record, "retire first witness assertions")
        tx.withdraw(edge)
        tx.withdraw(duplicate)
        apply(tx, "remove first")
        tx = transaction(record, "revision-sensitive output")
        tx.revise(b, code="changed")
        apply(tx, "revision")
        require((len(counts["closure"]), len(counts["per_node"])), (0, 1), "revision split")
        tx = transaction(record, "remove reachable node")
        tx.withdraw(c)
        apply(tx, "drop node")
        tx = transaction(record, "dropped node should no longer depend on t")
        tx.withdraw(t)
        apply(tx, "detached witness")
        require(sum(len(v) for k, v in counts.items() if k != "bulk"), 0, "obsolete read")
        tx = transaction(record, "recreate partition")
        tx.restore(c)
        apply(tx, "restore node")
        tx = transaction(record, "successors do not automatically replace premises")
        tx.supersede(a, [outside])
        apply(tx, "supersede")
        tx = transaction(record, "empty domain")
        tx.withdraw(root)
        apply(tx, "withdraw root")
        tx = transaction(record, "rebuild domain")
        tx.restore(root)
        apply(tx, "restore root")


def cache_control():
    """Force the second root to reuse the first root's empty target list.

    Deliberately wrong, in disposable stores only. The same-transaction cache
    is cleared before the next edit. Both materialized answers start correct.
    """
    depends, evidence, premise, source = map(uid, range(1, 5))
    roots = (uid(5), uid(6))
    for engine in ENGINES:
        shared = {}

        def query(root, unsafe):
            def evaluate(key, reader):
                inputs = Inputs(reader)
                lookup = inputs.targets

                def reuse(x, p):
                    if (x, p) != (premise, evidence):
                        return lookup(x, p)
                    if (x, p) not in shared:
                        shared[x, p] = lookup(x, p)
                    return shared[x, p]

                if unsafe:
                    inputs.targets = reuse
                return engine(inputs, dict(root=root, depends=depends, evidence=evidence))
            return evaluate

        # Explicit operator order fixes which consumer sees a cache hit.
        ops = [Operator(name, name, READS, query(root, unsafe)) for name, root, unsafe in
               (("owner", roots[0], True), ("borrower", roots[1], True), ("fresh", roots[1], False))]
        with RealizationRecord(operators=ops, collections=[Collection(o.name, 2) for o in ops]) as record:
            tx = transaction(record, "two roots sharing a premise")
            tx.define_predicate(object_id=depends)
            tx.define_predicate(object_id=evidence)
            tx.create(object_id=premise)
            tx.create(object_id=source)
            for root in roots:
                tx.create(object_id=root)
                tx.relate(root, depends, premise)
            tx.commit()
            shared.clear()
            for op in ops:
                require(record.facts(op.output), {(premise, 1)}, "initial answer")
            tx = transaction(record, "new evidence")
            tx.relate(premise, evidence, source)
            stats = tx.commit().operators
            expected = oracle(*scan(record), roots[1], depends, evidence)
            require(expected, set(), "post-edit oracle")
            require(record.facts("fresh"), expected, "partition-local read")
            require(record.facts("owner"), expected, "cache owner")
            require(record.facts("borrower"), {(premise, 1)}, "stale borrower")
            work = {op.name: stats[op.name].evaluated for op in ops}
            require(work, dict(owner=1, borrower=0, fresh=1), "missing wakeup")
            emit(control=engine.__name__, stale_rows=len(record.facts("borrower")),
                 correct_rows=len(expected), evaluated=work)


def callback_failure():
    """An unavailable lookup cannot silently turn into a negative result."""
    class Broken(Fixture):
        def lookup(self, path, key):
            if key == ("a", "e"):
                raise RuntimeError("injected failure")
            return super().lookup(path, key)

    for engine in ENGINES:
        try:
            run(Broken(1), engine, PARAMS)
        except (sqlite3.OperationalError, RuntimeError) as exc:
            emit(injected_failure=engine.__name__, propagated=type(exc).__name__)
        else:
            raise AssertionError("engine swallowed callback failure")


if __name__ == "__main__":
    import apsw
    import clingo
    emit(python=platform.python_version(), sqlite=sqlite3.sqlite_version, clingo=clingo.__version__,
         apsw=apsw.apswversion(), apsw_sqlite=apsw.sqlitelibversion(),
         files={p.name: sha256(p.read_bytes()).hexdigest() for p in
                (Path(__file__), Path(__file__).with_name("delegated_queries.py"))})
    cache_control()
    callback_failure()
    exhaustive()
    with TemporaryDirectory() as directory:
        for storage in FORMATS:
            maintenance(Path(directory) / (storage + ".db"), storage)
    real_record()
