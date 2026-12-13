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
    def field_inputs(node):
        if node[0] in ("eq", "present"):
            return {node[1]}
        if node[0] in ("and","or","not"):
            return set().union(*(field_inputs(child) for child in node[1:]))
        return set()
    predicates=[f[1] for f in spec["filters"]]+[f for clause in spec["absent"] for f in clause["filters"]]
    fields=set().union(*(field_inputs(f) for f in predicates))
    if not ({params[n] for n,k in spec["parameters"].items() if k!="json"}|fields)<=live.keys():
        return None
    edges={tuple(v.data["relation"]) for v in live.values() if v.kind=="relation"}
    def accepts(f,d):
        op=f[0]
        if op=="not":
            return not accepts(f[1],d)
        if op=="and":
            return all(accepts(x,d) for x in f[1:])
        if op=="or":
            return any(accepts(x,d) for x in f[1:])
        if op=="present":
            return f[1] in d["properties"]
        if op=="eq":
            return f[1] in d["properties"] and json.dumps(d["properties"][f[1]],sort_keys=True)==json.dumps(params[f[2]],sort_keys=True)
        if op=="standing":
            return d["standing"]==params[f[1]]
        raise AssertionError(op)
    result=[]
    # This fixture uses one positive variable. Enumerate each possible
    # witness from raw revisions, not the evaluator's adjacency read set.
    for i,v in sorted(live.items()):
        if v.data["type_id"]!=params["reading"]:
            continue
        if not all(accepts(f[1],v.data) for f in spec["filters"]):
            continue
        has=False
        for clause in spec["absent"]:
            for j,w in live.items():
                if w.data["type_id"]!=params[clause["type"]]:
                    continue
                edge=(i,params[clause["predicate"]],j) if clause["direction"]=="outgoing" else (j,params[clause["predicate"]],i)
                if edge not in edges:
                    continue
                if all(accepts(f,w.data) for f in clause["filters"]):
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
                             "type":"claim","filters":[["not",["standing","reject"]]]},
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

    def test_boolean_predicates_are_not_lifecycle_or_schema_negation(self):
        for storage in FORMATS:
            with self.subTest(storage=storage), RealizationRecord(storage=storage) as r:
                t=tx(r)
                reading=t.create("type")
                other=t.create("type")
                active,rejected=(t.create("term") for _ in range(2))
                field=t.create("field")
                missing=t.create(type_id=reading,standing=active)
                null=t.create(type_id=reading,standing=active,properties={field:None})
                false=t.create(type_id=reading,standing=active,properties={field:False})
                rejected_obj=t.create(type_id=reading,standing=rejected,properties={field:False})
                no_standing=t.create(type_id=reading)
                t.create(type_id=other)
                params=dict(reading=reading, reject=rejected, value=None)
                def define(expr, kinds, values):
                    q=t.define_relational_query(version=7,variables={"r":"reading"},
                        parameters=kinds,edges=[],filters=[["r",expr]],project=["r"])
                    return t.bind(q,values)
                # Ordinary complement is within the live typed domain.
                k={"reading":"type","reject":"term","value":"json"}
                conjunction=define(["and",["not",["standing","reject"]],["not",["eq",field,"value"]]],k,params)
                demorgan=define(["not",["or",["standing","reject"],["eq",field,"value"]]],k,params)
                present=define(["and",["present",field],["not",["eq",field,"value"]]],
                               {"reading":"type","value":"json"},{"reading":reading,"value":None})
                twice=define(["not",["not",["standing","reject"]]],
                             {"reading":"type","reject":"term"},{"reading":reading,"reject":rejected})
                # An unavailable input in a branch with a true sibling is
                # still a schema error, not a false Boolean predicate.
                blocked=define(["or",["not",["standing","reject"]],["present",field]],
                               {"reading":"type","reject":"term"},{"reading":reading,"reject":rejected})
                legacy=t.define_relational_query(variables={"r":"reading"},
                    parameters={"reading":"type","reject":"term"},edges=[],
                    filters=[["r","not-standing","reject"]],project=["r"])
                old=t.bind(legacy,{"reading":reading,"reject":rejected})
                new=define(["not",["standing","reject"]],{"reading":"type","reject":"term"},
                           {"reading":reading,"reject":rejected})
                t.commit()
                def ids(b):
                    return {row[0]["id"] for row in r.query_result(b)["rows"]}
                def compare(b):
                    expected=oracle(r,b)
                    if expected is None:
                        with self.assertRaises(BlockedView): r.query_result(b)
                    else:
                        self.assertEqual([(row[0]["id"],row[0]["revision"]) for row in r.query_result(b)["rows"]],expected)
                for b in (conjunction,demorgan,present,twice,blocked,new):
                    compare(b)
                self.assertEqual(ids(conjunction),{missing,false,no_standing})
                self.assertEqual(ids(demorgan),ids(conjunction))
                self.assertEqual(ids(present),{false,rejected_obj})
                self.assertEqual(ids(twice),{rejected_obj})
                self.assertEqual(ids(new),ids(old))
                t=tx(r); t.withdraw(missing); t.commit()
                self.assertNotIn(missing,ids(conjunction))
                self.assertEqual(ids(new),ids(old))
                t=tx(r); t.withdraw(field); t.commit()
                for b in (conjunction,demorgan,present,blocked):
                    compare(b)
                self.assertEqual(ids(twice),{rejected_obj})
                t=tx(r); t.restore(field); t.commit()
                compare(blocked)
                # Empty candidate universe must still block on schema.
                t=tx(r); t.withdraw(reading); t.commit()
                for b in (conjunction,demorgan,present,twice,blocked,new):
                    compare(b)

    def test_reject_prefix_and_malformed_boolean_nodes(self):
        with RealizationRecord() as r:
            t=tx(r); typ=t.create("type"); term=t.create("term"); t.commit()
            for expr in (["not-standing","s"],["not"],["not",["standing","s"],["standing","s"]],
                         ["or",["standing","s"]],["and",["standing","s"],["unknown"]],
                         ["not",["standing","unknown"]]):
                t=tx(r)
                q=t.define_relational_query(version=7,variables={"r":"t"},
                    parameters={"t":"type","s":"term"},edges=[],filters=[["r",expr]],project=["r"])
                t.bind(q,{"t":typ,"s":term})
                with self.assertRaises(InvalidMutation): t.commit()
            # An anti-join witness uses exactly the same predicate grammar.
            t=tx(r); pred=t.create("predicate")
            t.define_relational_query(variables={"r":"t"},parameters={"t":"type","p":"predicate","s":"term"},
                edges=[],filters=[],project=["r"],absent=[
                    {"anchor":"r","predicate":"p","direction":"incoming","type":"t",
                     "filters":[["not-standing","s"]]}])
            with self.assertRaises(InvalidMutation): t.commit()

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
