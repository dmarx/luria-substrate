"""Independent revision-scan oracle for one-hop predicates."""
import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from luria_substrate import RealizationRecord, Placement, Segment, InvalidMutation, BlockedView, IncompatiblePlan
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.migration import migrate

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


def transaction(r):
    return r.transaction(actor="test", reason="relational fixture")


def material(t, text, **kwargs):
    f = t.fragment(text)
    return t.composition([Placement.slice(f, 0, len(text))], **kwargs)


def oracle(r, b):
    """Evaluate native revisions and assertions, not projected edges."""
    objects = {oid: r.revision(oid) for oid, _ in r.facts("identity")}
    binding = objects[b].data["realization"]
    q = objects[binding["query"]].data["realization"]
    params = binding["params"]
    edges = {tuple(v.data["relation"]) for v in objects.values()
             if v.kind == "relation" and not v.data["withdrawn"] and v.data["relation"]}
    def match(oid, node):
        d = objects[oid].data
        op, *args = node
        if op == "and": return all(match(oid, n) for n in args)
        if op == "or": return any(match(oid, n) for n in args)
        if op == "not": return not match(oid, args[0])
        if op == "identity": return oid == params[args[0]]
        if op == "type": return d["type_id"] == params[args[0]]
        if op == "standing": return d["standing"] == params[args[0]]
        if op == "lifecycle":
            return args[0] == ("superseded" if d["successors"] else "withdrawn" if d["withdrawn"] else "live")
        if op == "present": return args[0] in d["properties"]
        if op == "absent": return args[0] not in d["properties"]
        if op == "eq":
            return args[0] in d["properties"] and json.dumps(d["properties"][args[0]], sort_keys=True) == json.dumps(params[args[1]], sort_keys=True)
        if op == "outgoing":
            return any(s == oid and p == params[args[0]] and match(t, args[1]) for s,p,t in edges)
        if op == "incoming":
            return any(t == oid and p == params[args[0]] and match(s, args[1]) for s,p,t in edges)
        raise AssertionError(op)
    candidates = {params[x] for x in q["types"]}
    return [oid for _,oid in sorted(((v.data["code"] or "") if q["order"] == "code" else "", oid)
              for oid,v in objects.items() if v.kind in ("fragment","composition")
              and q["kind"] in (None,v.kind) and not v.data["withdrawn"]
              and v.data["type_id"] in candidates and match(oid,q["where"]))]


