"""Independent revision-scan oracle for authored occurrences and group counts."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from project.ordered_membership import Membership, membership_plan
from project.reachability_pilot import transaction, uid


def oracle(r, spec):
    all_objects = {oid:r.revision(oid) for oid,_ in r.facts("identity")}
    live = {oid:o for oid,o in all_objects.items() if not o.data["withdrawn"]}
    valid = all(oid in live and live[oid].kind == kind for oid,kind in (
        (spec.member_type,"type"),(spec.field,"field"),(spec.vocabulary,"vocabulary")))
    fd = live[spec.field].data.get("ontology", {}) if spec.field in live else {}
    valid = valid and fd.get("many") is True and fd.get("value_type")=="term" and fd.get("vocabulary")==spec.vocabulary
    result = {"mv_status": {("ok" if valid else "blocked",)}, "mv_authored":set(),
              "mv_group":set(), "mv_eligible":set(), "mv_membership":set(), "mv_count":set()}
    if not valid:
        return result
    groups = {i for i in live[spec.vocabulary].data["ontology"]["members"]
              if i in live and live[i].kind=="term"}
    result["mv_group"] = {(i,) for i in groups}
    for oid,o in live.items():
        if o.data["type_id"] != spec.member_type:
            continue
        props = o.data["properties"]
        if spec.field not in props:
            result["mv_authored"].add((oid,"missing",-1,""))
            continue
        value=props[spec.field]
        encode=lambda x:json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(",",":"))
        if type(value) is not list:
            result["mv_authored"].add((oid,"invalid-shape",-1,encode(value)))
            continue
        if not value:
            result["mv_authored"].add((oid,"empty",-1,""))
        for i,v in enumerate(value):
            result["mv_authored"].add((oid,"occurrence",i,encode(v)))
            if isinstance(v,str) and v in groups:
                result["mv_eligible"].add((oid,i,v))
        for group in groups:
            if group in value:
                result["mv_membership"].add((group,oid,"any"))
            if value and value[0]==group:
                result["mv_membership"].add((group,oid,"first"))
    for group in groups:
        any_members={o for g,o,m in result["mv_membership"] if g==group and m=="any"}
        first_members={o for g,o,m in result["mv_membership"] if g==group and m=="first"}
        result["mv_count"].add((group,len(any_members),len(first_members)))
    return result


class OrderedMembershipTests(unittest.TestCase):
    def test_ordered_membership(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"record.db",storage)

    def exercise(self,path,storage):
        spec=Membership(uid(1),uid(2),uid(3))
        def open_db():
            return RealizationRecord(path,storage=storage,**membership_plan(spec))
        def compare(r):
            for name,expected in oracle(r,spec).items():
                self.assertEqual(r.facts(name),expected,name)
        def apply(t):
            commit=t.commit()
            compare(r)
            return commit.operators
        with open_db() as r:
            t=transaction(r,"ordered field, empty groups and malformed authored values")
            typ=t.define_type(object_id=spec.member_type)
            a,b,c=[t.create("term") for _ in range(3)]
            outside=t.create("term")
            unresolved=uid(99)
            vocab=t.vocabulary([a,b,c],object_id=spec.vocabulary)
            field=t.define_field("term",many=True,vocabulary=vocab,object_id=spec.field)
            x=t.create(type_id=typ,properties={field:[a,b,a]})
            y=t.create(type_id=typ,properties={field:[outside,b]})
            z=t.create(type_id=typ,properties={field:[unresolved,a]})
            empty=t.create(type_id=typ,properties={field:[]})
            missing=t.create(type_id=typ)
            malformed=t.create(type_id=typ,properties={field:None})
            other=t.create(properties={field:[c]})
            apply(t)
            self.assertIn((c,0,0),r.facts("mv_count"))
            self.assertIn((x,2,a),r.facts("mv_eligible"))
            self.assertNotIn((b,y,"first"),r.facts("mv_membership"))
            self.assertNotIn((a,z,"first"),r.facts("mv_membership"))
            before=r.facts("mv_count")
            t=transaction(r,"remove duplicate without changing semantic membership")
            t.revise(x,properties={field:[a,b]}); stats=apply(t)
            self.assertEqual(r.facts("mv_count"),before)
            self.assertEqual(stats["mv_count"].evaluated,0)
            t=transaction(r,"reorder primary membership without changing any membership")
            t.revise(x,properties={field:[b,a]}); apply(t)
            self.assertIn((b,x,"first"),r.facts("mv_membership"))
            self.assertNotIn((a,x,"first"),r.facts("mv_membership"))
            t=transaction(r,"admit a previously outside term without editing documents")
            t.revise_definition(vocab,{"members":[a,b,c,outside]}); apply(t)
            self.assertIn((outside,y,"first"),r.facts("mv_membership"))
            t=transaction(r,"veto an occurrence and vocabulary edit")
            t.revise(y,properties={field:[c]})
            t.revise_definition(vocab,{"members":[a,b,c]})
            def veto(candidate):
                compare(candidate)
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):
                t.commit(validate=veto)
            compare(r)
        with open_db() as r:
            compare(r)
            t=transaction(r,"first member in a declared empty group")
            t.revise(empty,properties={field:[c]}); apply(t)
            self.assertIn((c,1,1),r.facts("mv_count"))
            t=transaction(r,"resolve formerly unknown value and admit it")
            t.create("term",object_id=unresolved)
            t.revise_definition(vocab,{"members":[a,b,c,outside,unresolved]}); apply(t)
            self.assertIn((unresolved,z,"first"),r.facts("mv_membership"))
            for oid in (b,field,vocab,typ,x):
                for action in ("withdraw","restore"):
                    t=transaction(r,action); getattr(t,action)(oid); apply(t)
            t=transaction(r,"incompatible field definition blocks instead of widening")
            t.revise_definition(field,{"value_type":"term","many":False,
                                        "vocabulary":vocab,"target_kind":None}); apply(t)
            self.assertEqual(r.facts("mv_status"),{("blocked",)})
            t=transaction(r,"restore compatible schema")
            t.revise_definition(field,{"value_type":"term","many":True,
                                        "vocabulary":vocab,"target_kind":None}); apply(t)
            self.assertEqual(r.facts("mv_status"),{("ok",)})
        with self.assertRaises(IncompatiblePlan):
            RealizationRecord(path,storage=storage,**membership_plan(Membership(typ,field,a)))
