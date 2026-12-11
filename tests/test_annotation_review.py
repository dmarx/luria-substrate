"""Review lifecycle checks: pinned history, explicit acceptance, concurrency."""
from pathlib import Path
import tempfile
import unittest

from luria_substrate import (TextRecord, Placement, Selection, InvalidMutation,
                              StaleHead, UnmappedSelection)


def tx(r, reason="fixture", **kwargs):
    return r.transaction(actor="reviewer", reason=reason, **kwargs)


def fixture(r):
    t = tx(r)
    f = t.fragment("α😀abcd", authors=["original"])
    p, q = Placement.slice(f, 0, 2), Placement.slice(f, 2, 6)
    comp = t.composition([p, q])
    layer = t.create("term")
    other = t.create("term")
    a = t.annotate(Selection(comp, 1, ((0, 6),)), layer, {"role": "claim"})
    b = t.annotate(Selection(comp, 1, ((1, 2), (4, 6))), layer, "overlap")
    c = t.annotate(Selection(comp, 1, ((0, 1),)), other, "other layer")
    fragment_annotation = t.annotate(Selection(f, 1, ((0, 2),)), layer, "source")
    pred = t.create("predicate")
    entity = t.create()
    relation = t.relate(a, pred, entity)
    t.commit()
    return comp, layer, other, a, b, c, fragment_annotation, f, pred, entity, relation


class AnnotationReviewTests(unittest.TestCase):
    def test_exact_candidate_review_and_history_across_storage(self):
        for storage in ("json", "compact", "interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "record.db"
                with TextRecord(path, storage=storage) as r:
                    comp, layer, other, a, b, c, fa, f, pred, entity, relation = fixture(r)
                    self.assertEqual(r.annotation_review(a).status, "current")
                    self.assertEqual(r.annotation_review(fa).status, "current")
                    t = tx(r, "insert between retained placements")
                    t.replace_range(comp, 2, 2, "X")
                    t.commit()
                    assessment = r.annotation_review(a)
                    self.assertEqual(assessment.status, "stale-mappable")
                    self.assertEqual(assessment.candidate.intervals, ((0, 2), (3, 7)))
                    self.assertEqual(r.read_selection(assessment.candidate), ("α😀", "abcd"))
                    self.assertEqual(r.annotations(assessment.candidate), ())
                    self.assertEqual({x.annotation for x in r.annotation_reviews(comp, layer=layer)}, {a,b})
                    self.assertEqual(r.revision(a).number, 1)
                    t = tx(r, "explicitly accept exact mapping", expected_head=assessment.head)
                    t.review_annotation(assessment)
                    t.commit()
                    self.assertEqual(r.annotation_review(a).status, "current")
                    self.assertEqual(r.annotation_review(b).status, "stale-mappable")
                    self.assertEqual(r.revision(a, 1).data["text"]["selection"], assessment.anchor.data())
                    self.assertEqual(r.revision(a).data["text"]["value"], {"role": "claim"})
                    self.assertEqual(r.lookup("outgoing", (a, pred)), {(a, pred, entity)})
                    self.assertEqual(r.commit_info(r.head).reason, "explicitly accept exact mapping")
                    self.assertEqual(r.annotations(assessment.candidate)[0].id, a)
                with TextRecord(path, storage=storage) as r:
                    self.assertEqual(r.annotation_review(a).status, "current")
                    self.assertEqual(r.annotation_review(b).status, "stale-mappable")
                    self.assertEqual(r.read_selection(assessment.anchor), ("α😀abcd",))
                    self.assertEqual(r.read_selection(assessment.candidate), ("α😀", "abcd"))

    def test_provenance_only_change_manual_review_and_blocked_target(self):
        with TextRecord() as r:
            comp, layer, other, a, b, c, fa, f, pred, entity, relation = fixture(r)
            t = tx(r, "same text with different provenance")
            new = t.fragment(r.realize(comp).text, authors=["different author"])
            t.revise_composition(comp, [Placement.slice(new, 0, 6)])
            t.commit()
            assessment = r.annotation_review(a)
            self.assertEqual(assessment.status, "stale-unmapped")
            self.assertIsNone(assessment.candidate)
            with self.assertRaises(UnmappedSelection):
                tx(r).review_annotation(assessment)
            for selection in (Selection(comp, 1, ((0, 6),)),
                              Selection(f, 1, ((0, 2),)),
                              Selection(comp, 2, ((0, 7),))):
                with self.assertRaises(InvalidMutation):
                    tx(r).review_annotation(assessment, selection=selection)
            chosen = Selection(comp, 2, ((0, 6),))
            t = tx(r, "manual provenance and semantic review")
            t.review_annotation(assessment, selection=chosen)
            t.commit()
            self.assertEqual(r.annotation_review(a).status, "current")
            self.assertEqual(r.realize(comp,1).sources[0].fragment, f)
            self.assertEqual(r.realize(comp,2).sources[0].fragment, new)
            self.assertEqual(r.revision(a,1).data["text"]["selection"], assessment.anchor.data())
            t = tx(r, "withdraw target")
            t.withdraw(comp)
            t.commit()
            self.assertEqual(r.annotation_review(a).status, "blocked")
            self.assertEqual(r.read_selection(chosen), ("α😀abcd",))
            with self.assertRaisesRegex(InvalidMutation, "blocked"):
                tx(r).review_annotation(r.annotation_review(a), selection=chosen)
            t = tx(r, "restore target")
            t.restore(comp)
            t.commit()
            self.assertEqual(r.annotation_review(a).status, "stale-mappable")
            t = tx(r, "withdraw annotation")
            t.withdraw(c)
            t.commit()
            self.assertEqual(r.annotation_review(c).status, "retired")
            self.assertNotIn(c, {x.annotation for x in r.annotation_reviews(comp)})

    def test_stale_assessment_and_concurrent_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.db"
            with TextRecord(path) as r, TextRecord(path) as writer:
                comp, layer, other, a, b, c, fa, f, pred, entity, relation = fixture(writer)
                t = tx(writer)
                t.replace_range(comp, 2, 2, "X")
                t.commit()
                assessment = r.annotation_review(a)
                self.assertEqual(assessment.status, "stale-mappable")
                pending = tx(r, expected_head=assessment.head)
                pending.review_annotation(assessment)
                t = tx(writer)
                t.replace_range(comp, 0, 0, "!")
                t.commit()
                with self.assertRaises(StaleHead):
                    pending.commit()
                with self.assertRaises(StaleHead):
                    tx(r).review_annotation(assessment)
                self.assertEqual(r.revision(a).number, 1)
                fresh = r.annotation_review(a)
                self.assertEqual(fresh.candidate.intervals, ((1,3),(4,8)))
                from dataclasses import replace
                with self.assertRaisesRegex(InvalidMutation, "differs"):
                    tx(r).review_annotation(replace(fresh, candidate=Selection(comp, 3, ((0,1),))))
                t = tx(r, "review current committed base")
                t.review_annotation(fresh)
                # Later staged edits do not silently move the accepted pin.
                t.replace_range(comp, 0, 0, "?")
                t.commit()
                self.assertEqual(r.annotation_review(a).status, "stale-mappable")
                self.assertEqual(r.revision(a).data["text"]["selection"], fresh.candidate.data())
