"""Exact native scalar ranking against independent backlog policy and aggregate rows."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from luria_substrate import RealizationRecord, InvalidMutation, BlockedView, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from luria_substrate.migration import migrate
from project.nucleation_query_workloads import rank_backlog


def tx(r):
    return r.transaction(actor="test",reason="native scalar ranking")


class NativeScalarOrderTests(unittest.TestCase):
    def test_rank(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"rank.db",storage)

    def exercise(self,path,storage):
        def compare(r):
            docs={}
            ids={}
            for oid,_ in r.facts("identity"):
                v=r.revision(oid)
                if v.data["withdrawn"] or v.data["type_id"]!=typ:
                    continue
                code=v.data["code"]
                docs[code]={"status":"Open" if v.data["standing"]==opened else "Closed",
                    **{name:v.data["properties"][field] for name,field in
                       (("priority",priority),("urgency",urgency)) if field in v.data["properties"]}}
                ids[code]=oid
            expected=rank_backlog(docs)
            for binding,rows in ((full,expected),(top,expected[:3])):
                result=r.query_result(binding)
                self.assertEqual(result["columns"],[
                    {"name":"lead","kind":"identity","type":typ},{"name":"p","kind":"number"},
                    {"name":"u","kind":"integer"},{"name":"c","kind":"text"}])
                self.assertEqual([row[1:] for row in result["rows"]],[[p,u,c] for p,u,c in rows])
                self.assertEqual([row[0]["id"] for row in result["rows"]],[ids[c] for _,_,c in rows])
                for row in result["rows"]:
                    self.assertEqual(row[0]["revision"],r.revision(row[0]["id"]).number)
        with RealizationRecord(path,storage=storage) as r:
            t=tx(r);typ=t.define_type();opened=t.create("term");closed=t.create("term")
            priority=t.define_field("json");urgency=t.define_field("json")
            values=[(10,"high"),(10,"high"),(10,"low"),(None,"high"),
                    ("bad","medium"),(0,"low"),(False,"high"),(100,"unknown"),(1.5,"high")]
            ids=[t.create(code=f"LEAD-{i:03}",type_id=typ,standing=opened,
                          properties={priority:p,urgency:u}) for i,(p,u) in enumerate(values,1)]
            missing=t.create(code="LEAD-010",type_id=typ,standing=opened)
            t.create(code="LEAD-011",type_id=typ,standing=closed,properties={priority:-10})
            q=t.define_relational_query(version=8,variables={"lead":"t"},
                parameters={"t":"type","open":"term"},edges=[],
                filters=[["lead",["standing","open"]]],project=["lead"])
            source=t.bind(q,{"t":typ,"open":opened})
            params={"src":"query_binding","t":"type","dp":"json","du":"json"}
            bound={"src":source,"t":typ,"dp":50,"du":3}
            expr=["extend",["input","src",[["lead","t"]]],[
                ["p",["number"],["fallback",["as","number-or-bool",["field","lead",priority]],["param","dp"]]],
                ["u",["integer"],["fallback",["ordinal",["field","lead",urgency],["high","medium","low"]],["param","du"]]],
                ["c",["text"],["as","text",["code","lead"]]]]]
            ordered=["order",expr,[["p","asc"],["u","asc"],["c","asc"]]]
            fq=t.define_composition_query(version=11,parameters=params,expression=ordered)
            full=t.bind(fq,bound)
            tq=t.define_composition_query(version=11,parameters={**params,"k":"json"},
                expression=["take",ordered,["param","k"]])
            top=t.bind(tq,{**bound,"k":3});zero=t.bind(tq,{**bound,"k":0})
            invalid=t.bind(tq,{**bound,"k":False})
            t.commit();compare(r)
            self.assertEqual(r.query_result(zero)["rows"],[])
            with self.assertRaisesRegex(BlockedView,"nonnegative integer"):r.query_result(invalid)
            before=r.query_result(top)["rows"]
            t=tx(r);t.revise(ids[7],properties={priority:90,urgency:"unknown"});t.commit();compare(r)
            self.assertEqual(r.query_result(top)["rows"],before)
            t=tx(r);t.revise(ids[7],properties={priority:-2,urgency:"high"});t.commit();compare(r)
            self.assertEqual(r.query_result(top)["rows"][0][0]["id"],ids[7])
            t=tx(r);t.revise(ids[7],standing=closed);t.commit();compare(r)
            t=tx(r);t.revise(missing,properties={priority:-20})
            def veto(candidate):
                compare(candidate)
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):t.commit(validate=veto)
            compare(r)
        with RealizationRecord(path,storage=storage) as r:
            compare(r)
            t=tx(r);t.withdraw(priority);t.commit()
            for b in (full,top,zero):
                with self.assertRaises(BlockedView):r.query_result(b)
            t=tx(r);t.restore(priority);t.commit();compare(r)
            expected=r.query_result(full)["rows"]
            t=tx(r);t.revise_binding(top,tq,{**bound,"k":2});t.commit()
            self.assertEqual(r.query_result(top)["rows"],expected[:2])
            t=tx(r);t.revise_binding(top,tq,{**bound,"k":3});t.commit();compare(r)

    def test_scalar_reuse_and_count_order(self):
        with RealizationRecord() as r:
            t=tx(r);typ=t.define_type();pred=t.define_predicate()
            a,b,c=[t.create(type_id=typ) for _ in range(3)]
            t.relate(a,pred,b);t.relate(a,pred,c);t.relate(b,pred,c)
            gq=t.define_relational_query(version=8,variables={"g":"t"},parameters={"t":"type"},
                edges=[],filters=[],project=["g"])
            gb=t.bind(gq,{"t":typ})
            mq=t.define_relational_query(version=8,variables={"g":"t","m":"t"},
                parameters={"t":"type","p":"predicate"},edges=[["g","p","m"]],filters=[],project=["g","m"])
            mb=t.bind(mq,{"t":typ,"p":pred})
            p={"g":"query_binding","m":"query_binding","t":"type"}
            count=["group-count",["input","g",[["g","t"]]],["input","m",[["g","t"],["m","t"]]],["g","m"],"n"]
            q=t.define_composition_query(version=10,parameters=p,expression=count)
            cb=t.bind(q,{"g":gb,"m":mb,"t":typ})
            source=["input","x",[["g","t"],["n",["integer"]]]]
            rp={"x":"query_binding","t":"type"}
            ordered=["order",source,[["n","desc"],["g","asc"]]]
            oq=t.define_composition_query(version=11,parameters=rp,expression=ordered)
            ob=t.bind(oq,{"x":cb,"t":typ})
            t.commit()
            self.assertEqual([(row[0]["id"],row[1]) for row in r.query_result(ob)["rows"]],[(a,2),(b,1),(c,0)])
            for invalid in (["take",source,["param","k"]],
                            ["project",ordered,[["g","g"]]],
                            ["order",source,[["missing","asc"]]],
                            ["extend",source,[["n",["text"],["param","k"]]]]):
                t=tx(r)
                t.define_composition_query(version=11,parameters={**rp,**({"k":"json"} if invalid[0] in ("take","extend") else {})},expression=invalid)
                with self.assertRaises(InvalidMutation):t.commit()

    def test_v10_verified_copy(self):
        from luria_substrate import realization
        with TemporaryDirectory() as tmp:
            src,dst=Path(tmp)/"src.db",Path(tmp)/"dst.db"
            ops=tuple(replace(op,version="10") if op.name=="query_result" else op
                      for op in realization.OPERATORS)
            with patch.object(realization,"OPERATORS",ops),RealizationRecord(src) as r:
                t=tx(r);typ=t.define_type();t.create(type_id=typ)
                q=t.define_relational_query(version=8,variables={"a":"t"},parameters={"t":"type"},
                    edges=[],filters=[],project=["a"])
                b=t.bind(q,{"t":typ})
                cq=t.define_composition_query(version=10,parameters={"x":"query_binding","t":"type"},
                    expression=["input","x",[["a","t"]]])
                cb=t.bind(cq,{"x":b,"t":typ});t.commit();old=r.query_result(cb)
            with self.assertRaises(IncompatiblePlan):RealizationRecord(src)
            self.assertEqual(migrate(src,dst).source_plan,"realization-v10")
            with RealizationRecord(dst) as r:self.assertEqual(r.query_result(cb),old)
