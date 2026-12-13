"""Real project consumer: edit only type relationships, not query definitions."""
from pathlib import Path
import shutil
import tempfile
import unittest
from luria_substrate import Placement
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.publication_profiles import select

ROOT=Path(__file__).resolve().parents[1]/"record"/"transactions"


class CommitmentQueryTests(unittest.TestCase):
    def test_dynamic_commitment_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"journal"; shutil.copytree(ROOT,p)
            with Journal(p,validate=check) as j:
                r=j.record
                def oid(code): return resolve(r,code)
                def tx(reason): return r.transaction(actor="fixture",reason=reason)
                def result(): return r.query_result(b)
                b=oid("QUERY-COMMITMENTS")
                q=r.get(b).data["realization"]["query"]
                original=set(result()["members"])
                root=oid("COMMITMENT")
                pred=oid("conceptual-subtype-of")
                # The production record remains authoritative and unchanged.
                # Test the proposed binding and publication in this scratch
                # journal before asking for native adoption (DP-004, GL-003).
                t=tx("Pilot dynamic commitment selection")
                t.revise_expression_query(q,version=5,kind="composition",order="code",
                    types=[["reachable","root","p","incoming","transitive"]],
                    parameters={"root":"type","p":"predicate"},where=["all"])
                t.revise_binding(b,q,{"root":root,"p":pred})
                pub=t.create(code="FIXTURE-PUB-COMMITMENTS",type_id=oid("PUBLICATION-SPECIFICATION"),
                    properties={oid("publication-definition"):{
                        "version":2,"scope":"views","purpose":"Fixture for dynamic selection",
                        "sections":[{"title":"Commitments","view":oid("VIEW-COMMITMENTS")}],
                        "renderers":["view-text-v1","view-html-v1"],"defaults":["view-text-v1"]}})
                j.append(t)
                self.assertEqual(set(result()["members"]),original)
                query_payload=r.get(q).payload
                binding_payload=r.get(b).payload
                domain=set(result()["candidate_types"])
                self.assertEqual(domain,{oid("GOAL"),oid("REQUIREMENT")})
                self.assertEqual(original,set(r.query_result(oid("QUERY-GOALS"))["members"])|set(r.query_result(oid("QUERY-REQUIREMENTS"))["members"]))
                t=tx("Create unrelated third and fourth types with existing members")
                a=t.define_type(code="FIXTURE-THIRD-TYPE",properties={oid("description"):"Fixture only"})
                c=t.define_type(code="FIXTURE-FOURTH-TYPE",properties={oid("description"):"Fixture only"})
                text="\n## Third type fixture\n\n"
                f=t.fragment(text); x=t.composition([Placement.slice(f,0,len(text))],type_id=a,code="FIXTURE-THIRD-MEMBER")
                text="\n## Nested type fixture\n\n"
                f=t.fragment(text); y=t.composition([Placement.slice(f,0,len(text))],type_id=c,code="FIXTURE-FOURTH-MEMBER")
                j.append(t)
                self.assertEqual(set(result()["members"]),original)
                self.assertNotIn("Third type fixture",select(r,pub).text)
                t=tx("Add only the conceptual subtype assertion")
                edge=t.relate(a,pred,root); j.append(t)
                self.assertEqual(set(result()["members"]),original|{x})
                self.assertEqual(set(result()["candidate_types"]),domain|{a})
                self.assertIn("Third type fixture",select(r,pub).text)
                t=tx("Add a nested subtype assertion")
                t.relate(c,pred,a); j.append(t)
                self.assertEqual(set(result()["members"]),original|{x,y})
                self.assertIn("Nested type fixture",select(r,pub).text)
                t=tx("Remove the only route to both fixture types")
                t.withdraw(edge); j.append(t)
                self.assertEqual(set(result()["members"]),original)
                self.assertNotIn("Third type fixture",select(r,pub).text)
                self.assertNotIn("Nested type fixture",select(r,pub).text)
                self.assertEqual(r.get(q).payload,query_payload)
                self.assertEqual(r.get(b).payload,binding_payload)
                self.assertEqual(set(result()["candidate_types"]),domain)
            with Journal(p,validate=check) as j:
                self.assertEqual(set(j.record.query_result(b)["members"]),original)
