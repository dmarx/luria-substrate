"""Descriptive metadata is not executable meaning or proof of adequacy."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, Segment, InvalidMutation
from luria_substrate.kernel import FORMATS
from luria_substrate.ontology_publication import ontology_selection
from project.query_inspection import inspect_binding


class RealizationMetadataTests(unittest.TestCase):
    def test_metadata(self):
        for storage in FORMATS:
            with self.subTest(storage=storage), TemporaryDirectory() as tmp:
                path=Path(tmp)/"record.db"
                with RealizationRecord(path,storage=storage) as r:
                    def tx():
                        return r.transaction(actor="test",reason="description contract")
                    t=tx()
                    desc=t.define_field("string",code="description")
                    typ=t.define_type()
                    material=t.fragment("Selected text",type_id=typ)
                    q=t.define_query(kind="fragment",properties={desc:"Select fixture material."})
                    b=t.bind(q,{"type":typ},properties={desc:"Fixture selection."})
                    v=t.view([Segment.query(b)],properties={desc:"Fixture publication."})
                    blank=t.define_query()
                    t.commit()
                    before=r.query_result(b)
                    self.assertEqual(before["members"],[material])
                    t=tx(); cap=t.capture(v); t.commit()
                    old=r.capture_manifest(cap)
                    t=tx();t.revise(q,properties={desc:"Reworded explanation."});t.commit()
                    after=r.query_result(b)
                    self.assertEqual(before["members"],after["members"])
                    self.assertNotEqual(before["query_revision"],after["query_revision"])
                    self.assertEqual(r.preview(v).text,"Selected text")
                    self.assertEqual(r.capture_manifest(cap),old)
                    self.assertEqual(r.freshness(cap),"stale")
                    inspected=inspect_binding(r,b)["nodes"][b]
                    self.assertEqual(inspected["query"]["properties"][desc],"Reworded explanation.")
                    self.assertEqual(inspected["binding"]["properties"][desc],"Fixture selection.")
                    spec={"kinds":["query","query_binding","view"],"description_field":desc,
                          "include_withdrawn":False,"purpose":"Fixture definitions"}
                    text,sections,inputs=ontology_selection(r,spec)
                    members={e["id"]:e for sec in sections for e in sec["members"]}
                    self.assertEqual(members[q]["description"],"Reworded explanation.")
                    self.assertEqual(members[blank]["description_status"],"missing")
                    self.assertEqual(members[v]["description"],"Fixture publication.")
                    self.assertIn("Reworded explanation.",text)
                    t=tx();t.revise(q,properties={desc:7})
                    def veto(candidate):
                        self.assertIn(("invalid-value-type",q,desc,"0"),candidate.findings())
                        raise RuntimeError("description contract veto")
                    with self.assertRaisesRegex(RuntimeError,"description contract veto"):
                        t.commit(validate=veto)
                    self.assertEqual(r.get(q).data["properties"][desc],"Reworded explanation.")
                    t=tx();t.revise(q,properties={typ:"not a field"})
                    with self.assertRaises(InvalidMutation):
                        t.commit()
                    self.assertFalse(r.findings())
                with RealizationRecord(path,storage=storage) as r:
                    self.assertEqual(r.get(q).data["properties"][desc],"Reworded explanation.")
                    self.assertEqual(r.query_result(b)["members"],[material])
                    self.assertEqual(r.freshness(cap),"stale")
