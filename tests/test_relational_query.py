"""Independent revision-scan oracle and discriminating #126 relational fixtures."""
from dataclasses import replace
from itertools import product
from pathlib import Path
import tempfile
import unittest

from luria_substrate import RealizationRecord, Segment, InvalidMutation, BlockedView, IncompatiblePlan
from luria_substrate.migration import migrate


def tx(r):
    return r.transaction(actor="test", reason="typed relational match fixture")


def oracle(r, binding):
    """Enumerate full typed assignments and check raw revision triples.
    No query helper, adjacency/type index, or shared evaluator implementation.
    """
    bd = r.revision(binding).data["realization"]
    spec = r.revision(bd["query"]).data["realization"]
    params = bd["params"]
    revisions = {oid: r.revision(oid) for oid, _ in r.facts("identity")}
    edges = {tuple(v.data["relation"]) for v in revisions.values()
             if v.kind == "relation" and not v.data["withdrawn"]}
    names = list(spec["variables"])
    candidates = [[i for i, v in revisions.items() if not v.data["withdrawn"]
                   and v.data["type_id"] == params[spec["variables"][name]]]
                  for name in names]
    result = set()
    for values in product(*candidates):
        a = dict(zip(names, values))
        if not all((a[s], params[p], a[t]) in edges for s, p, t in spec["edges"]):
            continue
        if any((revisions[a[f[0]]].data["standing"] == params[f[2]]) != (f[1] == "standing")
               for f in spec["filters"]):
            continue
        result.add(tuple((a[n], revisions[a[n]].number) for n in spec["project"]))
    return sorted(result)


def define(t, claim, arg, concludes, rests, rejected, project, **kwargs):
    q = t.define_relational_query(
        variables={"c":"claim", "g":"arg", "p":"claim"},
        parameters={"claim":"type", "arg":"type", "c":"predicate",
                    "r":"predicate", "reject":"term"},
        edges=[["g","c","c"],["g","r","p"]],
        filters=[["g","not-standing","reject"]], project=project, **kwargs)
    b = t.bind(q, {"claim":claim, "arg":arg, "c":concludes, "r":rests, "reject":rejected})
    return q,b


