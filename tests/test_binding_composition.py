"""Independent raw graph oracle and live native-binding interface checks."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from project.binding_composition import Source, Composition, binding_plan
from project.reachability_pilot import transaction, uid


def oracle(record, claim, arg, rests, concludes, rejected):
    live = {oid:r for oid,_ in record.facts("identity")
            if not (r := record.revision(oid)).data["withdrawn"]}
    claims = {oid for oid,r in live.items() if r.data["type_id"]==claim}
    args = {oid for oid,r in live.items() if r.data["type_id"]==arg
            and r.data["standing"]!=rejected}
    edges = {tuple(r.data["relation"]) for r in live.values() if r.kind=="relation"}
    direct = {(c,p) for c,e,p in edges if e==rests and c in claims and p in claims}
    derived = {(c,g,p) for g,e,c in edges for h,f,p in edges
               if g==h and g in args and e==concludes and f==rests
               and c in claims and p in claims}
    pairs = direct | {(c,p) for c,_,p in derived}
    reach = set(pairs)
    while True:
        expanded = reach | {(a,d) for a,b in reach for c,d in pairs if b==c}
        if expanded==reach:
            break
        reach=expanded
    return direct,derived,pairs,{(a,b) for a,b in reach if a!=b}


class BindingCompositionTests(unittest.TestCase):
    def test_composition(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"graph.db",storage)

    def exercise(self,path,storage):
        claim,arg,rests,concludes,rejected,direct_id,derived_id=(uid(i) for i in range(1,8))
        spec=Composition(claim,(Source(direct_id,"c","p"),Source(derived_id,"c","p")))
        def open_db():
            return RealizationRecord(path,storage=storage,**binding_plan(spec))

        direct_def=dict(variables={"c":"claim","p":"claim"},
                        parameters={"claim":"type","rests":"predicate"},
                        edges=[["c","rests","p"]],filters=[],project=["c","p"])
        derived_def=dict(variables={"c":"claim","g":"arg","p":"claim"},
                         parameters={"claim":"type","arg":"type","rests":"predicate",
                                     "concludes":"predicate","reject":"term"},
                         edges=[["g","concludes","c"],["g","rests","p"]],
                         filters=[["g","not-standing","reject"]],project=["c","g","p"])
        # v6 is already merged. The independent v7 Boolean pilot preserves
        # this exact prior definition; no new prefix spelling is introduced.
        direct_params=dict(claim=claim,rests=rests)
        derived_params=dict(claim=claim,arg=arg,rests=rests,concludes=concludes,reject=rejected)

        def compare(r, *, blocked=False):
            if blocked:
                self.assertEqual(r.facts("bc_status"),{("blocked",)})
                self.assertFalse(r.facts("bc_pair"))
                self.assertFalse(r.facts("bc_reach"))
                return
            direct,derived,pairs,reach=oracle(r,claim,arg,rests,concludes,rejected)
            self.assertEqual(r.facts("bc_status"),{("ok",)})
            self.assertEqual(r.facts("bc_pair"),pairs)
            self.assertEqual(r.facts("bc_reach"),reach)
            for binding,expected in ((direct_id,direct),(derived_id,derived)):
                rows=r.lookup("bc_source_of",(binding,))
                manifest,=[json.loads(raw) for _,kind,raw in rows if kind=="manifest"]
                native=r.query_result(binding)
                self.assertEqual(manifest,{k:native[k] for k in ("query","query_revision","binding_revision","columns")})
                cols=[c["name"] for c in manifest["columns"]]
                witnesses=[json.loads(raw) for _,kind,raw in rows if kind=="witness"]
                self.assertEqual({tuple(x["id"] for x in witness["row"]) for witness in witnesses},
                                 {tuple(row[["c","p"].index(c)] for c in cols) for row in expected}
                                 if binding==direct_id else
                                 {tuple(row[["c","g","p"].index(c)] for c in cols) for row in expected})
                for witness in witnesses:
                    row=witness["row"]
                    self.assertEqual(witness["pair"],[row[cols.index(c)]["id"] for c in ("c","p")])
                    for ref in row:
                        self.assertEqual(ref["revision"],r.revision(ref["id"]).number)

        with open_db() as r:
            def apply(t, **kwargs):
                commit=t.commit()
                compare(r,**kwargs)
                return commit.operators
            t=transaction(r,"live source bindings and empty adjacency")
            t.define_type(object_id=claim); t.define_type(object_id=arg)
            t.define_predicate(object_id=rests); t.define_predicate(object_id=concludes)
            t.create("term",object_id=rejected)
            other=t.define_type()
            roots=[t.create(type_id=claim) for _ in range(4)]
            a,b=[t.create(type_id=claim) for _ in range(2)]
            g,h=[t.create(type_id=arg) for _ in range(2)]
            dq=t.define_relational_query(**direct_def)
            wq=t.define_relational_query(**derived_def)
            t.bind(dq,direct_params,object_id=direct_id)
            t.bind(wq,derived_params,object_id=derived_id)
            apply(t)
            t=transaction(r,"first edges and two witnesses")
            for root in roots: t.relate(root,rests,a)
            for witness in (g,h):
                t.relate(witness,concludes,a)
                t.relate(witness,rests,b)
            t.relate(b,rests,a)
            apply(t)
            closure=r.facts("bc_reach")
            t=transaction(r,"witness revision changes but pair does not")
            t.revise(g,code="FIXTURE-ARG")
            stats=apply(t)
            self.assertEqual(stats["bc_source"].evaluated,1)
            self.assertEqual(stats["bc_reach"].evaluated,0)
            t=transaction(r,"one of two witnesses rejected")
            t.revise(g,standing=rejected); stats=apply(t)
            self.assertEqual(stats["bc_reach"].evaluated,0)
            t=transaction(r,"direct and derived support the same pair")
            direct=t.relate(a,rests,b); stats=apply(t)
            self.assertEqual(stats["bc_reach"].evaluated,0)
            t=transaction(r,"last derived witness rejected; direct survives")
            t.revise(h,standing=rejected); stats=apply(t)
            self.assertEqual(stats["bc_reach"].evaluated,0)
            self.assertEqual(r.facts("bc_reach"),closure)
            t=transaction(r,"last support withdrawn")
            t.withdraw(direct); apply(t)
            self.assertNotEqual(r.facts("bc_reach"),closure)
            # Name-based projection tolerates presentation column reordering.
            t=transaction(r,"reorder source output schema")
            t.revise_relational_query(dq,**{**direct_def,"project":["p","c"]})
            stats=apply(t)
            self.assertEqual(stats["bc_reach"].evaluated,0)
            # The derived input is empty, but its interface still matters.
            t=transaction(r,"remove required column from empty source")
            t.revise_relational_query(wq,**{**derived_def,"project":["c","g"]})
            apply(t,blocked=True)
            self.assertIn((derived_id,"diagnostic","missing endpoint column: p"),r.facts("bc_source"))
            t=transaction(r,"restore interface")
            t.revise_relational_query(wq,**derived_def); apply(t)
            t=transaction(r,"change empty input's bound endpoint type")
            t.revise_binding(derived_id,wq,{**derived_params,"claim":other})
            apply(t,blocked=True)
            t=transaction(r,"restore compatible binding")
            t.revise_binding(derived_id,wq,derived_params); apply(t)
            t=transaction(r,"withdraw one source")
            t.withdraw(derived_id); apply(t,blocked=True)
            t=transaction(r,"restore source")
            t.restore(derived_id); apply(t)
            t=transaction(r,"veto an interface change")
            t.revise_relational_query(wq,**{**derived_def,"project":["c"]})
            def veto(candidate):
                compare(candidate,blocked=True)
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):
                t.commit(validate=veto)
            compare(r)
        with open_db() as r:
            compare(r)
            t=transaction(r,"first witness after reopen")
            t.revise(g,standing=None); t.commit()
            compare(r)
            self.assertEqual(r.facts("bc_reach"),closure)
        with self.assertRaises(IncompatiblePlan):
            RealizationRecord(path,storage=storage,**binding_plan(
                Composition(claim,(Source(direct_id,"c","p"),))))
