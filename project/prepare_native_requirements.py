"""One-time native project representation update; no custom evaluator."""
import json
import sys
from pathlib import Path

from luria_substrate import Placement, Segment
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check
from luria_substrate.documentation import inspect, review_document

root = Path(sys.argv[1])
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 98
    def oid(code):
        result = r.resolve(code)
        assert result is not None, code
        return result
    t = r.transaction(actor="ChatGPT", reason="Owner-directed ontology-first requirements representation; retire redundant project-specific evaluator")
    desc = oid("description")
    def described(text):
        return {"properties": {desc: text}}
    typ = oid("REQUIREMENT-ASSESSMENT")
    # No live or historical assessment instances have used the old format.
    assert not r.lookup("type_members", (typ,))
    assert all(r.revision(x, 1).data["type_id"] != typ for x, _ in r.facts("identity"))
    terms = [
        t.create("term", code="assessment-unsatisfied", **described("Authored judgment that the assessed requirement is not satisfied.")),
        t.create("term", code="assessment-partial", **described("Authored judgment that only part of the assessed requirement is satisfied.")),
        t.create("term", code="assessment-satisfied", **described("Authored judgment that the assessed requirement is demonstrated satisfied.")),
    ]
    vocab = t.vocabulary(terms, code="assessment-outcomes", **described("Satisfaction judgments, not commitment standings or automatically inferred truths."))
    outcome = t.define_field("term", vocabulary=vocab, code="assessment-outcome", **described("Explicit authored satisfaction judgment. Absence of an assessment is not an unsatisfied judgment."))
    t.create("term", code="requirement-assessment-layer", **described("Annotations assessing a pinned requirement composition; rationale and evidence pins are authored in the annotation value."))
    old = r.get(typ)
    t.revise_definition(typ, {**old.data["ontology"], "fields":[outcome], "required":[outcome]},
        properties={**old.data["properties"], desc:"An independently attributed annotation on an exact requirement revision with an authored outcome, rationale and evidence revision pins; review freshness is not satisfaction."})
    t.withdraw(oid("satisfaction-assessment"))
    # Preserve the existing acceptance criteria values, strengthening their
    # native shape without changing any requirement identity or revision.
    criteria = oid("acceptance-criteria")
    old = r.get(criteria)
    t.revise_definition(criteria, {**old.data["ontology"], "value_type":"string", "many":True})
    # Direct origin edges, not claims of demonstrated satisfaction.
    for code in ("GOAL-001", "REQ-001"):
        for source in ("SRC-REQUIREMENTS-PILOT", "SRC-LOCAL-ADOPTION-DEFAULT"):
            if oid(source) not in {v for _, _, v in r.lookup("outgoing", (oid(code), oid("origin")))}:
                t.relate(oid(code), oid("origin"), oid(source))
    work = t.create(code="SRC-ONTOLOGY-CONSTRAINT-WORK", type_id=oid("SOURCE"),
        properties={oid("source-title"):"Owner ontology constraint proposal and dictionary completeness work item",
                    oid("source-locator"):"https://github.com/dmarx/luria-substrate/issues/88"})
    t.relate(oid("REQ-001"), oid("origin"), work)
    # Ordinary, versioned queries. Separate identity-result review queries
    # from textual realization; an annotation is not a string.
    q = t.define_expression_query(types=["t"], parameters={"t":"type"}, where=["type","t"],
        kind="composition", order="code", code="QUERY-COMMITMENT-MATERIAL")
    goals = t.bind(q, {"t":oid("GOAL")}, code="QUERY-GOALS")
    reqs = t.bind(q, {"t":oid("REQUIREMENT")}, code="QUERY-REQUIREMENTS")
    gv = t.view([Segment.query(goals)], code="VIEW-GOALS")
    rv = t.view([Segment.query(reqs)], code="VIEW-REQUIREMENTS")
    t.create(code="PUB-GOALS-REQUIREMENTS", type_id=oid("PUBLICATION-SPECIFICATION"),
        properties={oid("publication-definition"):{
            "version":2,"scope":"views","purpose":"Discover authored goals and requirements; see native properties and relations for criteria and standing.",
            "sections":[{"title":"Goals","view":gv},{"title":"Requirements","view":rv}],
            "renderers":["view-text-v1","view-html-v1"],"defaults":["view-text-v1"]}})
    ready = ["and",["anchor-state","current"],["pin-state","reasons","p","current"]]
    for code, where in (("ALL",["type","t"]),("FRESH",ready),("REVIEW",["not",ready])):
        params = {"t":"type"}
        values = {"t":typ}
        if code != "ALL":
            params["p"] = "predicate"
            values["p"] = oid("assessment-evidence")
        q = t.define_expression_query(version=4, kind="annotation", types=["t"],
            parameters=params, where=where, order="code", code="ASSESSMENT-QUERY-"+code)
        t.bind(q, values, code="ASSESSMENTS-"+code)
    source = t.create(code="SRC-NATIVE-REQUIREMENT-TRIAL", type_id=oid("SOURCE"),
        properties={oid("source-title"):"Generic annotation review and native requirement discovery trial",
                    oid("source-locator"):"https://github.com/dmarx/luria-substrate/actions/runs/49006398392"})
    body = ("\n## Native requirements need no requirements-specific substrate implementation\n\n"
        "Owner directed closing PR #109 unmerged and restarting #89 as project-local representation. "
        "The disposable trial at c1165fda verified the existing goal and requirement selections, exact annotation anchor and evidence pins, stale evidence, unrelated edits, unchanged commitment and replay. "
        "Use the existing typed compositions, ordinary native queries and annotations. Retire the unused JSON assessment field and use an authored outcome vocabulary; no verdict is created for either existing requirement. "
        "The native freshness query reports current anchors and evidence pins, not a validated satisfaction claim. "
        "No automatic latest verdict, requirement aggregation, anchor/edge equivalence constraint, nonempty acceptance-criteria enforcement or priority algorithm is introduced. "
        "This is a project representation choice, not an extension of the generic evaluator or a migration of DOC-REQUIREMENTS.\n")
    f = t.fragment(body, authors=["ChatGPT"])
    obs = t.composition([Placement.slice(f,0,len(body))], code="OBS-048",
        type_id=oid("OBSERVATION"), standing=oid("Active"))
    t.relate(obs, oid("evidence"), source)
    j.append(t)
    for code in ("ASSESSMENTS-ALL","ASSESSMENTS-FRESH","ASSESSMENTS-REVIEW"):
        assert r.query_result(oid(code))["members"] == []
    for code in ("PASS-AUTHORITY","DOC-REQUIREMENTS","DOC-HANDOFF"):
        info = inspect(r, oid(code))
        print("REQUIREMENTS_REVIEW="+json.dumps({"code":code,"status":info.status,"changes":info.changes,
              "children":info.children,"blockers":info.blockers}), flush=True)
        if info.status == "stale":
            assert all(c["status"] == "fresh" for c in info.children)
            assert all(c["code"] == "OBS-048" for c in info.changes), info.changes
            review_document(j, oid(code), actor="ChatGPT", reason="Review scoped native requirements representation observation", expected_head=r.head)
        assert inspect(r, oid(code)).status == "fresh"
    check(r)
    for e in entries(root)[98:]:
        print("NATIVE_REQUIREMENTS_ENTRY="+json.dumps({"path":e.path.name,"raw":e.path.read_text()}), flush=True)
