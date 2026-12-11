"""Common read contract, preserving distinct material and occurrence identities."""
from pathlib import Path
import tempfile
import unittest

from luria_substrate import (RealizationRecord, Segment, Placement, Selection,
                             InvalidMutation)


def tx(r, reason="test"):
    return r.transaction(actor="test", reason=reason)


class MaterialRealizationTests(unittest.TestCase):
    def test_direct_fragment_identity_map_and_independent_annotations(self):
        for storage in ("json", "compact", "interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "material.db"
                with RealizationRecord(path, storage=storage) as r:
                    t = tx(r)
                    f = t.fragment("α😀beta", authors=["Alice"])
                    identical = t.fragment("α😀beta", authors=["Bob"])
                    empty = t.fragment("")
                    layer = t.create("term")
                    a = t.annotate(Selection(f, 1, ((0, 2), (4, 6))), layer, "claim")
                    t.commit()
                    material = r.realize(f)
                    self.assertEqual((material.target, material.revision, material.kind, material.text),
                                     (f, 1, "fragment", "α😀beta"))
                    s, = material.sources
                    self.assertEqual((s.placement, s.fragment, s.start, s.end, s.output_start, s.output_end),
                                     (None, f, 0, 6, 0, 6))
                    sel = Selection(f, 1, ((0, 2), (4, 6)))
                    self.assertEqual(r.read_selection(sel), ("α😀", "ta"))
                    self.assertEqual([(x.placement,x.fragment,x.start,x.end,x.output_start,x.output_end)
                                      for x in material.origins(sel)],
                                     [(None,f,0,2,0,2),(None,f,4,6,4,6)])
                    self.assertEqual(r.annotations(sel)[0].id, a)
                    self.assertEqual(r.realize(identical).sources[0].fragment, identical)
                    self.assertEqual(r.realize(empty).sources, ())
                    self.assertEqual(r.realize(empty).text, "")
                    for bad in (Selection(identical,1,((0,2),)), Selection(f,2,((0,2),)),
                                Selection(f,1,((0,7),))):
                        with self.assertRaises(InvalidMutation):
                            material.origins(bad)
                    with self.assertRaisesRegex(InvalidMutation, "replace_range requires composition"):
                        tx(r).replace_range(f, 0, 1, "X")
                    with self.assertRaisesRegex(InvalidMutation, "reanchor requires composition"):
                        r.reanchor(sel)
                    t = tx(r)
                    t.revise(f, code="not mutable")
                    with self.assertRaisesRegex(InvalidMutation, "fragments are immutable"):
                        t.commit()
                    t = tx(r)
                    t.revise_annotation(a, sel, layer, "reconsidered")
                    t.commit()
                    self.assertEqual(r.realize(f), material)
                    self.assertEqual(r.revision(a).data["text"]["value"], "reconsidered")
                with RealizationRecord(path, storage=storage) as r:
                    self.assertEqual(r.realize(f), material)
                    self.assertEqual(r.realize(f, 1).origins(sel), material.origins(sel))

    def test_heterogeneous_query_capture_and_historical_composition(self):
        with RealizationRecord() as r:
            t = tx(r)
            typ = t.create("type")
            f = t.fragment("α😀", type_id=typ, code="A")
            p, q = Placement.slice(f,0,2), Placement.slice(f,0,2)
            c = t.composition([p,q],type_id=typ,code="B")
            query = t.define_query(order="code")
            binding = t.bind(query, {"type":typ})
            v = t.view([Segment.query(binding)])
            entity = t.create()
            t.commit()
            members = r.query_result(binding)["members"]
            self.assertEqual(members,[f,c])
            self.assertEqual("".join(r.realize(x).text for x in members),r.preview(v).text)
            before = r.realize(c)
            self.assertEqual([s.placement for s in before.sources],[p.id,q.id])
            self.assertEqual([s.fragment for s in before.sources],[f,f])
            self.assertEqual([(s.output_start,s.output_end) for s in before.sources],[(0,2),(2,4)])
            for target in (v,entity,query,binding):
                with self.assertRaisesRegex(InvalidMutation,"expected text material"):
                    r.realize(target)
            t = tx(r)
            cap = t.capture(v)
            t.commit()
            manifest = r.capture_manifest(cap)
            captured = r.realize(cap)
            self.assertEqual(captured.kind,"composition")
            self.assertEqual(captured.text,"α😀α😀α😀")
            self.assertIsNone(manifest["manifest"]["sources"][0]["placement"])
            self.assertIsNotNone(captured.sources[0].placement)
            self.assertEqual([s.fragment for s in captured.sources],[f,f,f])
            t = tx(r)
            t.replace_range(c,0,2,"X")
            t.commit()
            self.assertEqual(r.realize(c,1),before)
            self.assertEqual(r.realize(c).text,"Xα😀")
            self.assertEqual(r.realize(cap),captured)
            self.assertEqual(r.capture_manifest(cap),manifest)
            self.assertEqual(r.freshness(cap),"stale")
            t = tx(r)
            t.withdraw(c)
            t.commit()
            self.assertEqual(r.realize(c,1),before)
            self.assertEqual(r.preview(v).text,"α😀")
