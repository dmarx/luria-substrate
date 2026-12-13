"""Inspect maintained answer interfaces without deriving an alternate answer."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, InvalidMutation
from luria_substrate.kernel import FORMATS
from project.query_inspection import inspect_binding, consumers


def tx(r):
    return r.transaction(actor="test",reason="query interface discovery")


class QueryInspectionTests(unittest.TestCase):
    def test_dependency_and_live_interface(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"db",storage)

    def exercise(self,path,storage):
        with RealizationRecord(path,storage=storage) as r:
            t=tx(r);typ=t.define_type()
            d=dict(version=8,variables={"a":"t"},parameters={"t":"type"},
                   edges=[],filters=[],project=["a"])
            q=t.define_relational_query(**d)
            base=t.bind(q,{"t":typ})
            p={"left":"query_binding","right":"query_binding","t":"type"}
            expr=["union",["input","left",[["a","t"]]],["input","right",[["a","t"]]]]
            cq=t.define_composition_query(parameters=p,expression=expr)
            bound={"left":base,"right":base,"t":typ}
            root=t.bind(cq,bound)
            p2={"input":"query_binding","t":"type"}
            expr2=["input","input",[["a","t"]]]
            rq=t.define_composition_query(parameters=p2,expression=expr2)
            tail=t.bind(rq,{"input":root,"t":typ})
            t.commit()
            def check(r):
                result=inspect_binding(r,tail)
                self.assertEqual(set(result["nodes"]),{tail,root,base})
                self.assertEqual({(e["from"],e["parameter"],e["to"]) for e in result["edges"]},
                    {(tail,"input",root),(root,"left",base),(root,"right",base)})
                self.assertEqual(result["cycle_witnesses"],[])
                self.assertFalse(result["truncated"])
                for oid,node in result["nodes"].items():
                    self.assertEqual(node["binding"]["revision"],r.revision(oid).number)
                    answer=r.query_result(oid)
                    self.assertEqual(node["result_interface"]["columns"],answer["columns"])
                    self.assertEqual(node["result_interface"]["row_count"],len(answer["rows"]))
                    encoded=json.dumps(answer,sort_keys=True,separators=(",",":"),ensure_ascii=True)
                    self.assertEqual(node["result_interface"]["digest"],hashlib.sha256(encoded.encode("ascii")).hexdigest())
                    self.assertIsNone(node["static_candidate_types"])
                return result
            initial=check(r)
            self.assertEqual(initial["nodes"][tail]["result_interface"]["row_count"],0)
            self.assertEqual({(c["binding"]["id"],c["parameter"]) for c in consumers(r,base)["consumers"]},
                             {(root,"left"),(root,"right")})
            limited=inspect_binding(r,tail,max_bindings=1)
            self.assertTrue(limited["truncated"]);self.assertEqual(limited["omitted"],[root])
            t=tx(r);x=t.create(type_id=typ);t.commit();check(r)
            t=tx(r);t.revise_relational_query(q,**{**d,"variables":{"b":"t"},"project":["b"]});t.commit()
            inspected=inspect_binding(r,tail)
            for oid in (tail,root):
                node=inspected["nodes"][oid]
                self.assertEqual(node["status"],"blocked")
                self.assertIsNone(node["result_interface"])
                self.assertIn("incompatible composition input",node["diagnostic"])
            self.assertEqual(inspected["nodes"][base]["result_interface"]["columns"][0]["name"],"b")
            t=tx(r);t.revise_relational_query(q,**d);t.commit();check(r)
            t=tx(r);t.revise_binding(root,cq,{**bound,"left":tail});t.commit()
            inspected=inspect_binding(r,tail)
            self.assertEqual(inspected["nodes"][tail]["status"],"blocked")
            self.assertTrue(inspected["cycle_witnesses"])
            self.assertEqual({v for path in inspected["cycle_witnesses"] for v in path},{tail,root})
            t=tx(r);t.revise_binding(root,cq,bound);t.commit();check(r)
            t=tx(r);t.withdraw(base);t.commit()
            inspected=inspect_binding(r,tail)
            self.assertTrue(inspected["nodes"][base]["binding"]["withdrawn"])
            self.assertEqual(inspected["nodes"][tail]["status"],"blocked")
            t=tx(r);t.restore(base);t.commit();check(r)
            t=tx(r);t.withdraw(root)
            def veto(candidate):
                self.assertEqual(inspect_binding(candidate,tail)["nodes"][tail]["status"],"blocked")
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):t.commit(validate=veto)
            check(r)
            h=r.head
            with self.assertRaises(InvalidMutation):inspect_binding(r,x)
            self.assertEqual(h,r.head)
        with RealizationRecord(path,storage=storage) as r:
            check(r)
