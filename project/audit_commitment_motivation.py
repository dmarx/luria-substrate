"""Bounded project-local audit of literal COMMITMENT motivation."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect, review_document

root = Path(sys.argv[1])
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 105 and j.digest == "2348fae3d1efc41f92b0ec394352c8c0f51cf8685d7b36b2737a74ff9e64596f"
    def oid(code): return resolve(r, code)
    def members(code): return set(r.query_result(oid(code))["members"])
    requirements = members("QUERY-REQUIREMENTS")
    commitments = members("QUERY-COMMITMENTS")
    assert len(requirements) == 23 and len(commitments) == 3
    assert len(members("ASSESSMENTS-FRESH")) == 23
    preserved = {x:r.get(x).payload for x in requirements | commitments | members("QUERY-GOALS") | members("ASSESSMENTS-ALL")}
    t = r.transaction(actor="ChatGPT",reason="Owner requests requirement-to-literal-COMMITMENT attribution before issue labeling; assert only direct motivation, retain open attribution gaps")
    desc = oid("description")
    p = t.define_predicate(code="motivated-by-commitment",source_types=[oid("REQUIREMENT")],target_types=[oid("COMMITMENT")],
        properties={desc:"A requirement is directly motivated by a general undertaking of literal COMMITMENT type, within its authored scope. Identity-level discovery, not exclusive origin, dependency, adoption, priority, satisfaction or verification evidence. Distinct from motivated-by-goal."})
    c = oid("COMMITMENT-002")
    expected = {oid("REQ-013"),oid("REQ-014")}
    for req in expected:
        t.relate(req,p,c)
    for name, where in (("LINKED",["outgoing","p",["lifecycle","live"]]),
                        ("UNLINKED",["not",["outgoing","p",["lifecycle","live"]]])):
        q = t.define_expression_query(version=3,kind="composition",types=["t"],parameters={"t":"type","p":"predicate"},where=where,order="code",code="REQ-COMMITMENT-QUERY-"+name)
        t.bind(q,{"t":oid("REQUIREMENT"),"p":p},code="REQUIREMENTS-COMMITMENT-"+name)
    source = t.create(code="SRC-COMMITMENT-MOTIVATION-AUDIT",type_id=oid("SOURCE"),
        properties={oid("source-title"):"Pinned native commitment inventory and conditional gate revisions, head 105; transactions 84, 101, 102",
        oid("source-locator"):"https://github.com/dmarx/luria-substrate/tree/615c71c35f5b9852569c0f09be9c54b51e1c730b/record/transactions"})
    body = ("\n## Literal commitment attribution exposes distinct kinds of requirements\n\n"
            "Owner requested linking requirements to literal COMMITMENT objects before GitHub task labels. At baseline 105 there are 23 requirements and three general undertakings. "
            "REQ-013 and REQ-014 are directly motivated by the conditional acceptance undertaking COMMITMENT-002@2 in the sense that they specify the verification and measurement required before the replacement claim; the new edges run requirement to commitment. "
            "REQ-014 also governs storage-default choices outside replacement. REQ-012, REQ-016 and REQ-017 may inform a future replacement review, but their detailed scope is proposed and not established by COMMITMENT-002. REQ-015 is a distinct proposed extension. "
            "COMMITMENT-001@1 is specifically coverage preservation during CI optimization; COMMITMENT-003@1 is short reliable feedback. Neither is the direct origin of general computational correctness or runtime independence. Those undertakings may later motivate explicit requirements, not fabricated links. "
            "The remaining 21 requirements lack a direct literal COMMITMENT link, not necessarily a justification: goals, principles and decisions already supply motivation. Native linked/unlinked queries detect a live relation, not semantic adequacy or adoption. "
            "Interpretation for owner discussion: distinguish established semantic invariants and constraints, proposed capabilities/conditional acceptance gates, and possible missing general undertakings. Do not force every requirement through a redundant COMMITMENT wrapper. The existing literal type is an undertaking not better represented by specialized commitment types. "
            "No new commitments adopted, no requirement standing or assessment changed, no task labels applied in this pass.\n")
    f = t.fragment(body,authors=["ChatGPT"])
    obs = t.composition([Placement.slice(f,0,len(body))],code="OBS-050",type_id=oid("OBSERVATION"),standing=oid("Active"))
    t.relate(obs,oid("evidence"),source)
    j.append(t)
    assert members("REQUIREMENTS-COMMITMENT-LINKED") == expected
    assert members("REQUIREMENTS-COMMITMENT-UNLINKED") == requirements-expected
    assert all(r.get(x).payload==payload for x,payload in preserved.items())
    assert len(members("ASSESSMENTS-FRESH"))==23
    assert not members("ASSESSMENTS-REVIEW")
    for code in ("DOC-REQUIREMENTS","DOC-ROADMAP","DOC-HANDOFF","PASS-AUTHORITY"):
        d=inspect(r,oid(code))
        if d.status=="stale":
            assert code=="DOC-HANDOFF" and not d.blockers and all(c["status"]=="fresh" for c in d.children)
            assert len(d.changes)==1 and d.changes[0]["code"]=="OBS-050"
            review_document(j,oid(code),actor="ChatGPT",reason="Review handoff selection after literal commitment attribution audit; no new commitments adopted",expected_head=r.head)
        assert inspect(r,oid(code)).status=="fresh"
    check(r)
    print("MOTIVATION_SUMMARY="+json.dumps({"linked":sorted(r.get(x).data["code"] for x in expected),"unlinked":sorted(r.get(x).data["code"] for x in requirements-expected),"assessments_fresh":len(members("ASSESSMENTS-FRESH"))}),flush=True)
    for e in entries(root)[105:]:
        print("MOTIVATION_ENTRY="+json.dumps({"path":e.path.name,"raw":e.path.read_text()}),flush=True)
