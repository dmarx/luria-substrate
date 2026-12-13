"""Native row publication profile: selection vs presentation, exact row evidence."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate import Placement, RealizationRecord
from luria_substrate.journal import Journal, JournalError
from luria_substrate.kernel import FORMATS
from luria_substrate.publication_profiles import install, select, specification, validate_profiles
from luria_substrate.project_record import check, resolve
from luria_substrate.publication import verify_bundle
from project.publication import publish

ROOT=Path(__file__).resolve().parents[1]/"record"/"transactions"


def author(t,typ,publication_type,field,*,code="PUB-ROW-FIXTURE",standing=None):
    parameters={"t":"type"}
    filters=[]
    values={"t":typ}
    if standing is not None:
        parameters["s"]="term";values["s"]=standing
        filters=[["material",["standing","s"]]]
    q=t.define_relational_query(version=8,variables={"material":"t"},
        parameters=parameters,edges=[],filters=filters,project=["material"])
    b=t.bind(q,values)
    spec={"version":2,"scope":"rows","purpose":"Scoped row trial",
        "sections":[{"title":"Selected material","binding":b,"passages":{"material":None}}],
        "renderers":["row-text-v1","row-html-v1"],"defaults":["row-text-v1","row-html-v1"]}
    profile=t.create(type_id=publication_type,code=code,properties={field:spec})
    return profile,b,spec


class RowPublicationTests(unittest.TestCase):
    def test_profile_in_all_formats(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/"db"
                with RealizationRecord(path,storage=storage) as r:
                    def tx():return r.transaction(actor="test",reason="structured profile")
                    t=tx();typ=t.define_type();pt,field=install(t)
                    profile,b,spec=author(t,typ,pt,field)
                    t.commit(validate=validate_profiles)
                    initial=select(r,profile)
                    self.assertIn("No matching rows.",initial.text)
                    self.assertEqual(initial.metadata["sections"][0]["selection"]["result"]["rows"],[])
                    t=tx()
                    f=t.fragment("α😀 material",authors=["Fixture"])
                    m=t.composition([Placement.slice(f,0,len("α😀 material"))],type_id=typ)
                    t.commit(validate=validate_profiles)
                    s=select(r,profile);data=s.metadata["sections"][0]["selection"]
                    self.assertEqual(data["result"],r.query_result(b))
                    self.assertEqual(data["occurrences"][0]["text"],"α😀 material")
                    self.assertEqual(data["occurrences"][0]["sources"][0]["authors"],["Fixture"])
                    self.assertIn("α😀 material",s.text)
                    t=tx();t.create();t.commit(validate=validate_profiles)
                    self.assertEqual(select(r,profile).metadata["selection_digest"],s.metadata["selection_digest"])
                    t=tx();t.withdraw(b);t.commit(validate=validate_profiles)
                    with self.assertRaisesRegex(JournalError,"blocked row publication"):select(r,profile)
                    t=tx();t.restore(b);t.commit(validate=validate_profiles)
                    after=select(r,profile)
                    self.assertEqual(after.metadata["sections"][0]["selection"]["result"]["rows"],data["result"]["rows"])
                    self.assertNotEqual(after.metadata["selection_digest"],s.metadata["selection_digest"])
                    t=tx();t.revise(profile,properties={field:{**spec,"sections":[
                        {**spec["sections"][0],"passages":{"material":[2,1]}}]}})
                    with self.assertRaises(JournalError):t.commit(validate=validate_profiles)
                    self.assertEqual(select(r,profile).metadata,after.metadata)
                with RealizationRecord(path,storage=storage) as r:
                    self.assertEqual(select(r,profile).metadata,after.metadata)

    def test_real_journal_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);journal=root/"record";shutil.copytree(ROOT,journal)
            with Journal(journal,validate=check) as j:
                r=j.record
                t=r.transaction(actor="test",reason="row publication over native proposals")
                profile,b,spec=author(t,resolve(r,"DECISION"),resolve(r,"PUBLICATION-SPECIFICATION"),
                    resolve(r,"publication-definition"),standing=resolve(r,"Proposed"))
                j.append(t)
                s=select(r,profile)
                self.assertEqual(s.metadata["sections"][0]["selection"]["result"],r.query_result(b))
            publish(journal,"PUB-ROW-FIXTURE",destination=root/"out")
            manifest=verify_bundle(root/"out")
            self.assertEqual(manifest["profile"],s.metadata)
            self.assertEqual((root/"out"/"view.md").read_text(),s.text)
            from html import escape
            self.assertIn(escape(s.text,quote=True),(root/"out"/"index.html").read_text())
