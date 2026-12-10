"""Differential tests for the opt-in integer-handle storage format."""
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from luria_substrate import (
    AccessPath, Collection, Domain, Operator, Store, IncompatiblePlan, StaleHead,
    RealizationRecord, Placement, Segment,
)
from luria_substrate.graph import COLLECTIONS, PATHS, OPERATORS
from luria_substrate.kernel import encode
from luria_substrate.journal import Journal, stage_entry
from luria_substrate.migration import migrate
from luria_substrate.storage_probe import TABLES, COLS


def graph(path, storage):
    return Store(path, COLLECTIONS, PATHS, OPERATORS, storage=storage)


def apply(store, added=(), removed=(), **kw):
    return store.apply(added=added, removed=removed, actor="test", reason="mutation", **kw)


def rows(store, table, roles):
    raw = store.db.execute(f"SELECT * FROM {table}")
    if store.storage == "json":
        return set(raw)
    names = dict(store.db.execute("SELECT id,name FROM symbol_pool"))
    tuples = {i: encode(store._decode_data(data))
              for i, data in store.db.execute("SELECT id,data FROM tuple_pool")}
    return {tuple((names if role == "s" else tuples)[cell]
                  for cell, role in zip(row, roles)) for row in raw}


def equal(test, a, b):
    test.assertEqual(a.head, b.head)
    test.assertEqual(a.logical_manifest, b.logical_manifest)
    for table, roles in TABLES.items():
        test.assertEqual(rows(a, table, roles), rows(b, table, roles), table)
    test.assertEqual(list(a.db.execute("SELECT * FROM commits ORDER BY revision")),
                     list(b.db.execute("SELECT * FROM commits ORDER BY revision")))
    test.assertEqual(a.base_at(a.head), b.base_at(b.head))


