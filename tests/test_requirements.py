import unittest

from luria_substrate import Placement
from luria_substrate.realization import RealizationRecord
from luria_substrate.journal import JournalError
from luria_substrate.requirements import install, inspect, validate_requirements


class RequirementTests(unittest.TestCase):
    def test_commitment_and_satisfaction(self):
        with RealizationRecord() as r:
            def tx():
                return r.transaction(actor="test", reason="requirement fixture")
            def entry(t, code, typ, **kw):
                f = t.fragment(code)
                return t.composition([Placement.slice(f,0,len(code))],code=code,type_id=typ,**kw)
            t=tx()
            active=t.create("term",code="Active")
            proposed=t.create("term",code="Proposed")
            t.vocabulary([active,proposed],code="record-standing")
            obs=t.define_type(code="OBSERVATION")
            t.commit()
            t=tx()
            s=install(t,r)
            t.commit()
            t=tx()
            g=entry(t,"GOAL-A",s["goal"],standing=active)
            a=entry(t,"REQ-A",s["req"],standing=active,properties={s["criteria"]:["Test A"]})
            b=entry(t,"REQ-B",s["req"],standing=proposed,properties={s["criteria"]:["Test B"]})
            o=entry(t,"OBS-A",obs)
            for x in (a,b):
                t.relate(x,s["motivates"],g)
            t.commit()
            validate_requirements(r)
            self.assertEqual(inspect(r,a)["commitment"],"Active")
            self.assertEqual(inspect(r,a)["satisfaction"],"not-assessed")
            def assessment(t,code,req,outcome,evidence):
                aid=entry(t,code,s["assess"],properties={s["payload"]:{
                    "requirement":[req,1],"evidence":evidence,"outcome":outcome,"rationale":"fixture rationale"}})
                t.relate(aid,s["assesses"],req)
                for oid,_ in evidence:
                    t.relate(aid,s["evidence"],oid)
                return aid
            t=tx()
            assessment(t,"ASSESS-A",a,"unsatisfied",[])
            assessment(t,"ASSESS-B",b,"demonstrated-satisfied",[[o,1]])
            t.commit(validate=validate_requirements)
            self.assertEqual(inspect(r,a)["latest"][0]["outcome"],"unsatisfied")
            self.assertEqual(inspect(r,b)["commitment"],"Proposed")
            self.assertEqual(inspect(r,b)["latest"][0]["freshness"],"current")
            t=tx()
            t.fragment("unrelated")
            t.commit(validate=validate_requirements)
            self.assertEqual(inspect(r,b)["latest"][0]["freshness"],"current")
            t=tx()
            t.revise(o,code="OBS-A-REVISED")
            t.commit(validate=validate_requirements)
            self.assertEqual(inspect(r,b)["latest"][0]["freshness"],"stale")
            t=tx()
            t.revise(a,properties={s["criteria"]:["Changed criterion"]})
            t.commit(validate=validate_requirements)
            self.assertEqual(inspect(r,a)["latest"][0]["freshness"],"stale")
            t=tx()
            assessment(t,"COUNTERFEIT",b,"demonstrated-satisfied",[])
            head=r.head
            with self.assertRaisesRegex(JournalError,"requires evidence"):
                t.commit(validate=validate_requirements)
            self.assertEqual(r.head,head)
            t=tx()
            assessment(t,"BAD-PIN",b,"partially-satisfied",[[o,99]])
            with self.assertRaises(JournalError):
                t.commit(validate=validate_requirements)
            self.assertEqual(r.head,head)


    def test_assessment_order_and_withdrawal_do_not_resurrect_old_verdict(self):
        """Assessment publication order is not a cosmetic revision order.

        Withdrawing the newest assessment does not silently make an older
        positive assessment the current verdict. Keep both histories visible.
        """
        with RealizationRecord() as r:
            def tx():
                return r.transaction(actor="test", reason="assessment lifecycle")
            def entry(t, code, typ, **kw):
                f = t.fragment(code)
                return t.composition([Placement.slice(f, 0, len(code))],
                                     code=code, type_id=typ, **kw)
            t = tx()
            active = t.create("term", code="Active")
            t.vocabulary([active], code="record-standing")
            obs = t.define_type(code="OBSERVATION")
            t.commit()
            t = tx()
            s = install(t, r)
            t.commit()
            t = tx()
            g = entry(t, "GOAL-A", s["goal"], standing=active)
            req = entry(t, "REQ-A", s["req"], standing=active,
                        properties={s["criteria"]: ["Demonstrate A"]})
            o = entry(t, "OBS-A", obs)
            t.relate(req, s["motivates"], g)
            t.commit(validate=validate_requirements)
            def assess(code, outcome, evidence):
                t = tx()
                aid = entry(t, code, s["assess"], properties={s["payload"]: {
                    "requirement": [req, 1], "evidence": evidence,
                    "outcome": outcome, "rationale": "fixture rationale"}})
                t.relate(aid, s["assesses"], req)
                for oid, _ in evidence:
                    t.relate(aid, s["evidence"], oid)
                t.commit(validate=validate_requirements)
                return aid
            first = assess("ASSESS-OLD", "demonstrated-satisfied", [[o, 1]])
            later = assess("ASSESS-NEW", "unsatisfied", [])
            t = tx()
            t.revise(first, code="ASSESS-OLD-RENAMED")
            t.commit(validate=validate_requirements)
            with self.subTest("cosmetic edit"):
                self.assertEqual([x["id"] for x in inspect(r, req)["latest"]], [later])
            t = tx()
            t.withdraw(later)
            t.commit(validate=validate_requirements)
            with self.subTest("withdrawal"):
                report = inspect(r, req)
                self.assertEqual([x["id"] for x in report["latest"]], [later])
                self.assertEqual(report["satisfaction"], "questionable")
                self.assertEqual({x["id"] for x in report["assessments"]}, {first, later})


if __name__=="__main__":
    unittest.main()
