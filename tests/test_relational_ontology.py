"""Independent expected results and cross-engine ontology comparison."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from luria_substrate import ContractViolation
from luria_substrate.journal import Journal, entries, stage_entry

HAS_FANCYDOC=importlib.util.find_spec("fancydoc") is not None
if HAS_FANCYDOC:
    from project.relational_record import RelationalRecord
    from project.relational_ontology import evaluate, candidate_policy, OntologyVeto, PROJECTIONS


@unittest.skipUnless(HAS_FANCYDOC,"optional pinned FancyDoc experiment")
class RelationalOntologyTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.j=Journal(self.root)
        self.addCleanup(self.j.close)
        self.r=self.j.record
        self.sql=RelationalRecord()
        self.addCleanup(self.sql.close)

    def tx(self):
        return self.r.transaction(actor="test",reason="ontology fixture")

    def compare(self):
        actual=evaluate(self.sql)
        for name in PROJECTIONS:
            self.assertEqual(actual[name],self.r.facts(name),name)
        return actual

    def apply(self,t):
        self.j.append(t)
        self.sql.apply_entry(entries(self.root)[-1].data,validate=candidate_policy)
        return self.compare()

    def test_findings_liveness_and_empty_dependencies(self):
        t=self.tx()
        a,b=[t.create("term") for _ in range(2)]
        v=t.vocabulary([a])
        title=t.define_field("string")
        count=t.define_field("integer")
        tags=t.define_field("term",many=True,vocabulary=v)
        ref=t.define_field("reference",target_kind="entity")
        extra=t.define_field()
        typ=t.define_type(fields=[title,count,tags,ref],required=[title],closed=True,
                          standing_vocabulary=v,require_standing=True)
        other=t.define_type()
        pred=t.define_predicate(source_types=[typ],target_types=[typ])
        missing=str(uuid4())
        obj=t.create(type_id=typ,properties={count:True,tags:[b,other],ref:missing,extra:None})
        obj2=t.create(type_id=typ,standing=b,properties={title:"ok",tags:b,ref:a})
        target=t.create(type_id=other)
        relation=t.relate(obj,pred,target)
        actual=self.apply(t)
        expected={
            ("required-field",obj,typ,title),("undeclared-field",obj,typ,extra),
            ("required-standing",obj,typ,""),("invalid-value-type",obj,count,"0"),
            ("outside-vocabulary",obj,tags,b),("outside-vocabulary",obj,tags,other),
            ("wrong-value-kind",obj,tags,other),("unresolved-value",obj,ref,missing),
            ("outside-vocabulary",obj2,"standing",b),("expected-list",obj2,tags,""),
            ("wrong-value-kind",obj2,ref,a),("inadmissible-target",relation,pred,target),
        }
        self.assertEqual(actual["contract_finding"],expected)
        self.assertIn((obj2,"term",tags,b),actual["ontology_assignment"])
        t=self.tx()
        t.create(object_id=missing)
        t.revise_definition(v,{"members":[a,b]})
        t.revise(target,type_id=typ,standing=a,properties={title:"target"})
        t.revise(obj,standing=a,properties={title:"ok",count:1,tags:[a,b],ref:missing})
        t.revise(obj2,standing=b,properties={title:"ok",tags:[b],ref:missing})
        self.assertFalse(self.apply(t)["contract_finding"])
        t=self.tx()
        for oid in (a,v,title,typ,pred,target):
            t.withdraw(oid)
        actual=self.apply(t)
        for expected in (
            ("retired-type",obj,typ,typ),("retired-standing",obj,a,a),
            ("retired-vocabulary",obj,"standing",v),("retired-field",obj,title,title),
            ("retired-value",obj,tags,a),("retired-predicate",relation,pred,pred),
            ("retired-target",relation,pred,target),("inadmissible-target",relation,pred,target),
        ):
            self.assertIn(expected,actual["contract_finding"])
        self.assertFalse(any(row[1]==target for row in actual["contract_finding"]))

    def test_migration_review_is_revision_pinned_not_admissibility(self):
        t=self.tx()
        typ=t.define_type()
        a=t.create(type_id=typ)
        x,y=[t.create("term") for _ in range(2)]
        tags=t.define_field("term",many=True)
        b=t.create(properties={tags:[x,y]})
        self.apply(t)
        t=self.tx()
        left,right=[t.define_type() for _ in range(2)]
        merged=t.create("term")
        partition=t.transform("partition",[(typ,1)],[(left,1),(right,1)])
        fusion=t.transform("fusion",[(x,1),(y,1)],[(merged,1)])
        t.supersede(typ,[left,right])
        actual=self.apply(t)
        self.assertEqual({row[:5] for row in actual["migration_obligation"]},
                         {(a,partition,"type","",typ),(b,fusion,"term",tags,x),
                          (b,fusion,"term",tags,y)})
        t=self.tx()
        obligation,=self.r.obligations(subject=a)
        decision=t.review_migration(obligation,disposition="retain",rationale="historical use")
        actual=self.apply(t)
        self.assertFalse(any(row[0]==a for row in actual["migration_obligation"]))
        self.assertIn(("retired-type",a,typ,typ),actual["contract_finding"])
        t=self.tx()
        t.withdraw(decision)
        self.assertTrue(any(row[0]==a for row in self.apply(t)["migration_obligation"]))
        t=self.tx()
        t.restore(decision)
        self.assertFalse(any(row[0]==a for row in self.apply(t)["migration_obligation"]))
        t=self.tx()
        t.revise(a,code="A")
        self.assertTrue(any(row[0]==a for row in self.apply(t)["migration_obligation"]))
        t=self.tx()
        t.revise(b,properties={tags:[merged]})
        self.assertFalse(any(row[0]==b for row in self.apply(t)["migration_obligation"]))

    def test_strict_candidate_veto_after_material_writes(self):
        t=self.tx()
        title=t.define_field("string")
        typ=t.define_type(fields=[title],required=[title])
        self.apply(t)
        t=self.tx()
        fragment=t.fragment("candidate",type_id=typ)
        # The native permissive journal accepts a finding. The relational
        # strict policy must veto the same candidate without leaking writes.
        self.j.append(t)
        entry=entries(self.root)[-1].data
        with self.assertRaisesRegex(OntologyVeto,"contract findings"):
            self.sql.apply_entry(entry,validate=lambda s:candidate_policy(s,strict=True))
        self.assertEqual(self.sql.head,1)
        self.assertIsNone(self.sql.get(fragment))
        self.assertEqual(self.sql.db.execute("SELECT count(*) FROM fragment").fetchone()[0],0)
        self.assertFalse(evaluate(self.sql)["contract_finding"])
        self.sql.apply_entry(entry,validate=candidate_policy)
        self.assertEqual(self.compare()["contract_finding"],{("required-field",fragment,typ,title)})

    def test_event_transition_separate_from_findings(self):
        t=self.tx()
        a,b,c=[t.create("term") for _ in range(3)]
        v=t.vocabulary([a,b,c])
        typ=t.define_type(standing_vocabulary=v,transitions=[(a,b),(b,c)])
        obj=t.create(type_id=typ,standing=a)
        self.apply(t)
        # A synthetic rejected envelope is a test input, not a journal edit.
        invalid={"actor":"test","reason":"invalid transition","expected_head":1,
                 "commands":[{"id":obj,"operation":"revise","kind":None,"data":{"standing":c}}]}
        with self.assertRaises(ContractViolation):
            stage_entry(self.r,invalid).commit()
        with self.assertRaisesRegex(OntologyVeto,"transition"):
            self.sql.apply_entry(invalid,validate=candidate_policy)
        self.assertEqual(self.sql.head,1)
        self.assertEqual(self.sql.get(obj).data["standing"],a)
        t=self.tx()
        t.revise(obj,standing=b)
        self.apply(t)
        t=self.tx()
        spec=self.r.get(typ).data["ontology"]
        spec["transitions"]=[]
        t.revise_definition(typ,spec)
        self.assertFalse(self.apply(t)["contract_finding"])
        invalid["expected_head"]=3
        with self.assertRaises(ContractViolation):
            stage_entry(self.r,invalid).commit()
        with self.assertRaises(OntologyVeto):
            self.sql.apply_entry(invalid,validate=candidate_policy)
        self.assertEqual(self.sql.head,3)


if __name__=="__main__":
    unittest.main()
