import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from luria_substrate import (
    Record, TextRecord, OntologyRecord, RealizationRecord, Placement,
    Selection, Segment, Collection, Operator, IncompatiblePlan, StaleHead,
)
from luria_substrate.migration import migrate, MigrationError
from luria_substrate.graph import open_graph


def tx(record, reason="test"):
    return record.transaction(actor="maintainer", reason=reason)


def authoritative(record):
    store = record._store
    return (
        store.base_at(record.head),
        tuple(store.db.execute("SELECT * FROM commits ORDER BY revision")),
    )


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_native_to_realization_preserves_history_and_identity(self):
        source, target = self.root / "native.db", self.root / "upgraded.db"
        with Record(source) as r:
            t = tx(r, "create ontology and objects")
            typ = t.create("type", code="CLAIM")
            title = t.create("field", code="title")
            active = t.create("term", code="Active")
            predicate = t.create("predicate", code="supports")
            a = t.create(code="CLAIM-001", type_id=typ, standing=active,
                         properties={title: "first"})
            b = t.create(code="CLAIM-002", type_id=typ)
            rel = t.relate(b, predicate, a)
            t.commit()
            t = tx(r, "revise claim and withdraw assertion")
            t.revise(a, code="CLAIM-003", properties={title: "second"})
            t.withdraw(rel)
            t.commit()
            before = authoritative(r)
            history = r.history(a)
        source_digest = hashlib.sha256(source.read_bytes()).hexdigest()
        report = migrate(source, target, expected_head=2)
        self.assertEqual(report.source_plan, "native")
        self.assertEqual(report.target_plan, "realization")
        self.assertEqual(report.head, 2)
        self.assertEqual(report.commits, 2)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), source_digest)
        with RealizationRecord(target) as r:
            self.assertEqual(authoritative(r), before)
            self.assertEqual(r.history(a), history)
            self.assertEqual(r.resolve("CLAIM-003"), a)
            self.assertIsNone(r.resolve("CLAIM-001"))
            self.assertFalse(r.facts("asserted_edge"))
            self.assertEqual(r.commit_info(2).reason, "revise claim and withdraw assertion")
            t = tx(r, "use new capabilities")
            f = t.fragment("hello world", type_id=typ)
            v = t.view([Segment.follow(f)])
            t.restore(rel)
            t.commit()
            self.assertEqual(r.head, 3)
            self.assertEqual(r.preview(v).text, "hello world")
            self.assertIn((b, predicate, a), r.facts("asserted_edge"))
            t = tx(r)
            c = t.capture(v)
            t.commit()
            self.assertEqual(r.realize(c).text, "hello world")
            self.assertIn(c, {hit.target for hit in r.search("world")})
        with Record(source) as r:
            self.assertEqual(r.head, 2)
            self.assertEqual(authoritative(r), before)

    def test_text_to_ontology_to_realization_retains_annotations_and_search(self):
        s, m, d = (self.root / name for name in ("text.db", "ontology.db", "views.db"))
        with TextRecord(s) as r:
            t = tx(r)
            f = t.fragment("α😀 beta", authors=["Alice"])
            layer = t.create("term")
            comp = t.composition([Placement.slice(f, 0, 7)])
            ann = t.annotate(Selection(comp, 1, ((0, 2),)), layer, "origin")
            t.commit()
            t = tx(r)
            t.replace_range(comp, 3, 7, "gamma")
            t.commit()
            old = authoritative(r)
        first = migrate(s, m, target="ontology")
        with OntologyRecord(m) as r:
            self.assertEqual(authoritative(r), old)
            self.assertEqual(r.realize(comp, 1).text, "α😀 beta")
            self.assertEqual(r.realize(comp).text, "α😀 gamma")
            self.assertEqual(r.annotations(Selection(comp, 1, ((0, 2),)))[0].id, ann)
            self.assertEqual(r.search("gamma", kind="composition")[0].target, comp)
            t = tx(r)
            required = t.define_field("string")
            typ = t.define_type(fields=[required], required=[required])
            entity = t.create(type_id=typ)
            t.commit()
            self.assertTrue(r.findings(entity))
            middle = authoritative(r)
        second = migrate(m, d)
        with RealizationRecord(d) as r:
            self.assertEqual(authoritative(r), middle)
            self.assertTrue(r.findings(entity))
            self.assertEqual(r.realize(comp).text, "α😀 gamma")
            trail = json.loads(r._store.db.execute(
                "SELECT value FROM metadata WHERE name='migration_history'"
            ).fetchone()[0])
            self.assertEqual([row["authoritative_digest"] for row in trail],
                             [first.authoritative_digest, second.authoritative_digest])

    def test_same_plan_rebuild_repairs_derived_indexes_and_preserves_captures(self):
        s, d = self.root / "views.db", self.root / "rebuilt.db"
        with RealizationRecord(s) as r:
            t = tx(r)
            f = t.fragment("original")
            v = t.view([Segment.follow(f)])
            t.commit()
            t = tx(r)
            c = t.capture(v)
            t.commit()
            before = authoritative(r)
            manifest = r.capture_manifest(c)
            r._store.db.execute("DELETE FROM fact WHERE collection='view_result'")
            r._store.db.execute("DELETE FROM access_entry WHERE path='view_result_of'")
            r._store.db.execute("DELETE FROM text_search")
        migrate(s, d)
        with RealizationRecord(d) as r:
            self.assertEqual(authoritative(r), before)
            self.assertEqual(r.preview(v).text, "original")
            self.assertEqual(r.freshness(c), "fresh")
            self.assertEqual(r.capture_manifest(c), manifest)
            self.assertIn(c, {hit.target for hit in r.search("original")})

    def test_rejected_upgrade_leaves_no_destination(self):
        s, d = self.root / "native.db", self.root / "target.db"
        with Record(s) as r:
            t = tx(r)
            a = t.create()
            t.commit()
        def veto(candidate):
            self.assertEqual(candidate.head, 1)
            self.assertIsNotNone(candidate.get(a))
            raise RuntimeError("policy veto")
        with self.assertRaisesRegex(RuntimeError, "policy veto"):
            migrate(s, d, validate=veto)
        self.assertFalse(d.exists())
        # Read-only WAL readers may leave normal source -wal/-shm files.
        self.assertFalse(any(p.name.startswith(".luria-migrate-") for p in self.root.iterdir()))
        self.assertFalse(any(p.name.startswith("target.db") for p in self.root.iterdir()))
        with Record(s) as r:
            self.assertEqual(r.head, 1)
            self.assertIsNotNone(r.get(a))

    def test_destination_collision_and_wrong_head(self):
        s, d = self.root / "native.db", self.root / "target.db"
        with Record(s) as r:
            tx1 = tx(r)
            tx1.create()
            tx1.commit()
        d.write_bytes(b"do not replace")
        with self.assertRaises(FileExistsError):
            migrate(s, d)
        self.assertEqual(d.read_bytes(), b"do not replace")
        d.unlink()
        with self.assertRaises(StaleHead):
            migrate(s, d, expected_head=0)
        self.assertFalse(d.exists())
        def create_collision(candidate):
            d.write_bytes(b"concurrent creation")
        with self.assertRaises(FileExistsError):
            migrate(s, d, validate=create_collision)
        self.assertEqual(d.read_bytes(), b"concurrent creation")
        d.unlink()
        sidecar = Path(str(d) + "-wal")
        sidecar.write_bytes(b"stale sidecar")
        with self.assertRaises(FileExistsError):
            migrate(s, d)
        self.assertFalse(d.exists())

    def test_reject_corrupt_authoritative_state_and_non_native_plan(self):
        s, d = self.root / "native.db", self.root / "target.db"
        with Record(s) as r:
            t = tx(r)
            t.create()
            t.commit()
            r._store.db.execute("DELETE FROM fact WHERE collection='object_head'")
        with self.assertRaisesRegex(MigrationError, "disagree"):
            migrate(s, d)
        self.assertFalse(d.exists())
        graph = self.root / "graph.db"
        with open_graph(graph):
            pass
        with self.assertRaises(IncompatiblePlan):
            migrate(graph, d)
        self.assertFalse(d.exists())
        custom = self.root / "custom.db"
        with Record(custom, collections=(Collection("custom", 1),),
                    operators=(Operator("custom", "custom", (), lambda key, r: set()),)):
            pass
        with self.assertRaises(IncompatiblePlan):
            migrate(custom, d)

    def test_empty_upgrade_and_downgrade_rejection(self):
        s, d = self.root / "empty.db", self.root / "target.db"
        with Record(s):
            pass
        report = migrate(s, d, expected_head=0)
        self.assertEqual(report.head, 0)
        self.assertEqual(report.base_facts, 0)
        with RealizationRecord(d) as r:
            t = tx(r)
            f = t.fragment("first")
            v = t.view([Segment.follow(f)])
            t.commit()
            self.assertEqual(r.head, 1)
            self.assertEqual(r.preview(v).text, "first")
        with self.assertRaises(IncompatiblePlan):
            migrate(d, self.root / "downgrade.db", target="native")

    def test_source_can_advance_after_snapshot(self):
        s, d = self.root / "native.db", self.root / "target.db"
        with Record(s) as writer:
            t = tx(writer)
            a = t.create(code="A")
            t.commit()
            def advance(candidate):
                t = tx(writer)
                t.revise(a, code="B")
                t.commit()
                self.assertEqual(candidate.head, 1)
                self.assertEqual(candidate.resolve("A"), a)
            report = migrate(s, d, expected_head=1, validate=advance)
            self.assertEqual(report.head, 1)
            self.assertEqual(writer.head, 2)
            self.assertEqual(writer.resolve("B"), a)
        with RealizationRecord(d) as r:
            self.assertEqual(r.head, 1)
            self.assertEqual(r.resolve("A"), a)
            self.assertIsNone(r.resolve("B"))


if __name__ == "__main__":
    unittest.main()
