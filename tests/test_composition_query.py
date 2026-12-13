"""Native composition: raw revision-graph oracle, interface and cycle tests."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from luria_substrate import RealizationRecord, Segment, BlockedView, InvalidMutation, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from luria_substrate.migration import migrate


def tx(r):
    return r.transaction(actor="test", reason="native composition fixture")


def raw_oracle(r,claim,arg,rests,concludes,rejected):
    live={oid:v for oid,_ in r.facts("identity")
          if not (v:=r.revision(oid)).data["withdrawn"]}
    claims={oid for oid,v in live.items() if v.data["type_id"]==claim}
    args={oid for oid,v in live.items() if v.data["type_id"]==arg and v.data["standing"]!=rejected}
    edges={tuple(v.data["relation"]) for v in live.values() if v.kind=="relation"}
    direct={(c,p) for c,e,p in edges if e==rests and c in claims and p in claims}
    witnesses={(c,g,p) for g,e,c in edges for h,f,p in edges
               if g==h and g in args and e==concludes and f==rests and c in claims and p in claims}
    pairs=direct|{(c,p) for c,g,p in witnesses}
    closure=set(pairs)
    while True:
        expanded=closure|{(a,d) for a,b in closure for c,d in pairs if b==c}
        if closure==expanded:
            break
        closure=expanded
    return pairs,{(a,b) for a,b in closure if a!=b}


class CompositionQueryTests(unittest.TestCase):
    def test_live_composition(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"record.db",storage)

    def exercise(self,path,storage):
        def check(r):
            pairs,closure=raw_oracle(r,claim,arg,rests,concludes,rejected)
            for b,expected in ((union,pairs),(reach,closure),(other,closure)):
                result=r.query_result(b)
                self.assertEqual(result["columns"],[
                    {"name":"c","kind":"identity","type":claim},
                    {"name":"p","kind":"identity","type":claim}])
                self.assertEqual([tuple(ref["id"] for ref in row) for row in result["rows"]],sorted(expected))
                for row in result["rows"]:
                    for ref in row:
                        revision=r.revision(ref["id"])
                        self.assertEqual((ref["revision"],ref["commit"],ref["kind"]),
                                         (revision.number,revision.commit,revision.kind))
                for pin in result["inputs"].values():
                    answer=r.query_result(pin["binding"])
                    self.assertEqual(pin["query_revision"],answer["query_revision"])
                    self.assertEqual(pin["binding_revision"],answer["binding_revision"])
                    encoded=json.dumps(answer,sort_keys=True,ensure_ascii=True,separators=(",",":"))
                    self.assertEqual(pin["result_digest"],hashlib.sha256(encoded.encode("ascii")).hexdigest())
        def blocked(r,*ids,reason=None):
            for oid in ids:
                with self.assertRaises(BlockedView) as cm:r.query_result(oid)
                if reason:self.assertIn(reason,str(cm.exception))
        with RealizationRecord(path,storage=storage) as r:
            t=tx(r)
            claim,arg,wrong=(t.define_type() for _ in range(3))
            rests,concludes=(t.define_predicate() for _ in range(2))
            rejected=t.create("term")
            a,b,c=[t.create(type_id=claim) for _ in range(3)]
            g,h=[t.create(type_id=arg) for _ in range(2)]
            dd=dict(version=8,variables={"c":"claim","p":"claim"},
                parameters={"claim":"type","rests":"predicate"},edges=[["c","rests","p"]],
                filters=[],project=["c","p"])
            wd=dict(version=8,variables={"conclusion":"claim","g":"arg","premise":"claim"},
                parameters={"claim":"type","arg":"type","rests":"predicate","concludes":"predicate","reject":"term"},
                edges=[["g","concludes","conclusion"],["g","rests","premise"]],
                filters=[["g",["not",["standing","reject"]]]],project=["conclusion","g","premise"])
            dq=t.define_relational_query(**dd); wq=t.define_relational_query(**wd)
            dp={"claim":claim,"rests":rests}
            wp={**dp,"arg":arg,"concludes":concludes,"reject":rejected}
            direct=t.bind(dq,dp); witnesses=t.bind(wq,wp)
            up={"direct":"query_binding","derived":"query_binding","claim":"type"}
            ue=["union",["input","direct",[["c","claim"],["p","claim"]]],
                ["project",["input","derived",[["conclusion","claim"],["premise","claim"]]],
                 [["c","conclusion"],["p","premise"]]]]
            uq=t.define_composition_query(parameters=up,expression=ue)
            ub={"direct":direct,"derived":witnesses,"claim":claim}
            union=t.bind(uq,ub)
            rp={"relation":"query_binding","claim":"type"}
            re=["reach",["input","relation",[["c","claim"],["p","claim"]]]]
            rq=t.define_composition_query(parameters=rp,expression=re)
            rb={"relation":union,"claim":claim}
            reach=t.bind(rq,rb); other=t.bind(rq,rb)
            t.commit();check(r)
            t=tx(r)
            t.relate(a,rests,b)
            for w in (g,h):
                t.relate(w,concludes,b);t.relate(w,rests,c)
            cycle=t.relate(c,rests,a)
            t.commit();check(r)
            before=r.query_result(union)
            t=tx(r);t.revise(g,standing=rejected);t.commit();check(r)
            after=r.query_result(union)
            self.assertEqual(before["rows"],after["rows"])
            self.assertNotEqual(before["inputs"],after["inputs"])
            t=tx(r);t.revise(h,standing=rejected);t.commit();check(r)
            t=tx(r);t.revise_relational_query(wq,**{**wd,"project":["conclusion","g"]});t.commit()
            blocked(r,union,reach,other,reason="incompatible composition input")
            t=tx(r);t.revise_relational_query(wq,**{**wd,"project":["premise","g","conclusion"]});t.commit();check(r)
            t=tx(r);t.revise_binding(witnesses,wq,{**wp,"claim":wrong});t.commit()
            blocked(r,union,reach,other,reason="incompatible composition input")
            t=tx(r);t.revise_binding(witnesses,wq,wp);t.commit();check(r)
            t=tx(r);t.revise_binding(reach,rq,{"relation":reach,"claim":claim});t.commit()
            blocked(r,reach,reason="cyclic composition")
            self.assertTrue(r.query_result(other)["rows"])
            t=tx(r);t.revise_binding(reach,rq,{"relation":other,"claim":claim})
            t.revise_binding(other,rq,{"relation":reach,"claim":claim});t.commit()
            blocked(r,reach,other,reason="cyclic composition")
            t=tx(r);t.revise_binding(reach,rq,rb);t.revise_binding(other,rq,rb);t.commit();check(r)
            t=tx(r);t.withdraw(witnesses);t.commit()
            blocked(r,union,reach,other,reason="withdrawn")
            t=tx(r);t.restore(witnesses);t.commit();check(r)
            t=tx(r);t.revise(h,standing=None)
            def veto(candidate):
                check(candidate)
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):t.commit(validate=veto)
            check(r)
            t=tx(r);t.view([Segment.query(reach)])
            with self.assertRaises(InvalidMutation):t.commit()
        with RealizationRecord(path,storage=storage) as r:
            check(r)
            t=tx(r);t.revise(h,standing=None);t.withdraw(cycle);t.commit();check(r)
            t=tx(r);t.withdraw(claim);t.commit();blocked(r,union,reach,other)
            t=tx(r);t.restore(claim);t.commit();check(r)

    def test_expression_validation_and_binding_limit(self):
        with RealizationRecord() as r:
            t=tx(r);typ=t.define_type();other=t.define_type()
            q=t.define_relational_query(version=8,variables={"a":"t"},parameters={"t":"type"},
                edges=[],filters=[],project=["a"])
            base=t.bind(q,{"t":typ});t.commit()
            p={"x":"query_binding","t":"type"}
            node=["input","x",[["a","t"]]]
            for invalid in (["union",node],["project",node,[["b","missing"]]],
                            ["reach",node],["input","x",[["a","t"],["a","t"]]],
                            ["union",node,["project",node,[["b","a"]]]]):
                t=tx(r);t.define_composition_query(parameters=p,expression=invalid)
                with self.assertRaises(InvalidMutation):t.commit()
            expr=node
            for _ in range(32):expr=["project",expr,[["a","a"]]]
            t=tx(r);t.define_composition_query(parameters=p,expression=expr)
            with self.assertRaises(InvalidMutation):t.commit()
            t=tx(r);q=t.define_composition_query(parameters=p,expression=node)
            chain=base
            for _ in range(32):chain=t.bind(q,{"x":chain,"t":typ})
            t.commit()
            with self.assertRaisesRegex(BlockedView,"dependency limit"):r.query_result(chain)

    def test_v8_verified_copy(self):
        from luria_substrate import realization
        with TemporaryDirectory() as tmp:
            src,dst=Path(tmp)/"src.db",Path(tmp)/"dst.db"
            ops=tuple(replace(op,version="8") if op.name=="query_result" else op
                      for op in realization.OPERATORS)
            with patch.object(realization,"OPERATORS",ops),RealizationRecord(src) as r:
                t=tx(r);typ=t.define_type();x=t.create(type_id=typ)
                q=t.define_relational_query(version=8,variables={"a":"t"},
                    parameters={"t":"type"},edges=[],filters=[],project=["a"])
                b=t.bind(q,{"t":typ});t.commit();old=r.query_result(b)
            with self.assertRaises(IncompatiblePlan):RealizationRecord(src)
            self.assertEqual(migrate(src,dst).source_plan,"realization-v8")
            with RealizationRecord(dst) as r:self.assertEqual(r.query_result(b),old)
