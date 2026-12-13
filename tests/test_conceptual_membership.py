import unittest
from luria_substrate import RealizationRecord
from luria_substrate.native import InvalidMutation

class ConceptualMembershipTests(unittest.TestCase):
    def test_closure_and_correction(self):
        with RealizationRecord() as r:
            def tx(): return r.transaction(actor="fixture",reason="conceptual membership")
            t=tx()
            root,left,right,leaf,other=[t.define_type() for _ in range(5)]
            p=t.define_predicate()
            direct=t.create(type_id=root)
            member=t.create(type_id=leaf)
            unrelated=t.create(type_id=other)
            t.relate(left,p,root)
            t.relate(right,p,root)
            a=t.relate(leaf,p,left)
            b=t.relate(leaf,p,right)
            t.relate(unrelated,p,root) # non-type endpoints cannot widen the domain
            t.commit()
            def result(): return r.conceptual_membership(root,p)
            q=result()
            self.assertEqual(set(q["subsumed_types"]),{left,right,leaf})
            self.assertEqual(q["direct_members"],[direct])
            self.assertEqual(q["derived_members"],[member])
            self.assertEqual(set(q["effective_members"]),{direct,member})
            self.assertEqual(r.get(member).data["type_id"],leaf)
            self.assertEqual(r.conceptual_membership(left,p)["effective_members"],[member])
            self.assertEqual(r.conceptual_membership(right,p)["effective_members"],[member])
            t=tx(); t.withdraw(a); t.commit()
            self.assertEqual(result()["effective_members"],q["effective_members"])
            t=tx(); t.withdraw(b); t.commit()
            self.assertEqual(result()["effective_members"],[direct])
            t=tx(); t.restore(a); t.relate(root,p,leaf); t.commit()
            self.assertEqual(result()["effective_members"],q["effective_members"])
            self.assertNotIn(root,result()["subsumed_types"])
            t=tx(); t.withdraw(member); t.commit()
            self.assertEqual(result()["effective_members"],[direct])
            t=tx(); t.withdraw(p); t.commit()
            with self.assertRaises(InvalidMutation): result()
