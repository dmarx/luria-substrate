"""Exact structured selection, repeated material occurrences and historical captures."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, Placement, InvalidMutation, BlockedView
from luria_substrate.kernel import FORMATS, StaleHead
from project.structured_selection import capture_selection, stage_capture, read_capture, freshness, render
from project.reachability_pilot import transaction


class StructuredSelectionTests(unittest.TestCase):
    def test_capture_and_render(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"record.db",storage)

    def exercise(self,path,storage):
        def open_db():
            return RealizationRecord(path,storage=storage)
        def check_sources(r,capture):
            selection=capture["selection"]
            rows=selection["result"]["rows"]
            expected=[(i,row[1]["id"],row[1]["revision"]) for i,row in enumerate(rows)]
            actual=[(e["path"][0],e["identity"]["id"],e["identity"]["revision"])
                    for e in selection["occurrences"]]
            self.assertEqual(actual,expected)
            for entry in selection["occurrences"]:
                text="".join(r.revision(s["fragment"],1).data["text"]["content"][s["start"]:s["end"]]
                             for s in entry["sources"])
                self.assertEqual(text,entry["text"])
                for span in entry["sources"]:
                    self.assertEqual(span["authors"],r.revision(span["fragment"],1).data["text"]["authors"])
            published=render(capture)
            self.assertEqual(json.loads(published["json"]),capture)
            for position,entry in zip(published["manifest"]["occurrences"],selection["occurrences"],strict=True):
                self.assertEqual(position["path"],entry["path"])
                self.assertEqual(published["text"][position["start"]:position["end"]],entry["text"])
            return published
        with open_db() as r:
            t=transaction(r,"typed row witnesses with repeated attributed material")
            argument=t.define_type(); material=t.define_type()
            pred=t.define_predicate()
            f=t.fragment("α😀beta",authors=["Alice"],source="fixture A")
            g=t.fragment("γdelta",authors=["Bob"],source="fixture B")
            p=Placement.slice(f,0,2);q=Placement.slice(g,0,3);p2=Placement.slice(f,0,2)
            c=t.composition([p,q,p2],type_id=material)
            a,b=[t.create(type_id=argument) for _ in range(2)]
            edge1=t.relate(a,pred,c);edge2=t.relate(b,pred,c)
            definition=dict(version=8,variables={"w":"arg","m":"material"},
                parameters={"arg":"type","material":"type","p":"predicate"},
                edges=[["w","p","m"]],filters=[],project=["w","m"])
            query=t.define_relational_query(**definition)
            source=t.bind(query,{"arg":argument,"material":material,"p":pred})
            expression=["input","source",[["w","arg"],["m","material"]]]
            cq=t.define_composition_query(parameters={"source":"query_binding","arg":"type","material":"type"},
                expression=expression)
            binding=t.bind(cq,{"source":source,"arg":argument,"material":material})
            t.commit()
            captured=capture_selection(r,binding,{"m":[1,6]})
            self.assertEqual([e["text"] for e in captured["selection"]["occurrences"]],["😀γdeα"]*2)
            self.assertEqual([e["path"] for e in captured["selection"]["occurrences"]],[[0,"m"],[1,"m"]])
            self.assertEqual(captured["selection"]["upstream"][source],r.query_result(source))
            original=check_sources(r,captured)
            alternate=render(captured,heading="Alternate layout")
            self.assertEqual(original["json"],alternate["json"])
            self.assertNotEqual(original["text"],alternate["text"])
            self.assertEqual(original["manifest"]["selection_digest"],alternate["manifest"]["selection_digest"])
            t=transaction(r,"freeze structured selection at transaction base")
            cap=stage_capture(t,binding,{"m":[1,6]});t.commit()
            frozen=read_capture(r,cap)
            self.assertEqual(captured,frozen)
            self.assertEqual(freshness(r,frozen),"fresh")
            stale_tx=transaction(r,"stale base")
            t=transaction(r,"unrelated edit");t.create();t.commit()
            self.assertEqual(freshness(r,frozen),"fresh")
            with self.assertRaises(StaleHead):stage_capture(stale_tx,binding,{"m":None})
            t=transaction(r,"veto source revision")
            t.revise_composition(c,[p2,q,p])
            def reject(candidate):
                self.assertEqual(freshness(candidate,frozen),"stale")
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):t.commit(validate=reject)
            self.assertEqual(freshness(r,frozen),"fresh")
            t=transaction(r,"change material while retaining text")
            t.revise_composition(c,[p2,q,p]);t.commit()
            self.assertEqual(freshness(r,frozen),"stale")
            self.assertEqual(check_sources(r,frozen),original)
            t=transaction(r,"remove source interface")
            t.revise_relational_query(query,**{**definition,"project":["w"]});t.commit()
            self.assertEqual(freshness(r,frozen),"blocked")
            with self.assertRaises(BlockedView):capture_selection(r,binding,{"m":[1,6]})
            t=transaction(r,"restore and remove all match edges")
            t.revise_relational_query(query,**definition)
            t.withdraw(edge1);t.withdraw(edge2);t.commit()
            self.assertEqual(capture_selection(r,binding,{"m":[1,6]})["selection"]["occurrences"],[])
            self.assertEqual(freshness(r,frozen),"stale")
            t=transaction(r,"non-material identity is not silently omitted")
            nonmaterial=t.create(type_id=material);t.relate(a,pred,nonmaterial);t.commit()
            with self.assertRaisesRegex(BlockedView,"not text material"):capture_selection(r,binding,{"m":None})
        with open_db() as r:
            self.assertEqual(read_capture(r,cap),frozen)
            self.assertEqual(check_sources(r,frozen),original)
            self.assertEqual(freshness(r,frozen),"blocked")
            t=transaction(r,"reject edit to captured fragment")
            t.revise(cap,code="EDIT")
            with self.assertRaises(InvalidMutation):t.commit()
