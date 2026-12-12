"""Reflective dictionary as an authored description and publication contract (#65).

Descriptions are native properties, separate from structural constraints.
A standalone project must be able to choose its own description field.
"""
import tempfile
from pathlib import Path
import shutil
import unittest

from luria_substrate.journal import Journal, JournalError
from luria_substrate.publication_profiles import install, select, validate_profiles, ONTOLOGY_RENDERERS
from luria_substrate.publication import publish as deliver, verify_bundle
from luria_substrate.publication_templates import Presentation
from luria_substrate.ontology import CONCEPTS
from luria_substrate.project_record import check, resolve
from project.publication import publish, DEFAULT_CONFIG
from project.style_guide import selection as guide

ROOT = DEFAULT_CONFIG.parent / "record" / "transactions"


class OntologyPublicationTests(unittest.TestCase):
    def test_native_dictionary_and_owner_adoption(self):
        with tempfile.TemporaryDirectory() as tmp, Journal(ROOT, validate=check) as j:
            r = j.record
            code = "PUB-DATA-DICTIONARY"
            s = select(r, resolve(r, code))
            members = {m["id"]: m for section in s.metadata["sections"] for m in section["members"]}
            # The project dictionary covers the actual ontology, not a
            # hardcoded list of names or a count that could hide omissions.
            expected = {oid for oid, kind in r.facts("identity") if kind in CONCEPTS}
            self.assertEqual(set(members), expected)
            # Compare prose and executable contracts against their exact
            # native revisions; neither renderer may invent a description.
            for oid, m in members.items():
                self.assertEqual(m["description_status"], "authored", m["code"])
                self.assertEqual(m["revision"], r.get(oid).number)
                self.assertEqual(m["description"], r.get(oid).data["properties"][resolve(r,"description")])
                self.assertEqual(m["contract"], r.get(oid).data.get("ontology"))
            # The same contribution adopted GL-006. Test its native standing
            # and the derived style-guide membership, not adoption by merge.
            self.assertEqual(r.get(resolve(r,"GL-006")).data["standing"],resolve(r,"Active"))
            self.assertIn("GL-006",{m["code"] for m in guide(r).metadata["sections"][0]["members"]})
            self.assertIn("JUSTIFICATION-ANNOTATION",s.text)
            self.assertIn("description",s.text)
            self.assertEqual(publish(ROOT,code,stdout=True),s.text)
            # Standalone, stdout and site delivery all consume the same
            # semantic selection, despite different presentation paths.
            dest=Path(tmp)/"site"
            publish(ROOT,"PUB-RECORD",formats=["html"],destination=dest)
            manifest=verify_bundle(dest)
            self.assertEqual((dest/"data-dictionary.md").read_text(),s.text)
            self.assertIn('href="data-dictionary.html"',(dest/"index.html").read_text())
            self.assertIn("Declared fields:",(dest/"data-dictionary.html").read_text())
            self.assertEqual(manifest["configured_views"]["data-dictionary.html"],s.metadata)
            # Independent direct scan: include every current nonwithdrawn
            # identity classified by a selected type, regardless of kind.
            # A definition with no members still gets a navigable page.
            types = {oid for oid, m in members.items() if m["kind"] == "type"}
            expected_members = {tid: {} for tid in types}
            for oid, _ in r.facts("identity"):
                v = r.revision(oid)
                if not v.data["withdrawn"] and v.data["type_id"] in types:
                    expected_members[v.data["type_id"]][oid] = (v.number, v.kind)
            dictionary = (dest/"data-dictionary.html").read_text()
            directory = manifest["type_membership"]
            self.assertEqual(set(directory), types)
            self.assertTrue(any(not x for x in expected_members.values()))
            for tid, expected in expected_members.items():
                report = directory[tid]
                href = f"type-members-{tid}.html"
                self.assertEqual(report["page"], href)
                self.assertEqual(report["count"], len(expected))
                self.assertEqual({m["id"]:(m["revision"],m["kind"]) for m in report["members"]}, expected)
                self.assertIn(f'id="type-count-{tid}"', dictionary)
                self.assertIn(f'href="{href}">{len(expected)}</a>', dictionary)
                page = (dest/href).read_text()
                self.assertIn('href="data-dictionary.html"', page)
                for oid in expected:
                    self.assertIn(f'id="member-{oid}"', page)
                if not expected:
                    self.assertIn("No current members.", page)
            for typ, codes in (("GOAL", ("GOAL-001","GOAL-002")),
                               ("REQUIREMENT", ("REQ-001","REQ-002"))):
                page = (dest/directory[resolve(r,typ)]["page"]).read_text()
                for member_code in codes:
                    self.assertIn(member_code, page)
            self.assertIn("acceptance-criteria",
                          (dest/directory[resolve(r,"REQUIREMENT")]["page"]).read_text())
            standalone=Path(tmp)/"standalone"
            publish(ROOT,code,destination=standalone)
            self.assertEqual(verify_bundle(standalone)["profile"],s.metadata)
            self.assertEqual((standalone/"data-dictionary.md").read_text(),s.text)

    def test_independent_record_description_field_and_revision_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            directory=root/"record"
            directory.mkdir()
            (root/"template.html").write_text("<pre>$text</pre>")
            p=Presentation({"version":1,"templates":{"standalone":"template.html"}},root=root)
            with Journal(directory,validate=validate_profiles) as j:
                r=j.record
                t=r.transaction(actor="gardener",reason="local concept dictionary")
                typ, f=install(t)
                # Use the old Luria name in an unrelated ontology: there
                # must be no implicit dependency on project description.
                desc=t.define_field("string",code="blurb")
                color=t.define_field("string",code="color",properties={desc:"Petal <script>color</script>"})
                plant=t.define_type(code="PLANT",fields=[color],required=[color],properties={desc:"One plant."})
                unknown=t.define_type(code="UNKNOWN")
                pub=t.create("entity",code="PUB-GARDEN-TERMS",type_id=typ,properties={f:{
                    "version":2,"scope":"ontology","purpose":"Garden vocabulary",
                    "kinds":["type"],"description_field":desc,"include_withdrawn":False,
                    "renderers":list(ONTOLOGY_RENDERERS),"defaults":list(ONTOLOGY_RENDERERS)}})
                j.append(t)
                first=select(r,pub)
                # UNKNOWN has no authored blurb. The renderer exposes the
                # gap rather than fabricating a definition. The field label
                # is an input even though only types are selected.
                self.assertIn("Description: [missing]",first.text)
                self.assertIn("color@1",first.text)
                self.assertIn(color,{i["id"] for i in first.metadata["ontology_inputs"]})
                # A semantic selection digest is not just the journal head.
                # Unrelated material leaves this projection identical.
                t=r.transaction(actor="gardener",reason="unrelated material")
                t.fragment("no schema change")
                j.append(t)
                self.assertEqual(first.metadata,select(r,pub).metadata)
                # Referenced contract labels and authored prose both carry
                # revision provenance. Retirement affects live membership,
                # not the readability of the historical definition.
                t=r.transaction(actor="gardener",reason="rename field and describe type")
                t.revise(color,code="petal-color")
                t.revise(plant,properties={desc:"Living plant <script>not executable</script>."})
                t.withdraw(unknown)
                j.append(t)
                after=select(r,pub)
                self.assertNotEqual(first.metadata["selection_digest"],after.metadata["selection_digest"])
                self.assertIn("petal-color@2",after.text)
                self.assertNotIn("### UNKNOWN",after.text)
                self.assertEqual(r.revision(plant,1).data["properties"][desc],"One plant.")
                # Lifecycle inclusion is a native selection choice, not a
                # hidden template filter. Changing it reveals retired types.
                t=r.transaction(actor="gardener",reason="include history and field definitions")
                definition=r.get(pub).data["properties"][f]
                t.revise(pub,properties={f:{**definition,"include_withdrawn":True,"kinds":["type","field"]}})
                j.append(t)
                latest=select(r,pub)
                self.assertIn("### UNKNOWN",latest.text)
                self.assertIn("withdrawn",latest.text)
                # The description selector must be a live scalar string
                # field identity, not simply any existing object.
                t=r.transaction(actor="gardener",reason="invalid description field")
                t.revise(pub,properties={f:{**definition,"description_field":plant}})
                with self.assertRaisesRegex(JournalError,"description field"):
                    j.append(t)
            dest=root/"out"
            deliver(directory,"PUB-GARDEN-TERMS",destination=dest,presentation=p,validate=validate_profiles)
            # Authored descriptions are untrusted text for HTML purposes;
            # a literal script-like example must never execute.
            html=(dest/"index.html").read_text()
            self.assertIn("&lt;script&gt;",html)
            self.assertNotIn("<script>",html)
            self.assertEqual(verify_bundle(dest)["profile"],latest.metadata)