class RelationalQueryTests(unittest.TestCase):
    def compare(self, r, b):
        answer = r.query_result(b)
        self.assertEqual(answer["result_kind"], "rows")
        actual = [tuple((ref["id"], ref["revision"]) for ref in row) for row in answer["rows"]]
        self.assertEqual(actual, oracle(r,b))
        return actual

    def test_witness_exchange_and_blocking(self):
        for storage in ("json","compact","interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/"record.db"
                with RealizationRecord(path, storage=storage) as r:
                    t=tx(r)
                    claim,arg=t.create("type"),t.create("type")
                    concludes,rests=t.create("predicate"),t.create("predicate")
                    active,rejected=t.create("term"),t.create("term")
                    c,p=t.create(type_id=claim),t.create(type_id=claim)
                    g,h=t.create(type_id=arg,standing=active),t.create(type_id=arg,standing=active)
                    wrong=t.create(type_id=claim)
                    t.relate(wrong,concludes,c); t.relate(wrong,rests,p)
                    q,b=define(t,claim,arg,concludes,rests,rejected,["c","g","p"])
                    _,pairs=define(t,claim,arg,concludes,rests,rejected,["c","p"])
                    b2=t.bind(q,{"claim":claim,"arg":arg,"c":concludes,"r":rests,"reject":rejected})
                    t.commit()
                    for binding in (b,b2,pairs):
                        self.assertEqual(self.compare(r,binding),[])
                    t=tx(r); t.relate(g,concludes,c); e=t.relate(g,rests,p); t.commit()
                    for binding in (b,b2,pairs):
                        self.assertEqual(len(self.compare(r,binding)),1)
                    t=tx(r); t.relate(h,concludes,c); t.relate(h,rests,p); dup=t.relate(g,rests,p); t.commit()
                    self.assertEqual(len(self.compare(r,b)),2)
                    pair_result=r.query_result(pairs)
                    t=tx(r); t.withdraw(e); t.commit()
                    self.assertEqual(len(self.compare(r,b)),2)
                    t=tx(r); t.revise(g,standing=rejected); t.commit()
                    self.assertEqual(len(self.compare(r,b)),1)
                    self.assertEqual(self.compare(r,b),self.compare(r,b2))
                    self.assertEqual(r.query_result(pairs),pair_result)
                    t=tx(r); t.revise(h,standing=rejected); t.commit()
                    self.assertEqual(self.compare(r,b),[])
                    self.assertEqual(self.compare(r,pairs),[])
                    t=tx(r); t.revise(g,standing=active)
                    # A validation failure must not publish a partial row.
                    t.view([Segment.query(b)])
                    with self.assertRaises(InvalidMutation):
                        t.commit()
                    self.assertEqual(self.compare(r,b),[])
                    t=tx(r); t.revise(g,standing=active); t.commit()
                    self.assertEqual(len(self.compare(r,b)),1)
                    t=tx(r); t.withdraw(rests); t.commit()
                    for binding in (b,b2,pairs):
                        with self.assertRaises(BlockedView):
                            r.query_result(binding)
                    t=tx(r); t.revise(rests,withdrawn=False); t.commit()
                    self.assertEqual(len(self.compare(r,b)),1)
                with RealizationRecord(path,storage=storage) as r:
                    self.assertEqual(len(self.compare(r,b)),1)
                    self.assertEqual(self.compare(r,b),self.compare(r,b2))

    def test_repeated_variable_and_definition_validation(self):
        with RealizationRecord() as r:
            t=tx(r)
            typ,pred=t.create("type"),t.create("predicate")
            a,b=t.create(type_id=typ),t.create(type_id=typ)
            t.relate(a,pred,b); t.relate(b,pred,b)
            q=t.define_relational_query(variables={"x":"t"},parameters={"t":"type","p":"predicate"},
                edges=[["x","p","x"]],filters=[],project=["x"])
            bound=t.bind(q,{"t":typ,"p":pred}); t.commit()
            self.assertEqual(self.compare(r,bound),[((b,1),)])
            t=tx(r)
            t.define_relational_query(variables={"x":"t","y":"t"},parameters={"t":"type"},
                edges=[],filters=[],project=["x"])
            with self.assertRaises(InvalidMutation):
                t.commit()

    def test_v5_copy_keeps_old_results(self):
        # Construct the exact prior manifest with the old operator version,
        # not an arbitrary custom evaluator accepted by migration.
        with tempfile.TemporaryDirectory() as tmp:
            src,dst=Path(tmp)/"old.db",Path(tmp)/"new.db"
            from unittest.mock import patch
            from luria_substrate import realization
            operators=tuple(replace(op,version="5") if op.name=="query_result" else op
                            for op in realization.OPERATORS)
            with patch.object(realization,"OPERATORS",operators):
                with RealizationRecord(src) as r:
                    t=tx(r); typ=t.create("type"); member=t.fragment("x",type_id=typ)
                    q=t.define_expression_query(version=5,kind="fragment",types=["t"],
                        parameters={"t":"type"},where=["all"])
                    b=t.bind(q,{"t":typ}); v=t.view([Segment.query(b)]); t.commit()
                    t=tx(r); cap=t.capture(v); t.commit()
                    old=r.query_result(b); frozen=r.capture_manifest(cap)
            with self.assertRaises(IncompatiblePlan):
                RealizationRecord(src)
            migrate(src,dst)
            with RealizationRecord(dst) as r:
                self.assertEqual(r.query_result(b),old)
                self.assertEqual(r.capture_manifest(cap),frozen)
                self.assertEqual(r.preview(v).text,"x")