class RelationalTests(unittest.TestCase):
    def compare(self, r, b, v):
        expected = oracle(r, b)
        self.assertEqual(r.query_result(b)["members"], expected)
        self.assertEqual(r.preview(v).manifest["queries"][b], r.query_result(b))
        return expected

    def test_negative_edges_endpoint_lifecycle_and_duplicates(self):
        for storage in ("json","compact","interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/"r.db"
                with RealizationRecord(path, storage=storage) as r:
                    t = transaction(r)
                    typ = t.create("type")
                    premise_type = t.create("type")
                    active = t.create("term")
                    proposed = t.create("term")
                    field = t.create("field")
                    pred = t.create("predicate")
                    a = material(t,"A",type_id=typ,code="A")
                    b = material(t,"B",type_id=typ,code="B")
                    target = material(t,"P",type_id=premise_type,standing=active,properties={field:True},code="P")
                    successor = material(t,"S",type_id=premise_type,code="S")
                    q = t.define_expression_query(version=3,types=["t"],parameters={"t":"type","p":"predicate","active":"term","value":"json","pt":"type"},
                        where=["not",["outgoing","p",["and",["type","pt"],["standing","active"],["lifecycle","live"],["eq",field,"value"]]]],
                        order="code")
                    bind = t.bind(q,{"t":typ,"p":pred,"active":active,"pt":premise_type,"value":True})
                    v = t.view([Segment.query(bind)])
                    iq = t.define_expression_query(version=3,types=["t"],parameters={"t":"type","p":"predicate","source":"identity"},
                        where=["incoming","p",["identity","source"]])
                    ib = t.bind(iq,{"t":premise_type,"p":pred,"source":a})
                    iv = t.view([Segment.query(ib)])
                    sq = t.define_expression_query(version=3,types=["t"],parameters={"t":"type","p":"predicate"},
                        where=["outgoing","p",["lifecycle","superseded"]])
                    sb = t.bind(sq,{"t":typ,"p":pred})
                    sv = t.view([Segment.query(sb)])
                    t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(self.compare(r,ib,iv),[])
                    t = transaction(r); edge = t.relate(a,pred,target); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    self.assertEqual(self.compare(r,ib,iv),[target])
                    before = r.preview(v).digest
                    t = transaction(r); dup = t.relate(a,pred,target); stats = t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    self.assertEqual(r.preview(v).digest,before)
                    t = transaction(r); t.withdraw(edge); stats = t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    self.assertEqual(r.preview(v).digest,before)
                    t = transaction(r); cap = t.capture(v); t.commit()
                    frozen = r.capture_manifest(cap)
                    t = transaction(r); t.revise(target,standing=proposed); stats = t.commit().operators
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(r.freshness(cap),"stale")
                    print("RELATIONAL_LOCALITY",storage,"endpoint edit",stats["query_result"].evaluated,"bindings")
                    t = transaction(r); t.revise(target,standing=active,properties={field:False}); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    t = transaction(r); t.revise(target,properties={field:True}); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    t = transaction(r); t.revise(target,type_id=typ); t.commit()
                    self.assertIn(a,self.compare(r,bind,v))
                    t = transaction(r); t.revise(target,type_id=premise_type); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    t = transaction(r); t.withdraw(target); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(self.compare(r,sb,sv),[])
                    t = transaction(r); t.restore(target); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    t = transaction(r); t.supersede(target,[successor]); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(self.compare(r,sb,sv),[a])
                    t = transaction(r); t.restore(target); t.commit()
                    self.assertEqual(self.compare(r,sb,sv),[])
                    self.assertEqual(self.compare(r,bind,v),[b])
                    t = transaction(r); t.withdraw(dup); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(self.compare(r,ib,iv),[])
                    t = transaction(r); t.restore(edge); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    t = transaction(r); t.withdraw(pred); t.commit()
                    for x in (bind,ib,sb):
                        with self.assertRaises(BlockedView): r.query_result(x)
                    t = transaction(r); t.restore(pred); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    t = transaction(r); t.create(); stats = t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    h = r.head
                    t = transaction(r); t.withdraw(edge)
                    def reject(candidate):
                        self.assertEqual(candidate.query_result(bind)["members"],[a,b])
                        raise RuntimeError("veto")
                    with self.assertRaisesRegex(RuntimeError,"veto"): t.commit(validate=reject)
                    self.assertEqual(r.head,h)
                    self.assertEqual(self.compare(r,bind,v),[b])
                    self.assertEqual(r.capture_manifest(cap),frozen)
                with RealizationRecord(path,storage=storage) as r:
                    self.compare(r,bind,v); self.compare(r,ib,iv); self.compare(r,sb,sv)
                    self.assertEqual(r.capture_manifest(cap),frozen)

    def test_validation_version_and_revision(self):
        with RealizationRecord() as r:
            t = transaction(r); typ=t.create("type"); pred=t.create("predicate")
            q=t.define_expression_query(types=["t"],parameters={"t":"type"},where=["type","t"])
            b=t.bind(q,{"t":typ}); v=t.view([Segment.query(b)]); t.commit()
            shape=dict(types=["t"],parameters={"t":"type","p":"predicate"},where=["outgoing","p",["lifecycle","live"]])
            t=transaction(r); t.revise_expression_query(q,version=3,**shape); t.commit()
            self.assertEqual(r.preview(v).status,"blocked")
            t=transaction(r); t.revise_binding(b,q,{"t":typ,"p":pred}); t.commit()
            self.assertEqual(self.compare(r,b,v),[])
            h=r.head
            for version,node in [(2,shape["where"]),(3,["outgoing","p",["incoming","p",["lifecycle","live"]]]),(3,["outgoing","p",["lifecycle","unknown"]])]:
                t=transaction(r); t.revise_expression_query(q,version=version,**{**shape,"where":node})
                with self.assertRaises(InvalidMutation): t.commit()
                self.assertEqual(r.head,h)
            t=transaction(r); t.revise_binding(b,q,{"t":typ,"p":typ})
            with self.assertRaises(InvalidMutation): t.commit()
            self.assertEqual(r.head,h)

    def test_previous_expression_plan_migration(self):
        from luria_substrate import realization
        previous=tuple(replace(op,version="2",reads=tuple(p for p in op.reads if p not in ("incoming","outgoing"))) if op.name=="query_result" else op for op in realization.OPERATORS)
        with tempfile.TemporaryDirectory() as tmp:
            source,target=Path(tmp)/"old",Path(tmp)/"new"
            with patch.object(realization,"OPERATORS",previous),RealizationRecord(source) as r:
                t=transaction(r); typ=t.create("type"); f=t.fragment("source",type_id=typ)
                q=t.define_expression_query(types=["t"],parameters={"t":"type"},where=["type","t"])
                b=t.bind(q,{"t":typ}); v=t.view([Segment.query(b)]); t.commit()
                t=transaction(r); cap=t.capture(v); t.commit()
                frozen=r.capture_manifest(cap); result=r.query_result(b)
            with self.assertRaises(IncompatiblePlan): RealizationRecord(source)
            report=migrate(source,target,expected_head=2)
            self.assertEqual(report.source_plan,"realization-v2")
            with RealizationRecord(target) as r:
                self.assertEqual(r.capture_manifest(cap),frozen)
                self.assertEqual(r.query_result(b),result)
                self.assertEqual(r.freshness(cap),"fresh")

    def test_project_queries(self):
        with Journal(ROOT,validate=check) as j:
            r=j.record
            for code in ("EVIDENCE-GAPS-BINDING","RETIRED-PREMISES-BINDING"):
                b=resolve(r,code)
                self.assertEqual(r.query_result(b)["members"],oracle(r,b))
                print("NATIVE_RELATIONAL_SELECTION",code,len(oracle(r,b)))
