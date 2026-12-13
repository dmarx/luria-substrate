"""One-hop authored derivation with exact source and field revision provenance."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from project.derived_fields import Rule, derivation_plan, derived_value
from project.reachability_pilot import transaction, uid


class DerivedFieldTests(unittest.TestCase):
    def test_pinned_shapes_and_mutations(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"record.db",storage)

    def exercise(self,path,storage):
        lit,theory,note,tags,topic,published,paper,source,vocab=(uid(i) for i in range(1,10))
        rules=(Rule(theory,topic,tags,0),
               Rule(theory,published,published,follow=source,follow_index=0,target_type=lit),
               Rule(note,published,published,follow=paper,target_type=lit),
               Rule(note,topic,tags,0,follow=paper,target_type=lit),
               Rule(note,tags,tags,follow=paper,target_type=lit))
        def open_db():
            return RealizationRecord(path,storage=storage,**derivation_plan(rules))
        def check(r,subject,field,status,value=None,origin=None):
            result=derived_value(r,subject,field)
            self.assertEqual(result["status"],status,result)
            self.assertEqual(result["subject"]["revision"],r.revision(subject).number)
            if status=="derived":
                self.assertEqual(result["value"],value)
            else:
                self.assertNotIn("value",result)
            if origin is not None:
                self.assertEqual(result["source"]["id"],origin)
                self.assertEqual(result["source"]["revision"],r.revision(origin).number)
            for oid,pin in result["schema_pins"].items():
                self.assertEqual(pin["revision"],r.revision(oid).number)
            return result
        with open_db() as r:
            t=transaction(r,"five scoped pinned derivation shapes")
            for typ in (lit,theory,note):t.define_type(object_id=typ)
            a,b,c,outside=[t.create("term") for _ in range(4)]
            t.vocabulary([a,b,c],object_id=vocab)
            t.define_field("term",many=True,vocabulary=vocab,object_id=tags)
            t.define_field("term",vocabulary=vocab,object_id=topic)
            t.define_field("string",object_id=published)
            t.define_field("reference",object_id=paper)
            t.define_field("reference",many=True,object_id=source)
            # Shape of pinned THEORY-1005/NOTE-1174/LIT-1554.
            l=t.create(type_id=lit,properties={tags:[a,b,c],published:"2024-06-17"})
            second=t.create(type_id=lit,properties={tags:[b,a,b],published:"2023-03-01"})
            th=t.create(type_id=theory,properties={tags:[a],source:[l,second]})
            n=t.create(type_id=note,properties={paper:l,topic:c})
            t.commit()
            check(r,th,topic,"derived",a,th)
            check(r,th,published,"derived","2024-06-17",l)
            check(r,n,published,"derived","2024-06-17",l)
            check(r,n,tags,"derived",[a,b,c],l)
            result=check(r,n,topic,"derived",a,l)
            self.assertEqual(result["authored_output"],{"present":True,"value":c})
            self.assertEqual(r.revision(n).data["properties"][topic],c)
            t=transaction(r,"source edit changes effective values without subject revision")
            t.revise(l,properties={tags:[b,a,b],published:"2025-01-01"})
            commit=t.commit()
            self.assertEqual(r.revision(n).number,1)
            check(r,n,tags,"derived",[b,a,b],l)
            check(r,n,topic,"derived",b,l)
            check(r,n,published,"derived","2025-01-01",l)
            t=transaction(r,"reorder first reference")
            t.revise(th,properties={tags:[a],source:[second,l]});t.commit()
            check(r,th,published,"derived","2023-03-01",second)
            t=transaction(r,"ineligible first tag must not promote second")
            t.revise(l,properties={tags:[outside,a],published:"2025-01-01"});t.commit()
            check(r,n,topic,"inadmissible",origin=l)
            check(r,n,tags,"inadmissible",origin=l)
            t=transaction(r,"admit term by vocabulary definition")
            t.revise_definition(vocab,{"members":[a,b,c,outside]});t.commit()
            check(r,n,topic,"derived",outside,l)
            t=transaction(r,"empty source field")
            t.revise(l,properties={tags:[],published:"2025-01-01"});t.commit()
            check(r,n,topic,"missing",origin=l)
            check(r,n,tags,"derived",[],l)
            t=transaction(r,"unavailable reference")
            t.withdraw(l);t.commit()
            check(r,n,tags,"blocked")
            t=transaction(r,"restore reference");t.restore(l);t.commit()
            check(r,n,tags,"derived",[],l)
            t=transaction(r,"wrong reference type")
            t.revise(n,properties={paper:th});t.commit()
            check(r,n,tags,"inadmissible",origin=th)
            t=transaction(r,"reference to another NOTE is not recursive")
            t.revise(n,properties={paper:n});t.commit()
            check(r,n,tags,"inadmissible",origin=n)
            t=transaction(r,"restore reference");t.revise(n,properties={paper:l});t.commit()
            t=transaction(r,"withdraw field schema");t.withdraw(tags);t.commit()
            check(r,n,tags,"blocked");check(r,n,topic,"blocked")
            t=transaction(r,"restore field schema");t.restore(tags);t.commit()
            check(r,n,tags,"derived",[],l)
            t=transaction(r,"veto effective source update")
            t.revise(l,properties={tags:[c],published:"2025-01-01"})
            def veto(candidate):
                check(candidate,n,topic,"derived",c,l)
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):t.commit(validate=veto)
            check(r,n,topic,"missing",origin=l)
        with open_db() as r:
            check(r,n,tags,"derived",[],l)
            t=transaction(r,"missing source field");t.revise(l,properties={});t.commit()
            check(r,n,tags,"missing",origin=l)
            t=transaction(r,"unresolved identity");t.revise(n,properties={paper:uid(999)});t.commit()
            check(r,n,tags,"blocked")
        with self.assertRaises(IncompatiblePlan):
            RealizationRecord(path,storage=storage,**derivation_plan(rules[:1]))
