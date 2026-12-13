"""Independent finite absence oracle for the #128 bounded one-edge pilot."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from luria_substrate import RealizationRecord, InvalidMutation, BlockedView, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from luria_substrate.migration import migrate


def tx(r):
    return r.transaction(actor="test", reason="bounded absence fixture")


def oracle(r,b):
    binding=r.revision(b).data["realization"]
    spec=r.revision(binding["query"]).data["realization"]
    params=binding["params"]
    revisions={i:r.revision(i) for i,_ in r.facts("identity")}
    live={i:v for i,v in revisions.items() if not v.data["withdrawn"]}
    fields={f[1] for clause in spec["absent"] for f in clause["filters"] if f[0]=="eq"}
    if not ({params[n] for n,k in spec["parameters"].items() if k!="json"}|fields)<=live.keys():
        return None
    edges={tuple(v.data["relation"]) for v in live.values() if v.kind=="relation"}
    result=[]
    # This fixture uses one positive variable. Enumerate each possible
    # witness from raw revisions, not the evaluator's adjacency read set.
    for i,v in sorted(live.items()):
        if v.data["type_id"]!=params["reading"]:
            continue
        has=False
        for clause in spec["absent"]:
            for j,w in live.items():
                if w.data["type_id"]!=params[clause["type"]]:
                    continue
                edge=(i,params[clause["predicate"]],j) if clause["direction"]=="outgoing" else (j,params[clause["predicate"]],i)
                if edge not in edges:
                    continue
                d=w.data
                def accepts(f):
                    if f[0]=="eq":
                        return f[1] in d["properties"] and json.dumps(d["properties"][f[1]],sort_keys=True)==json.dumps(params[f[2]],sort_keys=True)
                    return (d["standing"]==params[f[1]])==(f[0]=="standing")
                if all(accepts(f) for f in clause["filters"]):
                    has=True
        if not has:
            result.append((i,v.number))
    return result


class RelationalAbsenceTests(unittest.TestCase):
    def test_negative_reads_and_witness_exchange(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                path=Path(tmp)/"record.db"
                def compare(r):
                    for b in (binding,other):
                        expected=oracle(r,b)
                        if expected is None:
                            with self.assertRaises(BlockedView): r.query_result(b)
                        else:
                            actual=[(row[0]["id"],row[0]["revision"]) for row in r.query_result(b)["rows"]]
                            self.assertEqual(actual,expected)
                    return oracle(r,binding)
                with RealizationRecord(path,storage=storage) as r:
                    t=tx(r)
                    reading,claim,question,wrong=(t.create("type") for _ in range(4))
                    grounds,bears=(t.create("predicate") for _ in range(2))
                    active,rejected=(t.create("term") for _ in range(2))
                    field=t.create("field")
                    a=t.create(type_id=reading)
                    x=t.create(type_id=claim,standing=active)
                    y=t.create(type_id=claim,standing=active)
                    z=t.create(type_id=question,properties={field:None})
                    bogus=t.create(type_id=wrong)
                    q=t.define_relational_query(variables={"r":"reading"},
                        parameters={"reading":"type","claim":"type","question":"type",
                            "grounds":"predicate","bears":"predicate","reject":"term","value":"json"},
                        edges=[],filters=[],project=["r"],absent=[
                            {"anchor":"r","predicate":"grounds","direction":"incoming",
                             "type":"claim","filters":[["not-standing","reject"]]},
                            {"anchor":"r","predicate":"bears","direction":"outgoing",
                             "type":"question","filters":[["eq",field,"value"]]}])
                    params=dict(reading=reading,claim=claim,question=question,grounds=grounds,
                                bears=bears,reject=rejected,value=None)
                    binding=t.bind(q,params); other=t.bind(q,params)
                    t.relate(bogus,grounds,a)
                    t.commit()
                    self.assertEqual(compare(r),[(a,1)])
                    t=tx(r); e=t.relate(x,grounds,a); t.commit()
                    self.assertEqual(compare(r),[])
                    t=tx(r); f=t.relate(y,grounds,a); t.withdraw(e); t.commit()
                    self.assertEqual(compare(r),[])  # equal result, new witness dependency
                    t=tx(r); t.revise(y,standing=rejected); t.commit()
                    self.assertEqual(compare(r),[(a,1)])
                    t=tx(r); t.relate(a,bears,z); t.commit()
                    self.assertEqual(compare(r),[])
                    t=tx(r); t.revise(z,properties={}); t.commit()
                    self.assertEqual(compare(r),[(a,1)]) # absent is not null
                    t=tx(r); t.revise(z,properties={field:False}); t.commit()
                    self.assertEqual(compare(r),[(a,1)])
                    t=tx(r); t.revise(z,properties={field:None})
                    def veto(candidate):
                        self.assertEqual(compare(candidate),[])
                        raise RuntimeError("veto")
                    h=r.head
                    with self.assertRaisesRegex(RuntimeError,"veto"): t.commit(validate=veto)
                    self.assertEqual(r.head,h); self.assertEqual(compare(r),[(a,1)])
                    t=tx(r); t.withdraw(grounds); t.commit()
                    self.assertIsNone(compare(r))
                    t=tx(r); t.restore(grounds); t.commit()
                    self.assertEqual(compare(r),[(a,1)])
                with RealizationRecord(path,storage=storage) as r:
                    self.assertEqual(compare(r),[(a,1)])
                    t=tx(r); t.revise(y,standing=active); t.commit()
                    self.assertEqual(compare(r),[])
                    t=tx(r); t.withdraw(y); t.commit()
                    self.assertEqual(compare(r),[(a,1)])
                    t=tx(r); t.restore(y); t.commit()
                    self.assertEqual(compare(r),[])

    def test_validation_and_v6_copy(self):
        from luria_substrate import realization
        with TemporaryDirectory() as tmp:
            src,dst=Path(tmp)/"old",Path(tmp)/"new"
            previous=tuple(replace(op,version="6") if op.name=="query_result" else op
                           for op in realization.OPERATORS)
            with patch.object(realization,"OPERATORS",previous),RealizationRecord(src) as r:
                t=tx(r); typ=t.create("type"); x=t.create(type_id=typ)
                q=t.define_relational_query(variables={"r":"t"},parameters={"t":"type"},
                    edges=[],filters=[],project=["r"])
                b=t.bind(q,{"t":typ}); t.commit(); old=r.query_result(b)
            with self.assertRaises(IncompatiblePlan): RealizationRecord(src)
            self.assertEqual(migrate(src,dst).source_plan,"realization-v6")
            with RealizationRecord(dst) as r:
                self.assertEqual(r.query_result(b),old)
                for clauses in ([], [{"anchor":"missing","type":"t","predicate":"p","direction":"incoming","filters":[]}],
                    [{"anchor":"r","type":"t","predicate":"p","direction":"both","filters":[]}]):
                    t=tx(r); p=t.create("predicate")
                    t.define_relational_query(variables={"r":"t"},parameters={"t":"type","p":"predicate"},
                        edges=[],filters=[],project=["r"],absent=clauses)
                    with self.assertRaises(InvalidMutation): t.commit()
