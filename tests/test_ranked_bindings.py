"""Exact Nucleation ranking policy as an explicit configuration, not a global rule."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, BlockedView, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from project.ranked_bindings import SortKey, Scope, ranking_plan, ranked_result
from project.nucleation_query_workloads import rank_backlog
from project.reachability_pilot import transaction, uid


class RankedBindingTests(unittest.TestCase):
    def test_order_and_top(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"rank.db",storage)

    def exercise(self,path,storage):
        lead,priority,urgency,delegation,open_term,closed,all_id,agent_id=(uid(i) for i in range(1,9))
        scopes=(Scope(all_id,"lead",lead,5),Scope(agent_id,"lead",lead,3))
        # The pinned Jinja "is number" includes bool. Make this an explicit
        # policy choice, not the native numeric domain's implicit coercion.
        keys=(SortKey(priority,"number-or-bool",50),
              SortKey(urgency,"enum",3,("high","medium","low")),
              SortKey("code","text",""))
        def open_db():
            return RealizationRecord(path,storage=storage,**ranking_plan(scopes,keys))
        def compare(r):
            docs={}
            identities={}
            for oid,_ in r.facts("identity"):
                v=r.revision(oid)
                if v.data["type_id"]!=lead or v.data["withdrawn"]:
                    continue
                props=v.data["properties"]
                code=v.data["code"]
                docs[code]={"status":"Open" if v.data["standing"]==open_term else "Closed",
                            **{name:props[field] for name,field in (("priority",priority),
                                ("urgency",urgency),("delegation",delegation)) if field in props}}
                identities[code]=oid
            for scope in scopes:
                expected=rank_backlog(docs,delegation="agent" if scope.binding==agent_id else None)
                for top in (False,True):
                    rows=expected[:scope.limit] if top else expected
                    result=ranked_result(r,scope,top=top)
                    self.assertEqual(result["total"],len(expected))
                    self.assertEqual([x["identity"]["id"] for x in result["rows"]],
                                     [identities[code] for _,_,code in rows])
                    self.assertEqual([x["keys"] for x in result["rows"]],
                                     [[p,u,c] for p,u,c in rows])
                    self.assertEqual([x["position"] for x in result["rows"]],list(range(len(rows))))
                    for row in result["rows"]:
                        self.assertEqual(row["identity"]["revision"],r.revision(row["identity"]["id"]).number)
        with open_db() as r:
            t=transaction(r,"native selection and explicit ordering policy")
            t.define_type(object_id=lead)
            for field in (priority,urgency,delegation):
                t.define_field("json",object_id=field)
            t.create("term",object_id=open_term);t.create("term",object_id=closed)
            # Equal priority/urgency, absent and invalid priority, explicit
            # null, zero, bool, and a closed lead with best key.
            cases=[(10,"high","agent"),(10,"high","agent"),(10,"low","agent"),
                   (None,"high","agent"),("bad","medium","agent"),
                   (0,"low","human"),(False,"high","agent"),(100,"unknown","agent"),
                   (1,"high","human"),(75,"low","agent")]
            ids=[]
            for i,(p,u,d) in enumerate(cases,1):
                ids.append(t.create(code=f"LEAD-{i:03}",type_id=lead,standing=open_term,
                                    properties={priority:p,urgency:u,delegation:d}))
            missing=t.create(code="LEAD-011",type_id=lead,standing=open_term,
                             properties={delegation:"agent"})
            t.create(code="LEAD-012",type_id=lead,standing=closed,
                     properties={priority:-1,delegation:"agent"})
            q=t.define_relational_query(version=7,variables={"lead":"t"},
                parameters={"t":"type","open":"term"},edges=[],
                filters=[["lead",["standing","open"]]],project=["lead"])
            aq=t.define_relational_query(version=7,variables={"lead":"t"},
                parameters={"t":"type","open":"term","agent":"json"},edges=[],
                filters=[["lead",["and",["standing","open"],["eq",delegation,"agent"]]]],
                project=["lead"])
            t.bind(q,{"t":lead,"open":open_term},object_id=all_id)
            t.bind(aq,{"t":lead,"open":open_term,"agent":"agent"},object_id=agent_id)
            t.commit();compare(r)
            before=ranked_result(r,scopes[1],top=True)
            t=transaction(r,"change low-ranked sort key without crossing top-k")
            t.revise(ids[7],properties={priority:90,urgency:"unknown",delegation:"agent"})
            commit=t.commit();compare(r)
            after=ranked_result(r,scopes[1],top=True)
            self.assertEqual(before["rows"],after["rows"])
            self.assertEqual(commit.operators["rk_top"].inserted,0)
            self.assertEqual(commit.operators["rk_top"].retracted,0)
            t=transaction(r,"cross rank boundary")
            t.revise(ids[7],properties={priority:-2,urgency:"high",delegation:"agent"})
            t.commit();compare(r)
            self.assertEqual(ranked_result(r,scopes[1],top=True)["rows"][0]["identity"]["id"],ids[7])
            t=transaction(r,"move lead out of agent scope")
            t.revise(ids[7],properties={priority:-2,urgency:"high",delegation:"human"})
            t.commit();compare(r)
            t=transaction(r,"veto rank change")
            t.revise(missing,properties={priority:-10,delegation:"agent"})
            def veto(candidate):
                compare(candidate)
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):t.commit(validate=veto)
            compare(r)
        with open_db() as r:
            compare(r)
            t=transaction(r,"withdraw sort field")
            t.withdraw(priority);t.commit()
            for scope in scopes:
                with self.assertRaises(BlockedView):ranked_result(r,scope)
            t=transaction(r,"restore sort field")
            t.restore(priority);t.commit();compare(r)
            t=transaction(r,"retire lead from selection")
            t.revise(ids[0],standing=closed);t.commit();compare(r)
            t=transaction(r,"restore selection")
            t.revise(ids[0],standing=open_term);t.commit();compare(r)
        with self.assertRaises(IncompatiblePlan):
            RealizationRecord(path,storage=storage,**ranking_plan(scopes[:1],keys))
