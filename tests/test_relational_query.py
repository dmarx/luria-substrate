"""Independent revision-scan oracle and discriminating #126 relational fixtures."""
from dataclasses import replace
from itertools import product
import json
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
        def matches(f):
            data = revisions[a[f[0]]].data
            if f[1] == "eq":
                return f[2] in data["properties"] and json.dumps(
                    data["properties"][f[2]], sort_keys=True) == json.dumps(params[f[3]], sort_keys=True)
            return (data["standing"] == params[f[2]]) == (f[1] == "standing")
        if not all(matches(f) for f in spec["filters"]):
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

    def test_pinned_nucleation_projection(self):
        # Narrow real-source mapping, not full native import. Expected tuples
        # are enumerated separately from fixture facts; 8 undercut tuples
        # also appear in the pinned generated outline (#125 / OBS-056).
        fixture = json.loads((Path(__file__).parent / "fixtures" /
                              "nucleation_relational_v1.json").read_text())
        with RealizationRecord() as r:
            t=tx(r)
            claim,arg=t.create("type"),t.create("type")
            concludes,rests,undercuts=(t.create("predicate") for _ in range(3))
            standings={s:t.create("term") for s in ("Active","Proposed","Rejected","Superseded")}
            ids={code:t.create(code=code,type_id=arg if code.startswith("ARG-") else claim,
                              standing=standings[d["status"]])
                 for code,d in fixture["documents"].items()}
            predicates={"concludes":concludes,"rests_on":rests,"undercuts":undercuts}
            for code,d in fixture["documents"].items():
                for field,pred in predicates.items():
                    for target in d.get(field,[]):
                        t.relate(ids[code],pred,ids[target])
            _, premise=define(t,claim,arg,concludes,rests,standings["Rejected"],["c","g","p"])
            def outline(with_undercut):
                variables={"c":"claim","g":"arg"}
                parameters={"claim":"type","arg":"type","concludes":"predicate"}
                values={"claim":claim,"arg":arg,"concludes":concludes}
                edges=[["g","concludes","c"]]
                project=["c","g"]
                if with_undercut:
                    variables["u"]="claim"; parameters["undercuts"]="predicate"
                    values["undercuts"]=undercuts
                    edges.append(["u","undercuts","g"]); project.append("u")
                q=t.define_relational_query(variables=variables,parameters=parameters,
                    edges=edges,filters=[],project=project)
                return t.bind(q,values)
            pairs=outline(False)
            triples=outline(True)
            t.commit()
            def check(binding, name):
                self.compare(r,binding)
                actual={tuple(r.get(v["id"]).data["code"] for v in row)
                        for row in r.query_result(binding)["rows"]}
                self.assertEqual(actual,{tuple(x) for x in fixture["expected"][name]})
            check(premise,"argued_from")
            check(pairs,"argued_for")
            check(triples,"argued_for_undercut")

    def test_property_filters_and_changed_query_interface(self):
        with RealizationRecord() as r:
            t=tx(r)
            typ,field=t.create("type"),t.create("field")
            a=t.create(type_id=typ,properties={field:False})
            b=t.create(type_id=typ,properties={field:0})
            c=t.create(type_id=typ,properties={field:None})
            d=t.create(type_id=typ)
            q=t.define_relational_query(variables={"x":"t"},parameters={"t":"type","value":"json"},
                edges=[],filters=[["x","eq",field,"value"]],project=["x"])
            binding=t.bind(q,{"t":typ,"value":False})
            null=t.bind(q,{"t":typ,"value":None})
            t.commit()
            self.assertEqual(self.compare(r,binding),[((a,1),)])
            self.assertEqual(self.compare(r,null),[((c,1),)])
            t=tx(r); t.revise(d,properties={field:None}); t.commit()
            self.assertEqual(len(self.compare(r,null)),2)
            t=tx(r); t.revise(a,properties={field:0}); t.commit()
            self.assertEqual(self.compare(r,binding),[])
            t=tx(r)
            t.revise_relational_query(q,variables={"x":"t"},parameters={"t":"type"},
                edges=[],filters=[],project=["x"])
            t.commit()
            for existing in (binding,null):
                with self.assertRaises(BlockedView):
                    r.query_result(existing)
            t=tx(r); t.revise_binding(binding,q,{"t":typ}); t.commit()
            self.assertEqual(len(self.compare(r,binding)),4)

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
