"""Version 8 authored-value semantics; independent current-revision oracle."""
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
    return r.transaction(actor="test",reason="ordered value predicate fixture")


def selected(r,b):
    return {row[0]["id"] for row in r.query_result(b)["rows"]}


def oracle(r,typ,field,vocab,term,mode):
    live={oid:v for oid,_ in r.facts("identity")
          if not (v:=r.revision(oid)).data["withdrawn"]}
    if not {typ,field,vocab,term}<=live.keys():
        return None
    if term not in live[vocab].data["ontology"]["members"]:
        return set()
    result=set()
    for oid,v in live.items():
        if v.data["type_id"]!=typ:
            continue
        raw=v.data["properties"].get(field)
        if isinstance(raw,list) and (term in raw if mode=="any" else bool(raw) and raw[0]==term):
            result.add(oid)
    return result


class OrderedValueTests(unittest.TestCase):
    def test_vocabulary_and_authored_positions(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                path=Path(tmp)/"record.db"
                def compare(r):
                    for b,term,mode in bindings:
                        expected=oracle(r,typ,field,vocab,term,mode)
                        if expected is None:
                            with self.assertRaises(BlockedView): r.query_result(b)
                        else:
                            self.assertEqual(selected(r,b),expected)
                with RealizationRecord(path,storage=storage) as r:
                    t=tx(r)
                    typ=t.define_type()
                    a,b,c,outside=(t.create("term") for _ in range(4))
                    vocab=t.vocabulary([a,b,c])
                    field=t.define_field("term",many=True,vocabulary=vocab)
                    x=t.create(type_id=typ,properties={field:[a,b,a]})
                    y=t.create(type_id=typ,properties={field:[outside,b]})
                    z=t.create(type_id=typ,properties={field:[]})
                    missing=t.create(type_id=typ)
                    invalid=t.create(type_id=typ,properties={field:a})
                    t.create(properties={field:[c]})
                    bindings=[]
                    for mode in ("any","first"):
                        predicate=(["in",["param","line"],["field",field]] if mode=="any" else
                                   ["eq",["at",["field",field],0],["param","line"]])
                        q=t.define_relational_query(version=8,variables={"c":"type"},
                            parameters={"type":"type","line":"term","lines":"vocabulary"},
                            edges=[],filters=[["c",["and",["in",["param","line"],["vocabulary","lines"]],predicate]]],project=["c"])
                        for term in (a,b,c,outside):
                            bound=t.bind(q,{"type":typ,"line":term,"lines":vocab})
                            bindings.append((bound,term,mode))
                    t.commit(); compare(r)
                    def get(term,mode):
                        return next(i for i,v,m in bindings if v==term and m==mode)
                    self.assertEqual(selected(r,get(b,"first")),set())
                    self.assertEqual(selected(r,get(b,"any")),{x,y})
                    t=tx(r); t.revise(x,properties={field:[b,a]}); t.commit(); compare(r)
                    self.assertEqual(selected(r,get(b,"first")),{x})
                    t=tx(r); t.revise_definition(vocab,{"members":[a,b,c,outside]}); t.commit(); compare(r)
                    self.assertEqual(selected(r,get(outside,"first")),{y})
                    t=tx(r); t.revise(z,properties={field:[c]})
                    def veto(candidate):
                        compare(candidate)
                        self.assertEqual(selected(candidate,get(c,"any")),{z})
                        raise RuntimeError("veto")
                    with self.assertRaisesRegex(RuntimeError,"veto"): t.commit(validate=veto)
                    compare(r); self.assertEqual(selected(r,get(c,"any")),set())
                with RealizationRecord(path,storage=storage) as r:
                    compare(r)
                    t=tx(r); t.revise(z,properties={field:[c]}); t.commit(); compare(r)
                    for oid in (b,vocab,field,typ):
                        t=tx(r); t.withdraw(oid); t.commit(); compare(r)
                        t=tx(r); t.restore(oid); t.commit(); compare(r)
                    t=tx(r); t.revise_definition(vocab,{"members":[a,c,outside]}); t.commit(); compare(r)
                    self.assertEqual(selected(r,get(b,"any")),set())

    def test_value_algebra_missing_and_canonical_equality(self):
        with RealizationRecord() as r:
            t=tx(r)
            typ=t.define_type(); field=t.define_field("json")
            missing=t.create(type_id=typ)
            null=t.create(type_id=typ,properties={field:None})
            empty=t.create(type_id=typ,properties={field:[]})
            false=t.create(type_id=typ,properties={field:[False]})
            zero=t.create(type_id=typ,properties={field:[0]})
            nested=t.create(type_id=typ,properties={field:[[None]]})
            def bind(expr, value=None, param=False):
                params={"t":"type",**({"v":"json"} if param else {})}
                q=t.define_relational_query(version=8,variables={"x":"t"},parameters=params,
                    edges=[],filters=[["x",expr]],project=["x"])
                return t.bind(q,{"t":typ,**({"v":value} if param else {})})
            first=["at",["field",field],0]
            has=bind(["present",["field",field]])
            first_has=bind(["present",first])
            no_first=bind(["not",["present",first]])
            is_null=bind(["eq",["field",field],["param","v"]],None,True)
            first_false=bind(["eq",first,["param","v"]],False,True)
            in_zero=bind(["in",["param","v"],["field",field]],0,True)
            nested_null=bind(["eq",["at",first,0],["param","v"]],None,True)
            t.commit()
            for b,expected in ((has,{null,empty,false,zero,nested}),
                               (first_has,{false,zero,nested}),
                               (no_first,{missing,null,empty}),
                               (is_null,{null}),(first_false,{false}),
                               (in_zero,{zero}),(nested_null,{nested})):
                self.assertEqual(selected(r,b),expected)
            for expr in (["present",["at",["field",field],-1]],
                         ["present",["at",["field",field],True]],
                         ["present",field],["eq",field,"v"],
                         ["present",["vocabulary","v"]],
                         ["present",["param","unknown"]]):
                t=tx(r)
                t.define_relational_query(version=8,variables={"x":"t"},
                    parameters={"t":"type"},edges=[],filters=[["x",expr]],project=["x"])
                with self.assertRaises(InvalidMutation): t.commit()

    def test_legacy_v7_and_verified_copy(self):
        from luria_substrate import realization
        with TemporaryDirectory() as tmp:
            src,dst=Path(tmp)/"old.db",Path(tmp)/"new.db"
            old_ops=tuple(replace(op,version="7") if op.name=="query_result" else op
                          for op in realization.OPERATORS)
            with patch.object(realization,"OPERATORS",old_ops), RealizationRecord(src) as r:
                t=tx(r); typ=t.define_type(); field=t.define_field("json")
                x=t.create(type_id=typ,properties={field:None})
                q=t.define_relational_query(version=7,variables={"x":"t"},
                    parameters={"t":"type","v":"json"},edges=[],
                    filters=[["x",["eq",field,"v"]]],project=["x"])
                b=t.bind(q,{"t":typ,"v":None}); t.commit()
                old=r.query_result(b)
            with self.assertRaises(IncompatiblePlan): RealizationRecord(src)
            self.assertEqual(migrate(src,dst).source_plan,"realization-v7")
            with RealizationRecord(dst) as r:
                self.assertEqual(r.query_result(b),old)
                self.assertEqual(selected(r,b),{x})
