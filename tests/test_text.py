import random
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from luria_substrate import (
    Record, TextRecord, Placement, Selection, UnmappedSelection,
    InvalidMutation, IncompatiblePlan, StaleHead, Collection, Operator, Domain,
)


def tx(record, reason="test"):
    return record.transaction(actor="editor", reason=reason)


class TextTests(unittest.TestCase):
    def test_shared_material_cross_piece_search_and_attribution(self):
        with TextRecord() as r:
            t = tx(r)
            a = t.fragment("Renewable leases ", authors=["Alice"], source="note:1")
            b = t.fragment("prevent abandoned jobs.", authors=["Bob"])
            p = Placement.slice(a, 0, 17)
            q = Placement.slice(b, 0, 23)
            m = t.composition([p, q], code="WORK-1")
            n = t.composition([Placement.slice(a, 0, 17), Placement.slice(b, 0, 23)])
            t.commit()
            expected = "Renewable leases prevent abandoned jobs."
            self.assertEqual(r.realize(m).text, expected)
            self.assertEqual(r.realize(n).text, expected)
            hits = r.search('"leases prevent"')
            self.assertEqual({h.target for h in hits}, {m, n})
            for hit in hits:
                self.assertEqual(r.read_selection(hit.selection), ("leases prevent",))
                origins = r.realize(hit.target).origins(hit.selection)
                self.assertEqual([s.fragment for s in origins], [a, b])
                self.assertEqual([r.revision(s.fragment, 1).data["text"]["authors"] for s in origins],
                                 [["Alice"], ["Bob"]])
            self.assertEqual(len(r.lookup("fragment_occurrences", (a,))), 2)
            self.assertEqual(r.commit_info(1).actor, "editor")
            self.assertEqual(r.revision(a).data["text"]["source"], "note:1")
            t = tx(r, "local change")
            t.replace_range(m, 0, 9, "Expiring", authors=["Carol"])
            t.commit()
            self.assertEqual(r.realize(m).text, "Expiring leases prevent abandoned jobs.")
            self.assertEqual(r.realize(n).text, expected)
            self.assertEqual(r.realize(m, 1).text, expected)
            self.assertEqual(r.revision(a).data["text"]["content"], "Renewable leases ")
            self.assertEqual({h.target for h in r.search("Renewable", kind="composition")}, {n})
            self.assertEqual({h.target for h in r.search("Expiring", kind="composition")}, {m})

    def test_overlapping_discontinuous_annotations_and_relations(self):
        with TextRecord() as r:
            t = tx(r)
            f = t.fragment("α😀 beta gamma")
            p = Placement.slice(f, 0, 13)
            m = t.composition([p])
            role = t.create("term", code="rhetorical-role")
            mentions = t.create("predicate", code="mentions")
            claim = t.create(code="CLAIM-001")
            a = t.annotate(Selection(m, 1, ((0, 2), (8, 13))), role, "discontinuous")
            b = t.annotate(Selection(m, 1, ((1, 7),)), role, {"role": "overlapping"})
            c = t.annotate(Selection(f, 1, ((3, 7),)), role, "source-local")
            t.relate(b, mentions, claim)
            t.commit()
            self.assertEqual(r.read_selection(Selection(m, 1, ((0, 2), (8, 13)))),
                             ("α😀", "gamma"))
            self.assertEqual({v.id for v in r.annotations(Selection(m, 1, ((1, 2),)))}, {a, b})
            self.assertEqual({v.id for v in r.annotations(Selection(m, 1, ((3, 7),)))}, {b})
            self.assertEqual({v.id for v in r.annotations(Selection(f, 1, ((3, 7),)))}, {c})
            self.assertEqual(r.lookup("outgoing", (b, mentions)), {(b, mentions, claim)})
            literal, = r.find_literal("😀 beta", kind="composition")
            self.assertEqual(literal.intervals, ((1, 7),))
            hit, = r.search("beta", kind="composition")
            self.assertEqual(hit.intervals, ((3, 7),))
            self.assertEqual(r.read_selection(hit.selection), ("beta",))
            t = tx(r)
            t.withdraw(b)
            t.commit()
            self.assertEqual({v.id for v in r.annotations(Selection(m, 1, ((1, 2),)))}, {a})
            self.assertEqual(r.revision(b, 1).data["text"]["value"], {"role": "overlapping"})

    def test_reanchor_preserves_placement_and_requires_review_on_split_or_reorder(self):
        with TextRecord() as r:
            t = tx(r)
            f = t.fragment("abcd")
            p = Placement.slice(f, 0, 2)
            q = Placement.slice(f, 2, 4)
            m = t.composition([p, q])
            layer = t.create("term")
            selection = Selection(m, 1, ((0, 4),))
            annotation = t.annotate(selection, layer, "claim")
            t.commit()
            t = tx(r)
            t.replace_range(m, 2, 2, "😀")
            t.commit()
            self.assertEqual(r.realize(m).text, "ab😀cd")
            mapped = r.reanchor(selection)
            self.assertEqual(mapped.intervals, ((0, 2), (3, 5)))
            self.assertEqual(r.read_selection(mapped), ("ab", "cd"))
            self.assertEqual(r.annotations(mapped), ())
            self.assertEqual(r.annotations(selection)[0].id, annotation)
            t = tx(r)
            t.revise_annotation(annotation, mapped, layer, "claim")
            t.commit()
            self.assertEqual(r.annotations(mapped)[0].id, annotation)
            t = tx(r)
            t.revise_composition(m, [q, p])
            t.commit()
            with self.assertRaises(UnmappedSelection):
                r.reanchor(selection)
            t = tx(r)
            t.replace_range(m, 1, 1, "X")
            t.commit()
            with self.assertRaises(UnmappedSelection):
                r.reanchor(Selection(m, 3, ((0, 2),)))

    def test_same_text_different_provenance_and_independent_operator_results(self):
        with TextRecord() as r:
            t = tx(r)
            a = t.fragment("identical", authors=["Alice"])
            b = t.fragment("identical", authors=["Bob"])
            p = Placement.slice(a, 0, 9)
            m = t.composition([p])
            t.commit()
            t = tx(r)
            t.revise_composition(m, [Placement.slice(b, 0, 9)])
            result = t.commit()
            self.assertEqual(result.operators["realized_text"].inserted, 0)
            self.assertEqual(result.operators["realized_text"].retracted, 0)
            self.assertEqual(result.operators["placement_map"].inserted, 1)
            self.assertEqual(result.operators["placement_map"].retracted, 1)
            hit, = r.search("identical", kind="composition")
            self.assertEqual(hit.revision, 2)
            self.assertEqual(r.realize(m).origins(hit.selection)[0].fragment, b)
            self.assertEqual(r.realize(m, 1).sources[0].fragment, a)

    def test_structural_validation_and_fragment_immutability(self):
        with TextRecord() as r:
            t = tx(r)
            f = t.fragment("abcd")
            p = Placement.slice(f, 0, 4)
            m = t.composition([p])
            layer = t.create("term")
            t.commit()
            for make in (
                lambda t: t.revise(f, code="new"),
                lambda t: t.withdraw(f),
                lambda t: t.composition([Placement.slice(f, 0, 5)]),
                lambda t: t.composition([Placement.slice(m, 0, 2)]),
                lambda t: t.revise_composition(m, [p, p]),
                lambda t: t.revise_composition(m, [Placement(p.id, f, 1, 4)]),
                lambda t: t.annotate(Selection(m, 1, ((0, 5),)), layer, "bad"),
                lambda t: t.annotate(Selection(m, 2, ((0, 1),)), layer, "bad"),
                lambda t: t.annotate(Selection(m, 1, ((0, 1),)), f, "bad"),
                lambda t: t.revise_composition(layer, [p]),
                lambda t: t.fragment("abc", authors=[]),
            ):
                bad = tx(r)
                make(bad)
                with self.assertRaises(InvalidMutation):
                    bad.commit()
                self.assertEqual(r.head, 1)
            with self.assertRaises(InvalidMutation):
                tx(r).fragment("bad\0text")
            with self.assertRaises(InvalidMutation):
                tx(r).fragment("\ud800")
            with self.assertRaises(InvalidMutation):
                Selection(m, 1, ((0, 3), (2, 4)))
            t = tx(r)
            t.revise_composition(m, [])
            t.commit()
            t = tx(r)
            t.revise_composition(m, [Placement(p.id, f, 0, 2)])
            with self.assertRaises(InvalidMutation):
                t.commit()
            self.assertEqual(r.realize(m).text, "")

    def test_fts_atomic_rollback_reopen_withdraw_restore_and_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "text.db"
            with TextRecord(path) as r:
                t = tx(r)
                f = t.fragment("original")
                m = t.composition([Placement.slice(f, 0, 8)])
                t.commit()
                t = tx(r)
                t.replace_range(m, 0, 8, "candidate")
                def reject(candidate):
                    self.assertEqual(candidate.head, 2)
                    self.assertTrue(candidate.search("candidate", kind="composition"))
                    self.assertFalse(candidate.search("original", kind="composition"))
                    raise RuntimeError("veto")
                with self.assertRaisesRegex(RuntimeError, "veto"):
                    t.commit(validate=reject)
                self.assertEqual(r.head, 1)
                self.assertFalse(r.search("candidate"))
                self.assertTrue(r.search("original", kind="composition"))
            with TextRecord(path) as r:
                self.assertEqual(r.head, 1)
                t = tx(r)
                t.withdraw(m)
                t.commit()
                self.assertFalse(r.search("original", kind="composition"))
                self.assertEqual(r.realize(m, 1).text, "original")
                t = tx(r)
                t.restore(m)
                t.commit()
                self.assertTrue(r.search("original", kind="composition"))
                r.rebuild_search()
                self.assertTrue(r.search("original", kind="composition"))
            with self.assertRaises(IncompatiblePlan):
                Record(path)

    def test_search_snapshot_and_stale_text_transaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "text.db"
            with TextRecord(path) as r, TextRecord(path) as w:
                t = tx(w)
                f = t.fragment("first")
                m = t.composition([Placement.slice(f, 0, 5)])
                t.commit()
                stale = tx(r)
                stale.replace_range(m, 0, 5, "stale")
                with r.snapshot():
                    t = tx(w)
                    t.replace_range(m, 0, 5, "second")
                    t.commit()
                    self.assertTrue(r.search("first", kind="composition"))
                    self.assertFalse(r.search("second", kind="composition"))
                self.assertTrue(r.search("second", kind="composition"))
                with self.assertRaises(StaleHead):
                    stale.commit()
                self.assertFalse(r.search("stale"))

    def test_randomized_local_edits_match_string_model(self):
        rng = random.Random(21)
        with TextRecord() as r:
            t = tx(r)
            m = t.composition()
            t.commit()
            expected = ""
            historical = [expected]
            for _ in range(80):
                start = rng.randint(0, len(expected))
                end = rng.randint(start, len(expected))
                replacement = rng.choice(["x", "ab", "😀", " ", ""])
                if start == end and not replacement:
                    replacement = "x"
                t = tx(r)
                t.replace_range(m, start, end, replacement)
                t.commit()
                expected = expected[:start] + replacement + expected[end:]
                historical.append(expected)
                realized = r.realize(m)
                self.assertEqual(realized.text, expected)
                self.assertEqual(sum(s.end-s.start for s in realized.sources), len(expected))
                self.assertEqual(r.lookup("realization_content", (m,)), {(m, expected)})
                self.assertEqual(bool(r.find_literal("😀", kind="composition")), "😀" in expected)
            for number, expected in enumerate(historical, 1):
                self.assertEqual(r.realize(m, number).text, expected)


if __name__ == "__main__":
    unittest.main()
