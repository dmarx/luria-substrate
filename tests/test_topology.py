import unittest
from luria_substrate import RealizationRecord
from luria_substrate.topology import topology

class TopologyTests(unittest.TestCase):
    def test_contracts_and_realized_are_distinct(self):
        with RealizationRecord() as r:
            t=r.transaction(actor="test",reason="independent topology fixture")
            a=t.define_type(code="A")
            b=t.define_type(code="B")
            p=t.define_predicate(code="p",source_types=[a],target_types=[b])
            q=t.define_predicate(code="q")
            x=t.create(code="X",type_id=a)
            y=t.create(code="Y",type_id=b)
            z=t.create(code="Z")
            one=t.relate(x,p,y)
            two=t.relate(x,p,y)
            three=t.relate(y,q,z)
            four=t.relate(a,q,b)
            t.commit()
            d=topology(r)
            self.assertEqual(d,topology(r))
            self.assertEqual(len(d["assertions"]),4)
            node=next(n for n in d["nodes"] if n["id"]==a)
            self.assertEqual(node["member_ids"],[x])
            self.assertEqual(node["connected_members"],1)
            self.assertEqual(len(d["type_assertions"]),1)
            e=next(e for e in d["edges"] if e["predicate"]==p)
            self.assertEqual((e["source"],e["target"],e["assertions"],e["distinct_pairs"]),(a,b,2,1))
            self.assertEqual(set(e["assertion_ids"]),{one,two})
            self.assertEqual(next(v for v in d["predicates"] if v["id"]==q)["contract"]["source_types"],None)
            self.assertTrue(any(n["id"]=="kind:entity" for n in d["nodes"]))
            t=r.transaction(actor="test",reason="withdraw only one duplicate")
            t.withdraw(one)
            t.commit()
            self.assertEqual(next(e for e in topology(r)["edges"] if e["predicate"]==p)["assertions"],1)
            self.assertEqual(len(topology(r)["assertions"]),3)
