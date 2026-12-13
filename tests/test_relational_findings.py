"""All nine report patterns, independent raw row expectations and veto semantics."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import RealizationRecord, InvalidMutation
from luria_substrate.kernel import FORMATS
from project.nucleation_report_patterns import PATTERNS, raw_matches
from project.relational_findings import Rule, finding_plan, findings, dispositions, veto
from project.reachability_pilot import transaction, uid


class RelationalFindingTests(unittest.TestCase):
    def test_all_patterns(self):
        for storage in FORMATS:
            with self.subTest(storage=storage), TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"findings.db",storage)

    def exercise(self,path,storage):
        schemes=sorted({s for p in PATTERNS.values() for s in (p[0],p[2])})
        types={s:uid(i) for i,s in enumerate(schemes,1)}
        bindings={name:uid(i) for i,name in enumerate(PATTERNS,100)}
        rules=tuple(Rule(bindings[name],(("first",types[p[0]]),("last",types[p[2]])))
                    for name,p in PATTERNS.items())
        def open_db():
            return RealizationRecord(path,storage=storage,**finding_plan(rules))
        def compare(r):
            docs={}; codes={}
            for oid,_ in r.facts("identity"):
                v=r.revision(oid)
                if v.data["withdrawn"] or v.data["type_id"] not in types.values():
                    continue
                code=v.data["code"]
                docs[code]={"status":standing_name.get(v.data["standing"])}
                codes[oid]=code
            for oid,_ in r.facts("identity"):
                v=r.revision(oid)
                if v.kind=="relation" and not v.data["withdrawn"]:
                    s,p,t=v.data["relation"]
                    if s in codes and t in codes and p in predicate_name:
                        docs[codes[s]].setdefault(predicate_name[p],[]).append(codes[t])
            expected=raw_matches(docs)
            actual={name:set() for name in PATTERNS}
            result=findings(r)
            self.assertFalse(result["blocked"])
            names={b:n for n,b in bindings.items()}
            for match in result["matches"]:
                name=names[match["rule"]]
                actual[name].add(tuple(codes[i] for i in match["key"]))
                for v in match["row"]:
                    self.assertEqual(v["revision"],r.revision(v["id"]).number)
            self.assertEqual(actual,expected)
            return result
        with open_db() as r:
            t=transaction(r,"nine named native report bindings")
            for s,oid in types.items():
                t.define_type(object_id=oid)
            standings={s:t.create("term") for s in sorted({p[i] for p in PATTERNS.values() for i in (1,3)})}
            standing_name={v:k for k,v in standings.items()}
            predicates={p:t.define_predicate() for p in sorted({p[4] for p in PATTERNS.values()})}
            predicate_name={v:k for k,v in predicates.items()}
            fixtures={}
            for i,(name,(s,ss,u,us,p,right)) in enumerate(PATTERNS.items(),1):
                first=t.create(type_id=types[s],standing=standings[ss],code=f"{s}-{2*i:03}")
                last=t.create(type_id=types[u],standing=standings[us],code=f"{u}-{2*i+1:03}")
                edge=t.relate(first if right else last,predicates[p],last if right else first)
                # Same edge with wrong first standing is a counterfeit.
                wrong=t.create(type_id=types[s],code=f"{s}-{100+2*i:03}")
                t.relate(wrong if right else last,predicates[p],last if right else wrong)
                definition=dict(version=8,variables={"first":"s","last":"t"},
                    parameters={"s":"type","t":"type","p":"predicate","ss":"term","ts":"term"},
                    edges=[["first","p","last"] if right else ["last","p","first"]],
                    filters=[["first",["standing","ss"]],["last",["standing","ts"]]],
                    project=["first","last"])
                q=t.define_relational_query(**definition)
                params={"s":types[s],"t":types[u],"p":predicates[p],"ss":standings[ss],"ts":standings[us]}
                t.bind(q,params,object_id=bindings[name],code="RULE-"+str(i))
                fixtures[name]=(first,last,edge,q,definition)
            t.commit(); initial=compare(r)
            self.assertEqual(len(initial["matches"]),9)
            name="inverted_premise"; first,last,edge,q,definition=fixtures[name]; binding=bindings[name]
            policy=dict(fail_on=[binding],acknowledgements=[(binding,first)])
            self.assertEqual(sum(row["disposition"]=="acknowledged" for row in dispositions(initial,**policy)["rows"]),1)
            # Report-only commit does not depend on findings' severity.
            t=transaction(r,"revision-only evidence edit")
            t.revise(first,code="CLAIM-900"); commit=t.commit(); changed=compare(r)
            self.assertEqual(commit.operators["rf_match"].inserted,0)
            self.assertEqual(commit.operators["rf_match"].retracted,0)
            self.assertNotEqual(initial["matches"],changed["matches"])
            t=transaction(r,"remove a match by status only")
            t.revise(last,standing=None);t.commit();compare(r)
            self.assertIn((binding,first),dispositions(findings(r),**policy)["stale"])
            h=r.head
            t=transaction(r,"restore rejected match under explicit policy")
            t.revise(last,standing=standings["Proposed"])
            with self.assertRaisesRegex(InvalidMutation,"explicit relational"):
                t.commit(validate=lambda candidate:veto(candidate,fail_on=[binding]))
            self.assertEqual(r.head,h);compare(r)
            t=transaction(r,"acknowledged match allowed without erasing it")
            t.revise(last,standing=standings["Proposed"])
            t.commit(validate=lambda candidate:veto(candidate,**policy));compare(r)
            t=transaction(r,"withdraw edge");t.withdraw(edge);t.commit();compare(r)
            t=transaction(r,"restore edge");t.restore(edge);t.commit();compare(r)
            t=transaction(r,"incompatible rule output")
            t.revise_relational_query(q,**{**definition,"project":["first"]});t.commit()
            self.assertIn(binding,findings(r)["blocked"])
            with self.assertRaises(InvalidMutation):veto(r,fail_on=[binding])
            t=transaction(r,"restore reordered named interface")
            t.revise_relational_query(q,**{**definition,"project":["last","first"]});t.commit();compare(r)
        with open_db() as r:
            compare(r)
            t=transaction(r,"withdraw rule source");t.withdraw(binding);t.commit()
            self.assertIn(binding,findings(r)["blocked"])
            t=transaction(r,"restore rule source");t.restore(binding);t.commit();compare(r)
