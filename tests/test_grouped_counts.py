"""Independent raw source/revision checks for structured distinct group counts."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, BlockedView, IncompatiblePlan
from luria_substrate.kernel import FORMATS
from project.grouped_counts import Universe, Contributor, GroupCount, count_plan, grouped_result
from project.reachability_pilot import transaction, uid


class GroupedCountTests(unittest.TestCase):
    def test_pinned_fixture_and_mutations(self):
        for storage in FORMATS:
            with self.subTest(storage=storage), TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"record.db",storage)

    def exercise(self,path,storage):
        fixture=json.loads((Path(__file__).parent/"fixtures"/"nucleation_relational_v1.json").read_text())
        claim,arg,concludes,undercuts,universe,direct,via,undercutter=(uid(i) for i in range(1,9))
        spec=GroupCount(Universe(universe,"c",claim),(
            Contributor(direct,"c","g",arg),Contributor(via,"c","g",arg),
            Contributor(undercutter,"c","u",claim)))
        def open_db():
            return RealizationRecord(path,storage=storage,**count_plan(spec))
        def compare(r, blocked=False):
            if blocked:
                self.assertEqual(r.facts("gc_status"),{("blocked",)})
                self.assertFalse(r.facts("gc_count"))
                with self.assertRaises(BlockedView):
                    grouped_result(r,spec)
                return
            live={oid:v for oid,_ in r.facts("identity")
                  if not (v:=r.revision(oid)).data["withdrawn"]}
            claims={oid for oid,v in live.items() if v.data["type_id"]==claim}
            args={oid for oid,v in live.items() if v.data["type_id"]==arg}
            edges={tuple(v.data["relation"]) for v in live.values() if v.kind=="relation"}
            d={(c,g) for g,p,c in edges if p==concludes and g in args and c in claims}
            v={(c,g,u) for c,g in d for u,p,g2 in edges
               if p==undercuts and g2==g and u in claims}
            pairs=d|{(c,u) for c,_,u in v}
            expected={c:len({member for group,member in pairs if group==c})
                      for c in claims}
            self.assertEqual(r.facts("gc_count"),set(expected.items()))
            result=grouped_result(r,spec)
            self.assertEqual({group["id"]:n for group,n in result["rows"]},expected)
            self.assertEqual(result["rows"],sorted(result["rows"],key=lambda row:row[0]["id"]))
            self.assertEqual(result["columns"],[
                {"name":"group","kind":"identity","type":claim},{"name":"count","kind":"integer"}])
            self.assertEqual(set(result["inputs"]),{universe,direct,via,undercutter})
            # Verify exact original witness tuples against raw graph, including
            # multiple sources supporting one counted identity.
            actual={b:set() for b in (direct,via,undercutter)}
            for group in result["contributors"]:
                members=set()
                for w in group["witnesses"]:
                    members.add(w["member"])
                    columns=[c["name"] for c in result["inputs"][w["binding"]]["columns"]]
                    row=dict(zip(columns,w["row"]))
                    self.assertEqual(row["c"]["id"],group["group"])
                    actual[w["binding"]].add(tuple(row[n]["id"] for n in
                        (("c","g") if w["binding"]==direct else ("c","g","u"))))
                    for ref in row.values():
                        self.assertEqual(ref["revision"],live[ref["id"]].number)
                self.assertEqual(len(members),expected[group["group"]])
            self.assertEqual(actual,{direct:d,via:v,undercutter:v})
            for group,n in result["rows"]:
                self.assertEqual(group["revision"],live[group["id"]].number)
            return result
        with open_db() as r:
            t=transaction(r,"pinned source slice, explicit group universe")
            t.define_type(object_id=claim); t.define_type(object_id=arg)
            t.define_predicate(object_id=concludes); t.define_predicate(object_id=undercuts)
            statuses={s:t.create("term") for s in ("Active","Proposed","Rejected","Superseded")}
            ids={c:t.create(code=c,type_id=arg if c.startswith("ARG-") else claim,
                             standing=statuses[d["status"]]) for c,d in fixture["documents"].items()}
            for c,d in fixture["documents"].items():
                for field,p in (("concludes",concludes),("undercuts",undercuts)):
                    for target in d.get(field,[]):
                        t.relate(ids[c],p,ids[target])
            uq=t.define_relational_query(version=7,variables={"c":"claim"},
                parameters={"claim":"type"},edges=[],filters=[],project=["c"])
            t.bind(uq,{"claim":claim},object_id=universe)
            direct_def=dict(version=7,variables={"c":"claim","g":"arg"},
                parameters={"claim":"type","arg":"type","concludes":"predicate"},
                edges=[["g","concludes","c"]],filters=[],project=["c","g"])
            dp=dict(claim=claim,arg=arg,concludes=concludes)
            dq=t.define_relational_query(**direct_def)
            t.bind(dq,dp,object_id=direct)
            via_def=dict(version=7,variables={"c":"claim","g":"arg","u":"claim"},
                parameters={"claim":"type","arg":"type","concludes":"predicate","undercuts":"predicate"},
                edges=[["g","concludes","c"],["u","undercuts","g"]],filters=[],project=["c","g","u"])
            vp={**dp,"undercuts":undercuts}
            vq=t.define_relational_query(**via_def)
            t.bind(vq,vp,object_id=via); t.bind(vq,vp,object_id=undercutter)
            t.commit()
            initial=compare(r)
            # Exact counts independently enumerated from the pinned fixture's
            # published pairs and triples, including zero groups.
            expected={c:set() for c in ids if c.startswith("CLAIM-")}
            for c,g in fixture["expected"]["argued_for"]: expected[c].add(g)
            for c,g,u in fixture["expected"]["argued_for_undercut"]: expected[c].update((g,u))
            self.assertEqual({r.get(g["id"]).data["code"]:n for g,n in initial["rows"]},
                             {c:len(m) for c,m in expected.items()})
            self.assertIn((ids["CLAIM-115"],3),r.facts("gc_count"))
            self.assertIn((ids["CLAIM-373"],0),r.facts("gc_count"))
            t=transaction(r,"revision changes without changing counted identity")
            t.revise(ids["ARG-026"],standing=statuses["Proposed"])
            commit=t.commit(); updated=compare(r)
            self.assertEqual(commit.operators["gc_count"].evaluated,0)
            self.assertNotEqual(initial["contributors"],updated["contributors"])
            t=transaction(r,"duplicate assertion does not double-count")
            edge=t.relate(ids["ARG-026"],concludes,ids["CLAIM-115"])
            commit=t.commit(); compare(r)
            self.assertEqual(commit.operators["gc_count"].evaluated,0)
            t=transaction(r,"withdraw duplicate support")
            t.withdraw(edge); commit=t.commit(); compare(r)
            self.assertEqual(commit.operators["gc_count"].evaluated,0)
            t=transaction(r,"new member in a previously empty group")
            e=t.relate(ids["ARG-006"],concludes,ids["CLAIM-373"])
            t.commit(); compare(r)
            self.assertIn((ids["CLAIM-373"],1),r.facts("gc_count"))
            t=transaction(r,"withdraw the sole support")
            t.withdraw(e); t.commit(); compare(r)
            self.assertIn((ids["CLAIM-373"],0),r.facts("gc_count"))
            t=transaction(r,"incompatible input columns")
            t.revise_relational_query(dq,**{**direct_def,"project":["c"]})
            t.commit(); compare(r,blocked=True)
            t=transaction(r,"restore named interface in another order")
            t.revise_relational_query(dq,**{**direct_def,"project":["g","c"]})
            t.commit(); compare(r)
            t=transaction(r,"veto new contributor")
            t.relate(ids["ARG-006"],concludes,ids["CLAIM-373"])
            def veto(candidate):
                compare(candidate)
                self.assertIn((ids["CLAIM-373"],1),candidate.facts("gc_count"))
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"): t.commit(validate=veto)
            compare(r)
        with open_db() as r:
            compare(r)
            t=transaction(r,"withdraw group and restore")
            t.withdraw(ids["CLAIM-373"]); t.commit(); compare(r)
            self.assertNotIn((ids["CLAIM-373"],0),r.facts("gc_count"))
            t=transaction(r,"restore group")
            t.restore(ids["CLAIM-373"]); t.commit(); compare(r)
            t=transaction(r,"unavailable universe")
            t.withdraw(universe); t.commit(); compare(r,blocked=True)
            t=transaction(r,"restore universe")
            t.restore(universe); t.commit(); compare(r)
        with self.assertRaises(IncompatiblePlan):
            RealizationRecord(path,storage=storage,**count_plan(
                GroupCount(spec.universe,spec.sources[:1])))
