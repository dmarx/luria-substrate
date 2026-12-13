"""Independent revision-scan oracle for relationship-derived type domains."""
from dataclasses import replace
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate import RealizationRecord, Segment, BlockedView, InvalidMutation, IncompatiblePlan
from luria_substrate.journal import Journal, JournalError
from luria_substrate.project_record import check, resolve
from luria_substrate.migration import migrate

ROOT=Path(__file__).resolve().parents[1]/"record"/"transactions"


def tx(r):
    return r.transaction(actor="test",reason="dynamic domain fixture")


def oracle(r, root, predicate, direction="incoming", transitive=True):
    """Full scan of revisions and fixed-point edge expansion, no query indexes."""
    revisions={i:r.revision(i) for i,_ in r.facts("identity")}
    types={i for i,v in revisions.items() if v.kind=="type" and not v.data["withdrawn"]}
    edges={tuple(v.data["relation"]) for v in revisions.values()
           if v.kind=="relation" and not v.data["withdrawn"] and v.data["relation"]}
    pairs={(t,s) if direction=="incoming" else (s,t)
           for s,p,t in edges if p==predicate and s in types and t in types}
    reached={root}
    while True:
        expanded=reached|{t for s,t in pairs if s in reached}
        if expanded==reached or not transitive:
            reached=expanded
            break
        reached=expanded
    domain=reached-{root}
    members=sorted((v.data["code"] or "",i) for i,v in revisions.items()
        if v.kind=="fragment" and not v.data["withdrawn"] and v.data["type_id"] in domain)
    return sorted(domain),[i for _,i in members]


def query(t,root,pred,direction="incoming",mode="transitive",kind="fragment"):
    q=t.define_expression_query(version=5,kind=kind,order="code",
        types=[["reachable","root","p",direction,mode]],parameters={"root":"type","p":"predicate"},where=["all"])
    b=t.bind(q,{"root":root,"p":pred})
    return q,b,t.view([Segment.query(b)])


