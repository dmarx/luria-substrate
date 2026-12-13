"""Independent raw-revision oracle for #127 direct vs split argument traversal."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from project.composed_adjacency import ArgumentGraph, argument_plan
from project.reachability_pilot import transaction, uid


def oracle(r, spec):
    revisions = {x:r.revision(x) for x,_ in r.facts("identity")}
    live = {x:v for x,v in revisions.items() if not v.data["withdrawn"]}
    if not set(spec.ids) <= live.keys():
        return "blocked", set(), set(), set()
    claims = {x for x,v in live.items() if v.data["type_id"]==spec.claim}
    args = {x for x,v in live.items() if v.data["type_id"]==spec.argument
            and v.data["standing"]!=spec.rejected}
    edges = {tuple(v.data["relation"]) for v in live.values() if v.kind=="relation"}
    # Full cross-product of asserted edge sets, not keyed traversal.
    witnesses = {(c,g,p) for g,a,c in edges for h,b,p in edges
                 if g==h and g in args and a==spec.concludes and b==spec.rests
                 and c in claims and p in claims}
    pairs = {(x,y) for x,p,y in edges if p==spec.rests and x in claims and y in claims}
    pairs |= {(c,p) for c,_,p in witnesses}
    closure = set(pairs)
    while True:
        expanded = closure | {(a,d) for a,b in closure for c,d in pairs if b==c}
        if expanded==closure:
            break
        closure=expanded
    return "ok",witnesses,pairs,{(x,y) for x,y in closure if x!=y}


class ComposedAdjacencyTests(unittest.TestCase):
    def test_composed_adjacency(self):
        for storage in FORMATS:
            for mode in ("direct","split"):
                with self.subTest(storage=storage,mode=mode),TemporaryDirectory() as tmp:
                    self.exercise(Path(tmp)/"graph.db",storage,mode)

    def exercise(self,path,storage,mode):
        spec=ArgumentGraph(*(uid(i) for i in range(1,6)))
        def open_db():
            return RealizationRecord(path,storage=storage,**argument_plan(spec,mode))

        def compare(r):
            status,witnesses,pairs,reach=oracle(r,spec)
            self.assertEqual(r.facts("ag_status"),{(status,)})
            self.assertEqual(r.facts("ag_reach"),reach)
            if mode=="split":
                self.assertEqual(r.facts("ag_witness"),witnesses)
                self.assertEqual(r.facts("ag_pair"),pairs)

        def apply(t):
            commit=t.commit()
            compare(r)
            return commit.operators

        with open_db() as r:
            t=transaction(r,"shared roots and a derived pair with two witnesses")
            claim=t.define_type(object_id=spec.claim)
            arg=t.define_type(object_id=spec.argument)
            rests=t.define_predicate(object_id=spec.rests)
            concludes=t.define_predicate(object_id=spec.concludes)
            rejected=t.create("term",object_id=spec.rejected)
            roots=[t.create(type_id=claim) for _ in range(6)]
            a,b,c=[t.create(type_id=claim) for _ in range(3)]
            g,h=[t.create(type_id=arg) for _ in range(2)]
            unrelated=t.create(type_id=arg)
            for x in roots:
                t.relate(x,rests,a)
            for x in (g,h):
                t.relate(x,concludes,a)
                t.relate(x,rests,b)
            # Cycle and a separate direct branch.
            t.relate(b,rests,a)
            t.relate(b,rests,c)
            t.relate(unrelated,rests,c)
            apply(t)
            before=r.facts("ag_reach")
            t=transaction(r,"reject one witness without changing projected adjacency")
            t.revise(g,standing=rejected)
            stats=apply(t)
            self.assertEqual(r.facts("ag_reach"),before)
            if mode=="split":
                self.assertEqual(stats["ag_witness"].evaluated,1)
                self.assertEqual(stats["ag_reach"].evaluated,0)
            else:
                self.assertGreaterEqual(stats["ag_reach"].evaluated,len(roots))
            t=transaction(r,"last witness rejected")
            t.revise(h,standing=rejected); apply(t)
            self.assertNotEqual(r.facts("ag_reach"),before)
            t=transaction(r,"new direct support for same pair")
            edge=t.relate(a,rests,b); apply(t)
            self.assertEqual(r.facts("ag_reach"),before)
            t=transaction(r,"restore derived support alongside direct")
            t.revise(g,standing=None); stats=apply(t)
            if mode=="split":
                self.assertEqual(stats["ag_reach"].evaluated,0)
            t=transaction(r,"withdraw direct support; derived pair remains")
            t.withdraw(edge); stats=apply(t)
            self.assertEqual(r.facts("ag_reach"),before)
            if mode=="split":
                self.assertEqual(stats["ag_reach"].evaluated,0)
            t=transaction(r,"veto a topology change")
            t.withdraw(b)
            def veto(candidate):
                compare(candidate)
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):
                t.commit(validate=veto)
            compare(r)
            self.assertEqual(r.facts("ag_reach"),before)
        with open_db() as r:
            compare(r)
            # Empty adjacency subscriptions survive reopening.
            t=transaction(r,"add first conclusion to argument with a premise")
            t.relate(unrelated,concludes,a); apply(t)
            for obj in (b,g,rests,concludes,rejected,claim,arg):
                for operation in ("withdraw","restore"):
                    t=transaction(r,operation)
                    getattr(t,operation)(obj)
                    apply(t)
        with self.assertRaises(IncompatiblePlan):
            RealizationRecord(path,storage=storage,**argument_plan(spec,
                "split" if mode=="direct" else "direct"))
