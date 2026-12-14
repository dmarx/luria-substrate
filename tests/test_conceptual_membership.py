"""Demonstrate the existing v5 language; no library extension."""
import unittest
from luria_substrate import RealizationRecord, Placement

class ConceptualMembershipTests(unittest.TestCase):
    def test_existing_query_language_expresses_closure(self):
        with RealizationRecord() as r:
            def tx(): return r.transaction(actor="fixture",reason="conceptual membership")
            t=tx()
            root,left,right,leaf,other=[t.define_type() for _ in range(5)]
            p=t.define_predicate()
            def material(typ):
                f=t.fragment("example")
                return t.composition([Placement.slice(f,0,7)],type_id=typ)
            direct,member,unrelated=map(material,(root,leaf,other))
            t.relate(left,p,root); t.relate(right,p,root)
            a=t.relate(leaf,p,left); b=t.relate(leaf,p,right)
            t.relate(unrelated,p,root)
            t.commit()
            t=tx()
            def query(types, parameters, params):
                q=t.define_expression_query(version=5,kind="composition",
                    types=types,parameters=parameters,where=["all"])
                return t.bind(q,params)
            direct_q=query(["root"],{"root":"type"},{"root":root})
            reachable=["reachable","root","p","incoming","transitive"]
            parameters={"root":"type","p":"predicate"}
            derived_q=query([reachable],parameters,{"root":root,"p":p})
            effective_q=query(["root",reachable],parameters,{"root":root,"p":p})
            lq=t.bind(rq:=t.define_expression_query(version=5,kind="composition",
                types=["root",reachable],parameters=parameters,where=["all"]),{"root":left,"p":p})
            rq2=t.bind(rq,{"root":right,"p":p})
            t.commit()
            def members(q): return set(r.query_result(q)["members"])
            self.assertEqual(members(direct_q),{direct})
            self.assertEqual(members(derived_q),{member})
            self.assertEqual(members(effective_q),{direct,member})
            self.assertEqual(set(r.query_result(effective_q)["candidate_types"]),{root,left,right,leaf})
            self.assertEqual(members(lq),{member})
            self.assertEqual(members(rq2),{member})
            t=tx();t.withdraw(a);t.commit()
            self.assertEqual(members(effective_q),{direct,member})
            t=tx();t.withdraw(b);t.commit()
            self.assertEqual(members(effective_q),{direct})
            t=tx();t.restore(a);t.relate(root,p,leaf);t.commit()
            self.assertEqual(members(effective_q),{direct,member})
            self.assertEqual(members(derived_q),{member})
            self.assertEqual(r.get(member).data["type_id"],leaf)