class DynamicDomainTests(unittest.TestCase):
    def compare(self,r,b,v,root,pred,direction="incoming",transitive=True):
        domain,members=oracle(r,root,pred,direction,transitive)
        actual=r.query_result(b)
        self.assertEqual(actual["candidate_types"],domain)
        self.assertEqual(actual["members"],members)
        self.assertEqual(r.preview(v).manifest["queries"][b],actual)
        return members

    def test_mutations_and_reopen(self):
        for storage in ("json","compact","interned"):
            with self.subTest(storage=storage),tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/"r.db"
                with RealizationRecord(path,storage=storage) as r:
                    t=tx(r); root,a,b,c,empty,unrelated=[t.create("type") for _ in range(6)]
                    pred,other=[t.create("predicate") for _ in range(2)]
                    aa=t.fragment("A",type_id=a,code="A")
                    bb=t.fragment("B",type_id=b,code="B")
                    cc=t.fragment("C",type_id=c,code="C")
                    t.fragment("root",type_id=root,code="ROOT")
                    bogus=t.create()
                    # non-type paths are deliberately excluded, not bridges
                    t.relate(bogus,pred,root); t.relate(unrelated,pred,bogus)
                    t.fragment("unrelated",type_id=unrelated)
                    q,bind,v=query(t,root,pred)
                    _,direct,dv=query(t,root,pred,mode="direct")
                    _,forward,fv=query(t,c,pred,direction="outgoing")
                    t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[])
                    qr,br=r.get(q).payload,r.get(bind).payload
                    t=tx(r); edge=t.relate(a,pred,root); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa])
                    t=tx(r); dup=t.relate(a,pred,root); stats=t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    t=tx(r); t.withdraw(edge); stats=t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    t=tx(r); ba=t.relate(b,pred,a); ca=t.relate(c,pred,a); cb=t.relate(c,pred,b); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa,bb,cc])
                    self.assertEqual(self.compare(r,direct,dv,root,pred,transitive=False),[aa])
                    self.compare(r,forward,fv,c,pred,direction="outgoing")
                    # Cycle includes root as reachable by positive path, but
                    # proper reachability excludes root unconditionally.
                    t=tx(r); cycle=t.relate(root,pred,c); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa,bb,cc])
                    t=tx(r); cap=t.capture(v); t.commit(); frozen=r.capture_manifest(cap)
                    t=tx(r); ec=t.relate(empty,pred,c); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa,bb,cc])
                    self.assertEqual(r.freshness(cap),"stale") # empty domain change
                    t=tx(r); ee=t.fragment("E",type_id=empty,code="E"); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa,bb,cc,ee])
                    t=tx(r); t.relate(a,other,root); stats=t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    t=tx(r); t.withdraw(ca); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa,bb,cc,ee])
                    t=tx(r); t.withdraw(b); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa])
                    t=tx(r); t.restore(b); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa,bb,cc,ee])
                    h=r.head
                    t=tx(r); t.withdraw(dup)
                    def reject(candidate):
                        self.assertEqual(candidate.query_result(bind)["members"],[])
                        raise RuntimeError("veto")
                    with self.assertRaisesRegex(RuntimeError,"veto"): t.commit(validate=reject)
                    self.assertEqual(r.head,h)
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa,bb,cc,ee])
                    t=tx(r); t.withdraw(dup); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[])
                    t=tx(r); t.restore(dup); t.commit()
                    t=tx(r); t.withdraw(root); t.commit()
                    with self.assertRaises(BlockedView): r.query_result(bind)
                    t=tx(r); t.restore(root); t.commit()
                    t=tx(r); t.withdraw(pred); t.commit()
                    with self.assertRaises(BlockedView): r.query_result(bind)
                    t=tx(r); t.restore(pred); t.commit()
                    self.assertEqual(self.compare(r,bind,v,root,pred),[aa,bb,cc,ee])
                    self.assertEqual(r.get(q).payload,qr); self.assertEqual(r.get(bind).payload,br)
                    self.assertEqual(r.capture_manifest(cap),frozen)
                with RealizationRecord(path,storage=storage) as r:
                    self.compare(r,bind,v,root,pred)
                    self.compare(r,direct,dv,root,pred,transitive=False)
                    self.compare(r,forward,fv,c,pred,direction="outgoing")
                    self.assertEqual(r.capture_manifest(cap),frozen)

    def test_independent_consumers_track_empty_reads(self):
        # OBS-052: a shared cache above Reader can leave the second partition
        # stale. Two bindings of the same definition must both subscribe.
        for storage in ("json","compact","interned"):
            with self.subTest(storage=storage),RealizationRecord(storage=storage) as r:
                t=tx(r)
                root,child=t.create("type"),t.create("type")
                pred=t.create("predicate")
                q,b,v=query(t,root,pred)
                b2=t.bind(q,{"root":root,"p":pred})
                v2=t.view([Segment.query(b2)])
                t.commit()
                self.compare(r,b,v,root,pred)
                self.compare(r,b2,v2,root,pred)
                t=tx(r); t.relate(child,pred,root); t.commit()
                self.compare(r,b,v,root,pred)
                self.compare(r,b2,v2,root,pred)
                t=tx(r); m=t.fragment("first",type_id=child); t.commit()
                self.assertEqual(self.compare(r,b,v,root,pred),[m])
                self.assertEqual(self.compare(r,b2,v2,root,pred),[m])

    def test_validation_and_v4_copy(self):
        from luria_substrate import realization
        with tempfile.TemporaryDirectory() as tmp:
            source,target=Path(tmp)/"old",Path(tmp)/"new"
            previous=tuple(replace(op,version="4") if op.name=="query_result" else op for op in realization.OPERATORS)
            with patch.object(realization,"OPERATORS",previous),RealizationRecord(source) as r:
                t=tx(r); typ=t.create("type"); f=t.fragment("legacy",type_id=typ)
                q=t.define_expression_query(types=["t"],parameters={"t":"type"},where=["type","t"])
                b=t.bind(q,{"t":typ}); v=t.view([Segment.query(b)]); t.commit()
                t=tx(r); cap=t.capture(v); t.commit()
                frozen=r.capture_manifest(cap); result=r.query_result(b)
            with self.assertRaises(IncompatiblePlan): RealizationRecord(source)
            report=migrate(source,target,expected_head=2)
            self.assertEqual(report.source_plan,"realization-v4")
            with RealizationRecord(target) as r:
                self.assertEqual(r.query_result(b),result)
                self.assertEqual(r.capture_manifest(cap),frozen)
                self.assertEqual(r.freshness(cap),"fresh")
                t=tx(r); pred=t.create("predicate"); t.commit()
                for version,selector in [(4,["reachable","root","p","incoming","transitive"]),
                    (5,["reachable","root","p","sideways","transitive"]),
                    (5,["reachable","root","p","incoming","unbounded"])]:
                    h=r.head; t=tx(r)
                    t.define_expression_query(version=version,types=[selector],parameters={"root":"type","p":"predicate"},where=["all"],kind="fragment")
                    with self.assertRaises(InvalidMutation): t.commit()
                    self.assertEqual(r.head,h)
                # Explicitly adding the root selector includes its members.
                t=tx(r); q=t.define_expression_query(version=5,kind="fragment",types=["root",["reachable","root","p","incoming","transitive"]],parameters={"root":"type","p":"predicate"},where=["all"])
                b=t.bind(q,{"root":typ,"p":pred}); t.commit()
                self.assertEqual(r.query_result(b)["members"],[f])

    def test_scope_validators_fail_closed(self):
        # Test each restricted consumer against an empty dynamic domain.
        # Existing Journal candidate validation must reject, not accept
        # today and silently expand into forbidden material tomorrow.
        for consumer in ("document","evidence"):
            with self.subTest(consumer=consumer),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/"journal"; shutil.copytree(ROOT,root)
                with Journal(root,validate=check) as j:
                    r=j.record; h=r.head
                    t=tx(r); typ=t.create("type"); p=t.create("predicate")
                    _,b,_=query(t,typ,p,kind="composition")
                    if consumer=="document":
                        from luria_substrate.documentation import inspect
                        v=inspect(r,resolve(r,"DOC-REQUIREMENTS")).publication_view
                    else:
                        pub=r.get(resolve(r,"PUB-INTERCHANGE"))
                        v=pub.data["properties"][resolve(r,"publication-definition")]["evidence_view"]
                    t.revise_view(v,[*map(lambda row:Segment(*row),r.get(v).data["realization"]["segments"]),Segment.query(b)])
                    with self.assertRaisesRegex(JournalError,"candidate domain"):
                        j.append(t)
                    self.assertEqual(r.head,h)
