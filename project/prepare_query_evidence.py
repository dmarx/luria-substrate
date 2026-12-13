"""File verified query evidence and a provisional derived-field requirement."""
import json
import os
from pathlib import Path

from luria_substrate import Placement, Selection
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect, review_document, document_ids

root = Path("record/transactions")
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 114
    def oid(code):
        return resolve(r, code)
    def members(code):
        return set(r.query_result(oid(code))["members"])
    old_commitments = members("QUERY-COMMITMENTS")
    old_requirements = members("QUERY-REQUIREMENTS")
    old_goals = members("QUERY-GOALS")
    old_assessments = {code:members(code) for code in
                       ("ASSESSMENTS-ALL","ASSESSMENTS-FRESH","ASSESSMENTS-REVIEW")}
    old_docs = {d:inspect(r,d).status for d in document_ids(r)}
    req = oid("REQ-026")
    assert r.get(req).number == 1
    t = r.transaction(actor="ChatGPT", reason="File independently verified grouped-query evidence and a proposed derived-field requirement; record direct dynamic commitment empty-domain acceptance evidence", expected_head=r.head)
    def source(code,title,url):
        return t.create(code=code,type_id=oid("SOURCE"),properties={
            oid("source-title"):title,oid("source-locator"):url})
    def entry(code,kind,title,body,standing="Active",properties=None):
        text="\n## "+title+"\n\n"+body+"\n"
        f=t.fragment(text,authors=["ChatGPT"])
        return t.composition([Placement.slice(f,0,len(text))],code=code,
            type_id=oid(kind),standing=oid(standing),properties=properties or {})
    failed=source("SRC-NUCLEATION-GROUPED-FIRST","Initial grouped oracle run exposed missing derived topic semantics",
        "https://github.com/dmarx/luria-substrate/actions/runs/49068549983")
    verified=source("SRC-NUCLEATION-GROUPED-CORRECTED","Corrected grouped oracle run with pinned ontology and exact rows",
        "https://github.com/dmarx/luria-substrate/actions/runs/49068706200")
    config=source("SRC-NUCLEATION-DERIVED-FIELDS","Pinned Nucleation ontology local and reference-derived fields",
        "https://github.com/dmarx/nucleation/blob/8c02008f6044ffd7e10cb9337726b4428e4ce72a/luria.yaml")
    discovery=source("SRC-DERIVED-FIELD-DISCOVERY","Derived-field commitment discovery issue #140",
        "https://github.com/dmarx/luria-substrate/issues/140")
    own=source("SRC-DYNAMIC-COMMITMENT-EMPTY-DOMAIN","Focused actual-binding empty-domain acceptance and generic dynamic-query tests",
        "https://github.com/dmarx/luria-substrate/actions/runs/"+os.environ["GITHUB_RUN_ID"])
    obs=entry("OBS-057","OBSERVATION","Equal grouped counts can hide incorrect derived field semantics",
        "The #139 source oracle at the pinned Nucleation commit matched 1304 published line/reading/user-count tuples, 27 declared line counts and 33 work group tuples, but initially misassigned all 139 no-line readings to no primary topic despite matching their exact identities and headline count. The authored configuration defines primary_topic by tags[0]; THEORY-1005 and THEORY-636 have ordered tags but no authored primary_topic. The corrected run checks the pinned declaration and computes the first tag without changing authored frontmatter; all 139 topic tuples then match, as do the other grouped comparisons. A tag reorder counterexample changes the derived topic without changing membership. The artifact retains source-derived individual users, but the generated page does not expose their identities; this is scoped published-row agreement, not native import or full user-identity parity. NOTE also derives fields from a referenced paper. REQ-032 addresses ordered multivalues and REQ-021 addresses preservation of source mapping, but neither explicitly requires versioned derived-field definitions, dependencies and provenance for native consumers. #140 investigates that gap; no arbitrary template evaluation or legacy compatibility promise follows.")
    for s in (failed,verified,config,discovery):
        t.relate(obs,oid("evidence"),s)
    candidate=entry("REQ-037","REQUIREMENT","Expose declared derived field values without rewriting authored material",
        "Make a bounded class of versioned derived-field definitions independently addressable and queryable, with explicit inputs, result semantics, and attributable revision provenance. Distinguish authored value, explicit default, computed value, absence and blocked evaluation. A computed value must not counterfeit an authored field or automatically become a structural contract, finding, or knowledge judgment. Start with first ordered value and projection from a referenced document, motivated by Nucleation's primary_topic and NOTE derivations. This is a proposed requirement, not a mandate for arbitrary expression evaluation or all upstream derivations.",
        standing="Proposed",properties={
            oid("promotion-condition"):"Owner adopts this obligation after review of #140's bounded local and reference-derived examples, including whether REQ-021 or REQ-032 can cover the gap without changing their intent.",
            oid("acceptance-criteria"):[
                "On pinned fixtures, expose primary_topic from the first authored tag and a declared value derived from a referenced document; compare exact values and source/definition revision references with an independent interpretation. Preserve original authored material and distinguish defaults from derivation.",
                "After reorder, first/last reference, source value, lifecycle and definition changes, recompute every affected result including empty reads; distinguish missing, inadmissible, unresolved, ambiguous and blocked inputs. Specify override and cycle semantics; reject unsupported definitions.",
                "Demonstrate the derived value feeding a query/group without a consumer-specific derivation callback, verify rollback/reopen and historical provenance, and document unsupported derivations and mapping limits. No claim of full legacy parity."]})
    for s in (config,discovery):
        t.relate(candidate,oid("origin"),s)
    t.relate(candidate,oid("motivated-by-goal"),oid("GOAL-008"))
    # Requirement origins are attributed sources; evidence relation is
    # constrained by the existing ontology, not a generic cross-link.
    direct=entry("OBS-058","OBSERVATION","Adopted commitment query selects the first member of a linked empty type",
        "The merged #138 record already uses the version 5 dynamic binding. This focused acceptance run uses that exact authored definition and publication on a disposable journal. It links an empty type through a previously reachable subtype, checks the exact candidate domain before any member exists, adds the first member and checks publication and result identity, then removes the sole route and checks that every fixture member disappears without changing the query or binding revisions. The same run executes the generic independent three-format reachability fixtures for direct/transitive directions, cycles, diamonds, duplicate support, restored endpoints, blocked root/predicate, rollback, historical captures, reopen, and conservative rejection by documentation and context evidence consumers. It verifies the existing declared semantics, not an unrestricted query language or a static bound for v5.")
    t.relate(direct,oid("evidence"),own)
    t.relate(direct,oid("evidence"),oid("SRC-DYNAMIC-QUERY-123"))
    j.append(t)
    assert members("QUERY-COMMITMENTS")==old_commitments|{candidate}
    assert members("QUERY-REQUIREMENTS")==old_requirements|{candidate}
    assert members("QUERY-GOALS")==old_goals
    assert r.get(candidate).data["standing"]==oid("Proposed")
    # Reuse the established native assessment annotation schema and exact
    # predicate identities demonstrated by the first assessment transaction.
    sample=oid("ASSESSMENT-REQ-001-001")
    sample_data=r.get(sample).data
    assessment_type=sample_data["type_id"]
    layer=oid("requirement-assessment-layer")
    assert sample_data["text"]["layer"]==layer
    assesses="652265d7-abff-4d03-b04e-ae5d7cad7eae"
    reason_pred="75bc293a-52b2-4c16-ac74-6d5dac3f2be0"
    assert r.lookup("outgoing",(sample,assesses)) and r.lookup("outgoing",(sample,reason_pred))
    reasons=[oid("OBS-055"),direct]
    revision=r.get(req).number
    selection=Selection(req,revision,((0,len(r.realize(req).text)),))
    t=r.transaction(actor="ChatGPT",reason="Assess REQ-026 revision 1 against scoped merged dynamic-domain evidence and verified actual empty-type acceptance",expected_head=r.head)
    assessment=t.annotate(selection,layer,{"rationale":
        "Satisfied for the requirement's declared finite reachability scope. Criterion 1: the adopted binding and unrestricted publication pass relationship-only extension, linked empty type and first member, and last-route removal with unchanged query/binding payloads. Criterion 2: the independent revision-scan oracle exercises direct/transitive directions, cycles, diamonds, duplicate support, withdrawn/restored types and unavailable root/predicate across three physical formats; blocked is distinct from empty, with rollback/reopen. Criterion 3: the empty dynamic scope is rejected by both restricted documentation and context evidence consumers, and no v5 static bound is admitted. This assessment does not cover inherited contracts, path witnesses, arbitrary recursion, resource bounds or a future relaxed scope guard.",
        "reasons":[[x,r.get(x).number] for x in reasons]},code="ASSESSMENT-REQ-026-001",
        type_id=assessment_type,properties={oid("assessment-outcome"):oid("assessment-satisfied")})
    t.relate(assessment,assesses,req)
    for x in reasons:
        t.relate(assessment,reason_pred,x)
    j.append(t)
    for code in ("ASSESSMENTS-ALL","ASSESSMENTS-FRESH"):
        assert members(code)==old_assessments[code]|{assessment},code
    assert members("ASSESSMENTS-REVIEW")==old_assessments["ASSESSMENTS-REVIEW"]
    for d,old in old_docs.items():
        info=inspect(r,d)
        if info.status!=old:
            print("DOC_CHANGE="+json.dumps({"code":info.code,"before":old,"after":info.status,"changes":info.changes}),flush=True)
            assert info.code=="DOC-HANDOFF" and old=="fresh" and info.status=="stale"
            assert not info.blockers and all(c["status"]=="fresh" for c in info.children)
            assert {c["code"] for c in info.changes}<={"OBS-057","OBS-058"}
            review_document(j,d,actor="ChatGPT",reason="Review handoff after new bounded query observations",expected_head=r.head)
            assert inspect(r,d).status=="fresh"
    check(r)
    assert not r.findings() and not r.obligations()
    print("QUERY_EVIDENCE="+json.dumps({"head":r.head,"candidate":"REQ-037","standing":"Proposed","assessment":"ASSESSMENT-REQ-026-001","outcome":"assessment-satisfied","digest":j.digest}),flush=True)
