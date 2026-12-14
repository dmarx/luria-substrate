"""Opt-in comparison against native text and transaction semantics."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from luria_substrate import (
    InvalidMutation, Placement, RealizationRecord, Segment, Selection,
    StaleHead, UnmappedSelection,
)

HAS_FANCYDOC = importlib.util.find_spec("fancydoc") is not None
if HAS_FANCYDOC:
    import fancydoc as fd
    from fancydoc.sqlite import SQLiteStore
    from project import fancydoc_pilot as pilot


def tx(r, reason="pilot"):
    return r.transaction(actor="editor", reason=reason)


@unittest.skipUnless(HAS_FANCYDOC, "optional pinned FancyDoc pilot dependency not installed")
class FancyDocPilotTests(unittest.TestCase):
    def assert_material(self, r, oid, revision=None):
        native = r.realize(oid, revision)
        delegated = pilot.realize(r, oid, revision)
        self.assertEqual(delegated, native)
        if native.text:
            size = len(native.text)
            intervals = ((0,1),(size-1,size)) if size > 1 else ((0,1),)
            sel = Selection(oid, native.revision, intervals)
            self.assertEqual(pilot.read_selection(r,sel),r.read_selection(sel))
            self.assertEqual(pilot.origins(r,sel),native.origins(sel))

    def test_native_read_write_annotation_and_rollback_all_formats(self):
        for storage in ("json","compact","interned"):
            with self.subTest(storage=storage), RealizationRecord(storage=storage) as r:
                t=tx(r)
                a=t.fragment("A😀e\u0301",authors=["Alice"],source="note:1")
                b=t.fragment(" beta",authors=["Bob"])
                identical=t.fragment("A😀e\u0301",authors=["Carol"])
                empty=t.fragment("")
                p,q=Placement.slice(a,0,4),Placement.slice(b,0,5)
                m=t.composition([p,q])
                n=t.composition([Placement.slice(a,0,4),Placement.slice(a,0,4)])
                layer=t.create("term")
                selection=Selection(m,1,((0,4),(4,9)))
                annotation=t.annotate(selection,layer,"claim")
                t.commit()
                for oid in (a,b,identical,empty,m,n):
                    self.assert_material(r,oid)
                self.assertEqual(pilot.Resolver(r).fragment(__import__("uuid").UUID(a)).authors,("Alice",))

                t=tx(r)
                change=pilot.stage_replace(t,m,4,4,"X",authors=["Editor"],source="edit:1")
                other=t.create(code="PILOT-ATOMIC")
                t.commit()
                self.assertEqual(r.realize(m).text,"A😀e\u0301X beta")
                self.assertEqual(r.realize(n).text,"A😀e\u0301"*2)
                self.assertEqual(r.resolve("PILOT-ATOMIC"),other)
                self.assertEqual(r.revision(str(change.new_fragments[0].id)).data["text"]["source"],"edit:1")
                self.assertEqual(r.revision(m).data["text"]["pieces"][0],p.row())
                self.assertEqual(r.revision(m).data["text"]["pieces"][-1],q.row())
                self.assert_material(r,m,1)
                self.assert_material(r,m,2)
                mapped=pilot.reanchor(r,selection)
                self.assertEqual(mapped,r.reanchor(selection))
                self.assertEqual(mapped.intervals,((0,4),(5,10)))
                self.assertEqual(r.annotations(selection)[0].id,annotation)
                self.assertEqual(r.annotations(mapped),())
                self.assertEqual({h.target for h in r.find_literal("X beta",kind="composition")},{m})
                head=r.head
                t=tx(r)
                rejected=pilot.stage_replace(t,m,0,1,"Z")
                t.create(code="PILOT-REJECTED")
                def veto(_):
                    raise InvalidMutation("candidate veto")
                with self.assertRaisesRegex(InvalidMutation,"candidate veto"):
                    t.commit(validate=veto)
                self.assertEqual(r.head,head)
                self.assertIsNone(r.get(str(rejected.new_fragments[0].id)))
                self.assertIsNone(r.resolve("PILOT-REJECTED"))
                self.assertEqual(r.find_literal("Z😀",kind="composition"),())
                self.assert_material(r,m)

                stale=tx(r)
                t=tx(r)
                t.create()
                t.commit()
                with self.assertRaises(StaleHead):
                    pilot.stage_replace(stale,m,0,1,"Z")
                t=tx(r)
                pilot.stage_replace(t,m,1,2,"Y")
                t.commit()
                with self.assertRaises(UnmappedSelection):
                    pilot.reanchor(r,selection)
                with self.assertRaises(UnmappedSelection):
                    r.reanchor(selection)

    def test_native_capture_and_query_remain_host_owned(self):
        with RealizationRecord() as r:
            t=tx(r)
            f=t.fragment("α😀")
            c=t.composition([Placement.slice(f,0,2),Placement.slice(f,0,2)])
            view=t.view([Segment.follow(c)])
            t.commit()
            t=tx(r)
            capture=t.capture(view)
            t.commit()
            manifest=r.capture_manifest(capture)
            self.assert_material(r,capture)
            with self.assertRaises(InvalidMutation):
                pilot.stage_replace(tx(r),capture,0,1,"X")
            with self.assertRaises(InvalidMutation):
                pilot.realize(r,view)
            t=tx(r)
            pilot.stage_replace(t,c,0,2,"X")
            t.commit()
            self.assertEqual(r.preview(view).text,"Xα😀")
            self.assertEqual(r.freshness(capture),"stale")
            self.assertEqual(r.capture_manifest(capture),manifest)
            self.assert_material(r,capture)

    def test_native_and_fancydoc_edit_descriptor_equivalence(self):
        # Two independent edits of the same composition: fresh UUIDs need
        # not match, but retained IDs and fragment/source descriptors must.
        with RealizationRecord() as r:
            t=tx(r)
            f=t.fragment("abcde")
            p=Placement.slice(f,0,5)
            m=t.composition([p])
            n=t.composition([p])
            t.commit()
            t=tx(r)
            t.replace_range(m,1,3,"XY",authors=["E"],source="S")
            pilot.stage_replace(t,n,1,3,"XY",authors=["E"],source="S")
            t.commit()
            self.assertEqual(r.realize(m).text,r.realize(n).text)
            def descriptors(oid):
                result=[]
                for pid,fid,a,b in r.revision(oid).data["text"]["pieces"]:
                    body=r.revision(fid,1).data["text"]
                    result.append((body,a,b,pid==p.id,fid==f))
                return result
            self.assertEqual(descriptors(m),descriptors(n))
            self.assert_material(r,m)
            self.assert_material(r,n)

    def test_native_revision_history_to_normalized_sqlite(self):
        # Replay a bounded native composition history with the same identities;
        # not a general importer or a second authority.
        with tempfile.TemporaryDirectory() as tmp, RealizationRecord() as r:
            t=tx(r)
            f=t.fragment("abc😀",authors=["A"])
            c=t.composition([Placement.slice(f,0,4)])
            t.commit()
            t=tx(r)
            pilot.stage_replace(t,c,1,2,"X")
            t.commit()
            resolver=pilot.Resolver(r)
            path=Path(tmp)/"fancydoc.db"
            with SQLiteStore(path) as store:
                for rev in r.history(c):
                    address=fd.CompositionAddress(__import__("uuid").UUID(c),rev.number)
                    composition=resolver.composition(address)
                    fragments=tuple(resolver.fragment(fid) for fid in
                                    dict.fromkeys(p.material.fragment for p in composition.placements))
                    store.apply(fd.MaterialChange(address.composition,rev.number-1 or None,
                                                  fragments,composition.placements))
            with SQLiteStore(path) as store:
                for rev in r.history(c):
                    address=fd.CompositionAddress(__import__("uuid").UUID(c),rev.number)
                    self.assertEqual(fd.resolve(address,store),fd.resolve(address,resolver))
                    self.assertEqual(fd.resolve(address,store).render(store),r.realize(c,rev.number).text)


if __name__=="__main__":
    unittest.main()
