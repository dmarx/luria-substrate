"""Project-local requirements representation trial, no custom evaluator.

Run only on a disposable journal. Hypothetical verdicts here are fixtures,
not project assessments. The purpose is to exercise existing generic APIs.
"""
from pathlib import Path
import json
import shutil
import tempfile

from luria_substrate import Placement, Segment, Selection
from luria_substrate.journal import Journal

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


def run():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "journal"
        shutil.copytree(ROOT, path)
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

            # Ordinary native query and view, over the existing ontology.
            t = tx("Select existing goals and requirements")
            q = t.define_expression_query(
                types=["goal", "req"],
                parameters={"goal":"type", "req":"type"},
                where=["or", ["type","goal"], ["type","req"]],
                kind="composition", order="code")
            binding = t.bind(q, {"goal":oid("GOAL"), "req":oid("REQUIREMENT")})
            view = t.view([Segment.query(binding)])
            append(t)
            codes = [r.get(x).data["code"] for x in r.query_result(binding)["members"]]
            assert {"GOAL-001","GOAL-002","REQ-001","REQ-002"} <= set(codes)
            req = oid("REQ-001")
            assert r.get(req).data["standing"] == oid("Active")
            assert r.get(req).data["properties"][oid("acceptance-criteria")]
            assert any(target == oid("GOAL-001") for _,_,target in
                       r.lookup("outgoing", (req, oid("motivated-by-goal"))))
            assert r.preview(view).status == "ok"

            # Try an assessment as a native annotation with an anchored
            # requirement revision and ordinary evidence pins. No existing
            # assessment identity is replaced. On this private copy only,
            # remove the redundant old JSON field from the type contract.
            t = tx("Trial annotation-based assessment representation")
            typ = oid("REQUIREMENT-ASSESSMENT")
            old = r.get(typ).data["ontology"]
            assert not r.lookup("type_members", (typ,))
            t.revise_definition(typ, {**old, "fields": [], "required": []})
            layer = t.create("term", code="FIXTURE-ASSESSMENT-LAYER")
            material = "Hypothetical evidence, not an actual project verdict."
            fragment = t.fragment(material)
            evidence = t.composition([Placement.slice(fragment, 0, len(material))],
                                     code="FIXTURE-EVIDENCE", type_id=oid("OBSERVATION"),
                                     standing=oid("Active"))
            append(t)
            t = tx("Anchor a hypothetical assessment to exact requirement and evidence revisions")
            revision = r.get(req).number
            assessment = t.annotate(
                Selection(req, revision, ((0, len(r.realize(req).text)),)),
                layer, {"outcome":"partially-satisfied", "rationale":"Fixture only",
                        "reasons":[[evidence,1]]},
                code="FIXTURE-ASSESSMENT", type_id=typ)
            t.relate(assessment, oid("assesses-requirement"), req)
            t.relate(assessment, oid("assessment-evidence"), evidence)
            q = t.define_expression_query(
                version=4, kind="annotation", types=["t"],
                parameters={"t":"type", "p":"predicate"},
                where=["and", ["anchor-state","current"], ["pin-state","reasons","p","current"]],
                order="code")
            fresh = t.bind(q, {"t":typ, "p":oid("assessment-evidence")})
            append(t)
            assert r.query_result(fresh)["members"] == [assessment]
            original = r.revision(assessment,1).payload
            t = tx("Unrelated edit")
            t.fragment("unrelated")
            append(t)
            assert r.query_result(fresh)["members"] == [assessment]
            t = tx("Evidence revision invalidates pin")
            t.revise(evidence, code="FIXTURE-EVIDENCE-REVISED")
            append(t)
            assert r.query_result(fresh)["members"] == []
            assert r.revision(assessment,1).payload == original
            assert r.get(req).data["standing"] == oid("Active")
            # Reopen the journal to verify native replay without project
            # policy modules. The source record is never mutated.
            print("NATIVE_REQUIREMENT_TRIAL=" + json.dumps({
                "selected":codes, "assessment":assessment,
                "evidence_revision_stales_selection":True,
                "unrelated_edit_preserves_selection":True,
                "historical_assessment_preserved":True,
                "commitment_unchanged":True, "head":r.head}))
        with Journal(path) as reopened:
            assert not reopened.record.findings()
            assert reopened.record.query_result(fresh)["members"] == []
            assert reopened.record.revision(assessment,1).payload == original


if __name__ == "__main__":
    run()
