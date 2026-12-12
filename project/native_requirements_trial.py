"""Exercise authored native requirements on a private journal copy.

Hypothetical verdicts are fixtures, never project assessments. Use only
generic substrate capabilities, including existing tracked review facts.
"""
from pathlib import Path
import json
import shutil
import sys
import tempfile

from luria_substrate import Placement, Selection
from luria_substrate.journal import Journal

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


def run(source=ROOT):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "journal"
        shutil.copytree(source, path)
        with Journal(path) as journal:
            r = journal.record
            assert not r.findings()
            def oid(code):
                result = r.resolve(code)
                assert result is not None, code
                return result
            def tx(reason):
                return r.transaction(actor="project-local fixture", reason=reason)
            def append(t):
                journal.append(t)
                assert not r.findings(), r.findings()
            def members(code):
                return r.query_result(oid(code))["members"]

            assert {r.get(x).data["code"] for x in members("QUERY-GOALS")} >= {"GOAL-001","GOAL-002"}
            assert {r.get(x).data["code"] for x in members("QUERY-REQUIREMENTS")} >= {"REQ-001","REQ-002"}
            assert r.preview(oid("VIEW-GOALS")).status == "ok"
            assert r.preview(oid("VIEW-REQUIREMENTS")).status == "ok"
            req = oid("REQ-001")
            assert r.get(req).data["standing"] == oid("Active")
            assert r.get(req).data["properties"][oid("acceptance-criteria")]
            assert any(target == oid("GOAL-001") for _,_,target in
                       r.lookup("outgoing", (req, oid("motivated-by-goal"))))
            for code in ("GOAL-001","GOAL-002","REQ-001","REQ-002"):
                assert r.lookup("outgoing",(oid(code),oid("origin")))

            # No assessment is manufactured in the authoritative record.
            before = set(members("ASSESSMENTS-ALL"))
            t = tx("Create hypothetical evidence and a proposed requirement")
            material = "Fixture evidence, not an actual project verdict."
            fragment = t.fragment(material)
            evidence = t.composition([Placement.slice(fragment,0,len(material))],
                code="FIXTURE-EVIDENCE",type_id=oid("OBSERVATION"),standing=oid("Active"))
            text = "A hypothetical proposed requirement"
            f = t.fragment(text)
            proposed = t.composition([Placement.slice(f,0,len(text))],code="FIXTURE-PROPOSED-REQUIREMENT",
                type_id=oid("REQUIREMENT"),standing=oid("Proposed"),
                properties={oid("acceptance-criteria"):["Hypothetical criterion"]})
            t.relate(proposed,oid("motivated-by-goal"),oid("GOAL-001"))
            append(t)
            t = tx("Author hypothetical satisfaction judgments using native annotation")
            assertions = {}
            def annotate(target, code, outcome, pins):
                a = t.annotate(Selection(target,r.get(target).number,((0,len(r.realize(target).text)),)),
                    oid("requirement-assessment-layer"),{"rationale":"Fixture only","reasons":pins},
                    type_id=oid("REQUIREMENT-ASSESSMENT"),code=code,
                    properties={oid("assessment-outcome"):oid(outcome)})
                assertions[a] = [t.relate(a,oid("assesses-requirement"),target)]
                if pins:
                    assertions[a].append(t.relate(a,oid("assessment-evidence"),evidence))
                return a
            a = annotate(req,"FIXTURE-ASSESSMENT","assessment-unsatisfied",[[evidence,1]])
            p = annotate(proposed,"FIXTURE-POSITIVE","assessment-satisfied",[[evidence,1]])
            bad = annotate(proposed,"FIXTURE-NO-EVIDENCE","assessment-satisfied",[])
            wrong = annotate(req,"FIXTURE-INVALID-PIN","assessment-partial",[[evidence,99]])
            append(t)
            assert set(members("ASSESSMENTS-ALL"))-before == {a,p,bad,wrong}
            assert {a,p} <= set(members("ASSESSMENTS-FRESH"))
            assert {bad,wrong} <= set(members("ASSESSMENTS-REVIEW"))
            assert not {bad,wrong} & set(members("ASSESSMENTS-FRESH"))
            assert r.get(req).data["standing"] == oid("Active")
            assert r.get(proposed).data["standing"] == oid("Proposed")
            original = r.revision(a,1).payload
            t = tx("Unrelated edit")
            t.fragment("unrelated")
            append(t)
            assert {a,p} <= set(members("ASSESSMENTS-FRESH"))
            t = tx("Requirement metadata changes exact anchor revision")
            t.revise(req,properties={oid("acceptance-criteria"):["Changed fixture criterion"]})
            append(t)
            assert a not in members("ASSESSMENTS-FRESH") and a in members("ASSESSMENTS-REVIEW")
            assert p in members("ASSESSMENTS-FRESH")
            t = tx("Evidence revision invalidates pin")
            t.revise(evidence,code="FIXTURE-EVIDENCE-REVISED")
            append(t)
            assert p not in members("ASSESSMENTS-FRESH") and p in members("ASSESSMENTS-REVIEW")
            assert r.revision(a,1).payload == original
            # Native withdrawal does not cascade over independent relation
            # identities. Retire the assertions explicitly in the same batch.
            relation_history = {edge: r.revision(edge,1).payload for edge in assertions[a]}
            t = tx("Withdraw hypothetical assessment and its assertions, preserving history")
            t.withdraw(a)
            for edge in assertions[a]:
                t.withdraw(edge)
            append(t)
            for edge, payload in relation_history.items():
                assert r.get(edge).data["withdrawn"]
                assert r.revision(edge,1).payload == payload
            assert a not in members("ASSESSMENTS-ALL")
            assert r.revision(a,1).payload == original
            print("NATIVE_REQUIREMENT_TRIAL="+json.dumps({
                "authored_native_queries":True,"requirement_revision_stales_anchor":True,
                "evidence_revision_stales_pin":True,"unrelated_edit_preserves_selection":True,
                "missing_evidence_and_bad_pins_are_review_candidates":True,
                "historical_assessment_preserved":True,"commitment_unchanged":True,"head":r.head}))
        with Journal(path) as reopened:
            r = reopened.record
            assert not r.findings()
            assert a not in r.query_result(r.resolve("ASSESSMENTS-ALL"))["members"]
            assert p in r.query_result(r.resolve("ASSESSMENTS-REVIEW"))["members"]
            assert r.revision(a,1).payload == original
            for edge, payload in relation_history.items():
                assert r.get(edge).data["withdrawn"]
                assert r.revision(edge,1).payload == payload


if __name__ == "__main__":
    run(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT)
