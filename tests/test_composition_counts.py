"""Native group-count semantics: independent scan, typed output and versioned interfaces."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from luria_substrate import RealizationRecord, InvalidMutation, BlockedView, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from luria_substrate.migration import migrate


def tx(r):
    return r.transaction(actor="test",reason="native grouped count fixture")


class NativeGroupCountTests(unittest.TestCase):
    def test_count_and_reuse(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"record.db",storage)

    def exercise(self,path,storage):
        def compare(r):
            # Independent raw-revision graph, not composed binding results.
            live={oid:v for oid,_ in r.facts("identity")
                  if not (v:=r.revision(oid)).data["withdrawn"]}
            groups={i for i,v in live.items() if v.data["type_id"]==group
                    and v.data["standing"]==active}
            members={i for i,v in live.items() if v.data["type_id"]==member}
            witnesses={i for i,v in live.items() if v.data["type_id"]==witness}
            edges={tuple(v.data["relation"]) for v in live.values() if v.kind=="relation"}
            contributions={g:{m for w,e,x in edges for y,p,m in edges
                               if w==y and w in witnesses and e==supports and p==from_member
                               and x==g and m in members} for g in groups}
            expected=[(g,len(contributions[g])) for g in sorted(groups)]
            result=r.query_result(count)
            self.assertEqual(result["columns"],[
                {"name":"g","kind":"identity","type":group},{"name":"n","kind":"integer"}])
            self.assertEqual([(row[0]["id"],row[1]) for row in result["rows"]],expected)
            actual=result["aggregates"]
            self.assertEqual(len(actual),1)
            self.assertEqual(actual[0]["path"],[])
            self.assertEqual({item["group"]["id"]:{m["id"] for m in item["members"]}
                              for item in actual[0]["groups"]},contributions)
            for item in actual[0]["groups"]:
                for ref in [item["group"],*item["members"]]:
                    self.assertEqual(ref["revision"],live[ref["id"]].number)
            reuse=r.query_result(reused)
            self.assertEqual(reuse["columns"],[
                {"name":"total","kind":"integer"},{"name":"key","kind":"identity","type":group}])
            self.assertEqual([(row[0],row[1]["id"]) for row in reuse["rows"]],
                             sorted((n,g) for g,n in expected))
            self.assertEqual(reuse["aggregates"],[])
            return result
        def blocked(r):
            for binding in (count,reused):
                with self.assertRaises(BlockedView):r.query_result(binding)
        with RealizationRecord(path,storage=storage) as r:
            t=tx(r)
            group,member,witness=(t.define_type() for _ in range(3))
            active=t.create("term")
            supports,from_member=(t.define_predicate() for _ in range(2))
            a,b=[t.create(type_id=group,standing=active) for _ in range(2)]
            outside=t.create(type_id=group)
            x,y=[t.create(type_id=member) for _ in range(2)]
            w1,w2,w3=[t.create(type_id=witness) for _ in range(3)]
            gd=dict(version=8,variables={"g":"group"},
                parameters={"group":"type","active":"term"},edges=[],
                filters=[["g",["standing","active"]]],project=["g"])
            gq=t.define_relational_query(**gd)
            gb=t.bind(gq,{"group":group,"active":active})
            wd=dict(version=8,variables={"g":"group","m":"member","w":"witness"},
                parameters={"group":"type","member":"type","witness":"type",
                            "s":"predicate","f":"predicate"},
                edges=[["w","s","g"],["w","f","m"]],filters=[],project=["g","w","m"])
            wq=t.define_relational_query(**wd)
            wb=t.bind(wq,{"group":group,"member":member,"witness":witness,"s":supports,"f":from_member})
            parameters={"groups":"query_binding","contributors":"query_binding","gtype":"type","mtype":"type"}
            expr=["group-count",["input","groups",[["g","gtype"]]],
                  ["input","contributors",[["g","gtype"],["m","mtype"],["w","wtype"]]],
                  ["g","m"],"n"]
            parameters["wtype"]="type"
            q=t.define_composition_query(version=10,parameters=parameters,expression=expr)
            count=t.bind(q,{"groups":gb,"contributors":wb,"gtype":group,"mtype":member,"wtype":witness})
            rp={"counts":"query_binding","type":"type"}
            source=["input","counts",[["g","type"],["n",["integer"]]]]
            project=["project",source,[["total","n"],["key","g"]]]
            rq=t.define_composition_query(version=10,parameters=rp,expression=["union",project,project])
            reused=t.bind(rq,{"counts":count,"type":group})
            t.commit();compare(r)
            t=tx(r)
            for w in (w1,w2):
                t.relate(w,supports,a);t.relate(w,from_member,x)
            t.relate(w3,supports,outside);t.relate(w3,from_member,y)
            t.commit();initial=compare(r)
            self.assertEqual({row[0]["id"]:row[1] for row in initial["rows"]},{a:1,b:0})
            t=tx(r);t.revise(w1,code="FIXTURE-W");t.commit()
            changed=compare(r)
            self.assertEqual(initial["rows"],changed["rows"])
            self.assertNotEqual(initial["inputs"],changed["inputs"])
            t=tx(r);t.withdraw(w1);t.commit();compare(r)
            t=tx(r);t.withdraw(w2);t.commit();compare(r)
            t=tx(r);t.revise(outside,standing=active);t.commit();compare(r)
            t=tx(r);t.revise_relational_query(wq,**{**wd,"project":["g","w"]});t.commit();blocked(r)
            t=tx(r);t.revise_relational_query(wq,**{**wd,"project":["m","w","g"]});t.commit();compare(r)
            t=tx(r);t.restore(w1)
            def veto(candidate):
                compare(candidate)
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):t.commit(validate=veto)
            compare(r)
        with RealizationRecord(path,storage=storage) as r:
            compare(r)
            t=tx(r);t.restore(w1);t.commit();compare(r)
            t=tx(r);t.withdraw(gb);t.commit();blocked(r)
            t=tx(r);t.restore(gb);t.commit();compare(r)

    def test_reject_bad_schemas_and_scalar_reach(self):
        with RealizationRecord() as r:
            t=tx(r);typ=t.define_type()
            q=t.define_relational_query(version=8,variables={"g":"t"},parameters={"t":"type"},
                edges=[],filters=[],project=["g"])
            b=t.bind(q,{"t":typ});t.commit()
            p={"x":"query_binding","t":"type"}
            g=["input","x",[["g","t"]]]
            m=["input","x",[["g","t"],["m","t"]]]
            count=["group-count",g,m,["g","m"],"n"]
            for version,expr in ((9,count),(10,["group-count",g,m,["g","m"],"g"]),
                                (10,["reach",count]),(10,["group-count",g,m,["g","g"],"n"]),
                                (10,["group-count",m,m,["g","m"],"n"])):
                t=tx(r);t.define_composition_query(version=version,parameters=p,expression=expr)
                with self.assertRaises(InvalidMutation):t.commit()
            # Incompatible empty source scalar/identity type is not absence.
            t=tx(r);q=t.define_composition_query(version=10,parameters={"x":"query_binding"},
                expression=["input","x",[["g",["integer"]]]])
            result=t.bind(q,{"x":b});t.commit()
            with self.assertRaisesRegex(BlockedView,"incompatible composition input"):r.query_result(result)

    def test_v9_verified_copy(self):
        from luria_substrate import realization
        with TemporaryDirectory() as tmp:
            src,dst=Path(tmp)/"src.db",Path(tmp)/"dst.db"
            ops=tuple(replace(op,version="9") if op.name=="query_result" else op
                      for op in realization.OPERATORS)
            with patch.object(realization,"OPERATORS",ops),RealizationRecord(src) as r:
                t=tx(r);typ=t.define_type();x=t.create(type_id=typ)
                q=t.define_relational_query(version=8,variables={"a":"t"},
                    parameters={"t":"type"},edges=[],filters=[],project=["a"])
                b=t.bind(q,{"t":typ})
                cq=t.define_composition_query(parameters={"x":"query_binding","t":"type"},
                    expression=["input","x",[["a","t"]]])
                cb=t.bind(cq,{"x":b,"t":typ});t.commit()
                old=r.query_result(cb)
                self.assertNotIn("aggregates",old)
            with self.assertRaises(IncompatiblePlan):RealizationRecord(src)
            self.assertEqual(migrate(src,dst).source_plan,"realization-v9")
            with RealizationRecord(dst) as r:self.assertEqual(r.query_result(cb),old)
