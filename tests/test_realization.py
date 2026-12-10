import tempfile
import unittest
from pathlib import Path

from luria_substrate import (
    RealizationRecord, OntologyRecord, Segment, Placement, Selection,
    BlockedView, InvalidMutation, IncompatiblePlan, StaleHead,
)


def tx(record, reason="test"):
    return record.transaction(actor="editor", reason=reason)


class RealizationTests(unittest.TestCase):
    def test_nested_pinned_floating_capture_and_provenance(self):
        with RealizationRecord() as r:
            t = tx(r)
            a = t.fragment("Renewable leases ", authors=["Alice"])
            b = t.fragment("prevent abandoned jobs.", authors=["Bob"])
            comp = t.composition([Placement.slice(a, 0, 17), Placement.slice(b, 0, 23)])
            inner = t.view([Segment.follow(comp)])
            outer = t.view([Segment.follow(inner)])
            pinned = t.view([Segment.pin(comp, 1)])
            t.commit()
            original = "Renewable leases prevent abandoned jobs."
            self.assertEqual(r.preview(outer).text, original)
            self.assertEqual([s["fragment"] for s in r.preview(outer).manifest["sources"]], [a, b])
            self.assertEqual(len(r.preview(outer).manifest["sources"][0]["path"]), 3)
            t = tx(r)
            capture = t.capture(outer, code="PROMPT-001")
            t.commit()
            self.assertEqual(r.freshness(capture), "fresh")
            self.assertEqual(r.capture_manifest(capture)["base_commit"], 1)
            self.assertEqual(r.realize(capture).text, original)
            hit, = [h for h in r.search('"leases prevent"', kind="composition") if h.target == capture]
            self.assertEqual(r.read_selection(hit.selection), ("leases prevent",))
            t = tx(r)
            t.replace_range(comp, 0, 9, "Expiring")
            result = t.commit()
            self.assertEqual(result.operators["view_result"].evaluated, 2)
            self.assertEqual(r.preview(outer).text, "Expiring leases prevent abandoned jobs.")
            self.assertEqual(r.preview(pinned).text, original)
            self.assertEqual(r.realize(capture).text, original)
            self.assertEqual(r.freshness(capture), "stale")
            self.assertEqual(r.capture_manifest(capture)["manifest"]["sources"][0]["fragment"], a)
            t = tx(r)
            t.view([Segment.pin(capture, 1)])
            t.commit()
            t = tx(r)
            t.replace_range(capture, 0, 9, "Changed")
            with self.assertRaises(InvalidMutation):
                t.commit()
            self.assertEqual(r.realize(capture).text, original)

    def test_shared_query_bindings_empty_membership_and_locality(self):
        with RealizationRecord() as r:
            t = tx(r)
            typ = t.create("type")
            other = t.create("type")
            active = t.create("term")
            field = t.create("field")
            query = t.define_query(kind="fragment", standing=True, field=field, order="code")
            binding = t.bind(query, {"type": typ, "standing": active, "value": "work"})
            other_binding = t.bind(query, {"type": other, "standing": active, "value": "work"})
            one = t.view([Segment.query(binding)])
            two = t.view([Segment.query(binding)])
            unrelated = t.view([Segment.query(other_binding)])
            t.commit()
            self.assertEqual(r.query_result(binding)["members"], [])
            self.assertEqual(r.preview(one).text, "")
            t = tx(r)
            b = t.fragment("B", type_id=typ, standing=active, properties={field: "work"}, code="B")
            a = t.fragment("A", type_id=typ, standing=active, properties={field: "work"}, code="A")
            t.fragment("ignored", type_id=typ, standing=active, properties={field: "other"})
            stats = t.commit().operators
            self.assertEqual(stats["query_result"].evaluated, 1)
            self.assertEqual(stats["view_result"].evaluated, 2)
            self.assertEqual(r.query_result(binding)["members"], [a, b])
            self.assertEqual(r.preview(one).text, "AB")
            self.assertEqual(r.preview(two).text, "AB")
            self.assertEqual(r.preview(unrelated).text, "")
            self.assertEqual(r.preview(one).manifest["queries"][binding]["members"], [a, b])
            t = tx(r)
            t.create(code="unrelated")
            stats = t.commit().operators
            self.assertEqual(stats["query_result"].evaluated, 0)
            self.assertEqual(stats["view_result"].evaluated, 0)

    def test_query_definition_change_blocks_then_rebinds(self):
        with RealizationRecord() as r:
            t = tx(r)
            typ = t.create("type")
            active = t.create("term")
            material = t.fragment("text", type_id=typ, standing=active)
            query = t.define_query()
            binding = t.bind(query, {"type": typ})
            view = t.view([Segment.query(binding)])
            t.commit()
            self.assertEqual(r.preview(view).text, "text")
            t = tx(r)
            t.revise_query(query, standing=True)
            t.commit()
            self.assertEqual(r.preview(view).status, "blocked")
            with self.assertRaises(BlockedView):
                r.query_result(binding)
            with self.assertRaises(BlockedView):
                r.preview(view).text
            self.assertFalse(r.lookup("view_text_of", (view,)))
            t = tx(r)
            t.revise_binding(binding, query, {"type": typ, "standing": active})
            t.commit()
            self.assertEqual(r.query_result(binding)["members"], [material])
            self.assertEqual(r.preview(view).text, "text")

    def test_withdrawal_blocks_follow_but_not_pin(self):
        with RealizationRecord() as r:
            t = tx(r)
            f = t.fragment("hello")
            comp = t.composition([Placement.slice(f, 0, 5)])
            floating = t.view([Segment.follow(comp)])
            pinned = t.view([Segment.pin(comp, 1)])
            t.commit()
            t = tx(r)
            capture = t.capture(floating)
            t.commit()
            t = tx(r)
            t.withdraw(comp)
            t.commit()
            self.assertEqual(r.preview(floating).status, "blocked")
            self.assertEqual(r.preview(pinned).text, "hello")
            self.assertEqual(r.freshness(capture), "blocked")
            self.assertEqual(r.realize(capture).text, "hello")
            t = tx(r)
            t.restore(comp)
            t.commit()
            self.assertEqual(r.preview(floating).text, "hello")
            self.assertEqual(r.freshness(capture), "stale")

    def test_cycles_and_candidate_validation_roll_back(self):
        with RealizationRecord() as r:
            t = tx(r)
            f = t.fragment("hello")
            a = t.view([Segment.follow(f)])
            b = t.view([Segment.follow(a)])
            t.commit()
            t = tx(r)
            t.revise_view(a, [Segment.follow(b)])
            with self.assertRaisesRegex(InvalidMutation, "cyclic"):
                t.commit()
            self.assertEqual(r.head, 1)
            self.assertEqual(r.preview(b).text, "hello")
            t = tx(r)
            c = t.capture(b)
            def reject(candidate):
                self.assertEqual(candidate.realize(c).text, "hello")
                self.assertIn(c, {h.target for h in candidate.search("hello")})
                raise RuntimeError("policy veto")
            with self.assertRaisesRegex(RuntimeError, "policy veto"):
                t.commit(validate=reject)
            self.assertIsNone(r.get(c))
            self.assertEqual(r.head, 1)
            self.assertNotIn(c, {h.target for h in r.search("hello")})

    def test_capture_base_semantics_same_text_new_attribution(self):
        with RealizationRecord() as r:
            t = tx(r)
            a = t.fragment("identical", authors=["Alice"])
            b = t.fragment("identical", authors=["Bob"])
            comp = t.composition([Placement.slice(a, 0, 9)])
            view = t.view([Segment.follow(comp)])
            t.commit()
            t = tx(r)
            capture = t.capture(view)
            t.revise_composition(comp, [Placement.slice(b, 0, 9)])
            stats = t.commit().operators
            self.assertEqual(stats["view_text"].inserted, 0)
            self.assertEqual(stats["view_text"].retracted, 0)
            self.assertEqual(stats["view_result"].inserted, 1)
            self.assertEqual(r.freshness(capture), "stale")
            self.assertEqual(r.capture_manifest(capture)["base_commit"], 1)
            self.assertEqual(r.realize(capture).sources[0].fragment, a)
            self.assertEqual(r.preview(view).manifest["sources"][0]["fragment"], b)

    def test_reopen_and_invalid_bindings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "views.db"
            with RealizationRecord(path) as r:
                t = tx(r)
                typ = t.create("type")
                q = t.define_query()
                binding = t.bind(q, {"type": typ})
                v = t.view([Segment.query(binding)])
                t.commit()
                t = tx(r)
                c = t.capture(v)
                t.commit()
            with RealizationRecord(path) as r:
                self.assertEqual(r.freshness(c), "fresh")
                self.assertEqual(r.realize(c).text, "")
                for make in (
                    lambda t: t.bind(q, {}),
                    lambda t: t.bind(q, {"type": v}),
                    lambda t: t.view([Segment.pin(v, 1)]),
                    lambda t: t.view([Segment.query(v)]),
                    lambda t: t.revise_query(v),
                ):
                    bad = tx(r)
                    make(bad)
                    with self.assertRaises(InvalidMutation):
                        bad.commit()
                    self.assertEqual(r.head, 2)
                t = tx(r)
                t.fragment("new", type_id=typ)
                t.commit()
                self.assertEqual(r.preview(v).text, "new")
                self.assertEqual(r.freshness(c), "stale")
            with self.assertRaises(IncompatiblePlan):
                OntologyRecord(path)

    def test_query_selected_composition_edit_does_not_change_membership(self):
        with RealizationRecord() as r:
            t = tx(r)
            typ = t.create("type")
            f = t.fragment("first")
            comp = t.composition([Placement.slice(f, 0, 5)], type_id=typ)
            q = t.define_query(kind="composition")
            binding = t.bind(q, {"type": typ})
            v = t.view([Segment.query(binding)])
            t.commit()
            t = tx(r)
            t.replace_range(comp, 0, 5, "second")
            stats = t.commit().operators
            self.assertEqual(stats["query_result"].evaluated, 0)
            self.assertEqual(stats["view_result"].evaluated, 1)
            self.assertEqual(r.preview(v).text, "second")


if __name__ == "__main__":
    unittest.main()