class CompactTests(unittest.TestCase):
    def test_randomized_graph_exact_maintenance_and_reopen(self):
        rng = random.Random(197)
        universe = ([( "type", (a, "ARG")) for a in "xyz"]
                    + [("type", (c, "CLAIM")) for c in "abcd"]
                    + [("standing", (a, "Rejected")) for a in "xyz"]
                    + [("edge", (a, rel, c)) for a in "xyz"
                       for rel in ("concludes", "rests_on") for c in "abcd"]
                    + [("edge", (a, "rests_on", b)) for a in "abcd" for b in "abcd"]
                    + [("line", (a, v)) for a in "abcd" for v in ("L", "R")])
        state = set()
        with tempfile.TemporaryDirectory() as tmp, graph(":memory:", "json") as a:
            path = Path(tmp) / "compact.db"
            for epoch in range(3):
                with graph(path, "compact") as b:
                    equal(self, a, b)
                    for _ in range(40):
                        changed = set(rng.sample(universe, rng.randint(1, 5)))
                        x = apply(a, changed-state, changed & state)
                        y = apply(b, changed-state, changed & state)
                        self.assertEqual(x, y)
                        state ^= changed
                        equal(self, a, b)
                        # Independent full rebuild, not just two incremental engines.
                        with graph(":memory:", "json") as fresh:
                            apply(fresh, state)
                            for name in a.collections:
                                self.assertEqual(b.facts(name), fresh.facts(name), name)
                    self.assertEqual(b.base_at(b.head), state)
            with self.assertRaises(IncompatiblePlan):
                graph(path, "json")

    def test_collision_empty_dependency_rollback_and_concurrent_writer(self):
        cols = (Collection("subject", 1), Collection("value", 2), Collection("out", 2))
        paths = (AccessPath("subjects", "subject", ()), AccessPath("values", "value", (0,)))
        op = Operator("op", "out", ("values",), lambda key, reader: reader.lookup("values", key),
                      Domain("subjects", (), (0,)))
        # Simulate every digest colliding, including integer/string keys.
        with patch("luria_substrate.kernel.tuple_digest", return_value=b"collision"):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "compact.db"
                with Store(path, cols, paths, (op,), storage="compact") as a:
                    apply(a, {("subject", (1,)), ("subject", ("1",))})
                    self.assertFalse(a.facts("out"))
                    count = a.db.execute("SELECT count(*) FROM tuple_pool").fetchone()[0]
                    self.assertFalse(a.lookup("values", ("never",)))
                    self.assertEqual(a.db.execute("SELECT count(*) FROM tuple_pool").fetchone()[0], count)
                    def veto(candidate):
                        self.assertEqual(candidate.facts("out"), {(1, "text")})
                        raise RuntimeError("veto")
                    with self.assertRaisesRegex(RuntimeError, "veto"):
                        apply(a, {("value", (1, "text"))}, validate=veto)
                    self.assertEqual(a.head, 1)
                    self.assertFalse(a.facts("out"))
                    self.assertEqual(a.db.execute("SELECT count(*) FROM tuple_pool").fetchone()[0], count)
                    with Store(path, cols, paths, (op,), storage="compact") as b:
                        result = apply(b, {("value", ("1", "other"))}, expected_head=1)
                        self.assertEqual(result.operators["op"].evaluated, 1)
                        with self.assertRaises(StaleHead):
                            apply(a, {("value", (1, "text"))}, expected_head=1)
                    apply(a, {("value", (1, "text"))}, expected_head=2)
                    self.assertEqual(a.facts("out"), {(1, "text"), ("1", "other")})
                    apply(a, removed={("subject", (1,))})
                    self.assertEqual(a.facts("out"), {("1", "other")})
                with Store(path, cols, paths, (op,), storage="compact") as a:
                    self.assertEqual(a.lookup("values", (1,)), {(1, "text")})
                    self.assertEqual(a.lookup("values", ("1",)), {("1", "other")})

    def test_native_journal_and_captures_across_formats(self):
        root = Path(__file__).resolve().parents[1] / "record" / "transactions"
        with Journal(root) as a, Journal(root, storage="compact") as b:
            equal(self, a.record._store, b.record._store)
            r, s = a.record, b.record
            for code in ("WORKING-CONTEXT", "OPEN-PROPOSALS"):
                self.assertEqual(r.preview(r.resolve(code)), s.preview(s.resolve(code)))
            with tempfile.TemporaryDirectory() as tmp:
                # Use the exact same resolved native commands (including IDs)
                # for both records, not two independently authored inputs.
                t = r.transaction(actor="test", reason="capture working context")
                c = t.capture(r.resolve("WORKING-CONTEXT"))
                data = {"actor": t.actor, "reason": t.reason, "expected_head": t.expected_head,
                        "commands": [{"id": oid, "operation": cmd.operation, "kind": cmd.kind,
                                      "data": __import__("json").loads(cmd.payload)}
                                     for oid, cmd in t._commands.items()]}
                self.assertEqual(t.commit(), stage_entry(s, data).commit())
                equal(self, r._store, s._store)
                self.assertEqual(r.realize(c), s.realize(c))
                self.assertEqual(r.capture_manifest(c), s.capture_manifest(c))
                self.assertEqual(r.search("counterfeit"), s.search("counterfeit"))
                self.assertEqual(s.freshness(c), "fresh")
                for candidate in (r, s):
                    old = candidate.head
                    t = candidate.transaction(actor="test", reason="veto")
                    f = t.fragment("rollback unique phrase")
                    with self.assertRaises(RuntimeError):
                        t.commit(validate=lambda _: (_ for _ in ()).throw(RuntimeError("veto")))
                    self.assertEqual(candidate.head, old)
                    self.assertIsNone(candidate.get(f))
                    self.assertFalse(candidate.search('"rollback unique phrase"'))
                equal(self, r._store, s._store)

    def test_copy_migration_roundtrip_and_reclaim_dead_pool(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst, rebuilt, back = (Path(tmp) / name for name in ("a.db", "b.db", "c.db", "d.db"))
            with RealizationRecord(src) as r:
                t = r.transaction(actor="test", reason="create")
                f = t.fragment("original phrase")
                c = t.composition([Placement.slice(f, 0, 15)])
                v = t.view([Segment.follow(c)])
                t.commit()
                t = r.transaction(actor="test", reason="capture")
                capture = t.capture(v)
                t.commit()
            report = migrate(src, dst, storage="compact")
            self.assertEqual((report.source_storage, report.target_storage), ("json", "compact"))
            with RealizationRecord(src) as a, RealizationRecord(dst, storage="compact") as b:
                equal(self, a._store, b._store)
                self.assertEqual(a.search("phrase"), b.search("phrase"))
                self.assertEqual(b.freshness(capture), "fresh")
                for i in range(4):
                    t = b.transaction(actor="test", reason="change")
                    t.replace_range(c, 0, 1, str(i))
                    t.commit()
                before = b._store.db.execute("SELECT count(*) FROM tuple_pool").fetchone()[0]
                self.assertEqual(b.freshness(capture), "stale")
            migrate(dst, rebuilt)  # same physical format by default
            with RealizationRecord(dst, storage="compact") as a, RealizationRecord(rebuilt, storage="compact") as b:
                equal(self, a._store, b._store)
                self.assertLess(b._store.db.execute("SELECT count(*) FROM tuple_pool").fetchone()[0], before)
                self.assertEqual(b.realize(capture).text, "original phrase")
                self.assertEqual(b.search("phrase"), a.search("phrase"))
            migrate(rebuilt, back, storage="json")
            with RealizationRecord(rebuilt, storage="compact") as a, RealizationRecord(back) as b:
                equal(self, a._store, b._store)
            with self.assertRaises(IncompatiblePlan):
                RealizationRecord(src, storage="compact")
            with self.assertRaises(IncompatiblePlan):
                RealizationRecord(dst)

    def test_plan_independence_and_legacy_marker(self):
        cols = (Collection("a", 1),)
        with Store(":memory:", cols, (), (), storage="compact") as db:
            apply(db, {("a", ("long" * 2000,))})
            self.assertEqual(db.db.execute("SELECT typeof(row) FROM fact").fetchone(), ("integer",))
            self.assertEqual(db.db.execute("SELECT value FROM metadata WHERE name='plan'").fetchone(),
                             ("compact-rows-v1",))
            self.assertEqual(db.facts("a"), {("long" * 2000,)})
