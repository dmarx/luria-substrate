"""Project-local conceptual subsumption and identity-preserving reclassification."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect, review_document

root=Path(sys.argv[1])
with Journal(root,validate=check) as j:
    r=j.record
    assert r.head==105 and j.digest=="2348fae3d1efc41f92b0ec394352c8c0f51cf8685d7b36b2737a74ff9e64596f"
    def oid(code): return resolve(r,code)
    def members(code): return set(r.query_result(oid(code))["members"])
    old_reqs,old_goals,old_commitments=map(members,("QUERY-REQUIREMENTS","QUERY-GOALS","QUERY-COMMITMENTS"))
    assert (len(old_reqs),len(old_goals),len(old_commitments))==(23,6,3)
    old_assessments=members("ASSESSMENTS-ALL")
    assert old_assessments==members("ASSESSMENTS-FRESH")
    preserved={x:r.get(x).payload for x in old_reqs|old_goals|old_assessments}
    mapping=[
        ("COMMITMENT-001","REQ-024","REQUIREMENT",[
            "For CI optimization, account for existing test identities and verification obligations, including environment and cadence changes.",
            "Document each deliberate coverage or verification-policy change, its rationale and risk; investigate unknown rationale rather than assuming safe removal.",
            "Verify retained coverage and the intended feedback improvement against the baseline; green status alone is not equivalent confidence."]),
        ("COMMITMENT-002","REQ-025","REQUIREMENT",[
            "Before a replacement readiness claim, obtain explicit owner review of the proposed scope, independent verification, representative measurements and applicable operational boundaries.",
            "Record the reviewed scope, evidence and decision; completion of a task or passing checks alone does not authorize a replacement claim. No obligation to pursue replacement now."]),
        ("COMMITMENT-003","GOAL-007","GOAL",None),
    ]
    originals={code:r.get(oid(code)) for code,_,_,_ in mapping}
    assert {v.id for v in originals.values()}==old_commitments
    origin=oid("origin")
    original_edges={x:r.get(x).payload for x,k in r.facts("identity") if k=="relation" and not r.get(x).data["withdrawn"] and any(y in old_commitments for y in (r.get(x).data["relation"][0],r.get(x).data["relation"][2]))}
    t=r.transaction(actor="ChatGPT",reason="Owner-endorsed conceptual subsumption: classify residual commitments as requirements and goals, preserving identities and history")
    desc=oid("description")
    commitment=oid("COMMITMENT")
    goal,req=oid("GOAL"),oid("REQUIREMENT")
    # Retain the historical type identity as a documented conceptual umbrella.
    # This is not a kernel abstract type: no implicit subtype inference,
    # inherited contracts, automatic classification or abstract-type enforcement.
    v=r.get(commitment)
    t.revise(commitment,properties={**v.data["properties"],desc:
        "Conceptual umbrella for undertakings: goals are outcomes we undertake to pursue; requirements are conditions we undertake to honor. Do not directly classify new material here under this project convention. The native structural type remains live for historical identity and conceptual relations; it is not an enforced abstract superclass. Other governing kinds are not classified by this bounded pilot."})
    assert r.resolve("conceptual-subtype-of") is None
    p=t.define_predicate(code="conceptual-subtype-of",
        properties={desc:"Authored synchronic conceptual subsumption between structural type definitions: the source denotes a narrower category than the target. Neither historical transformation nor executable inheritance. Endpoints are structural types by project convention; native predicate endpoint contracts constrain classifications, not the structural kind of untyped definition objects, so this convention is not kernel-enforced. No inferred membership, transitive closure, standing or contract inheritance."})
    t.relate(goal,p,commitment)
    t.relate(req,p,commitment)
    new_reqs=set()
    for old,new,kind,criteria in mapping:
        v=originals[old]
        assert r.resolve(new) is None
        assert v.data["standing"]==oid("Active")
        props=dict(v.data["properties"])
        if criteria:
            props[oid("acceptance-criteria")]=criteria
            new_reqs.add(v.id)
        # Existing text, origin assertions, standing and UUID are unchanged.
        t.revise(v.id,code=new,type_id=oid(kind),properties=props)
    new_goal=originals["COMMITMENT-003"].id
    t.relate(originals["COMMITMENT-001"].id,oid("motivated-by-goal"),new_goal)
    # Conditional gate relates to proposed outcome without adopting it.
    t.relate(originals["COMMITMENT-002"].id,oid("motivated-by-goal"),oid("GOAL-004"))
    # Exact-type union is authored explicitly. Not a dynamic subtype traversal.
    q=t.define_expression_query(types=["g","r"],parameters={"g":"type","r":"type"},
        where=["or",["type","g"],["type","r"]],kind="composition",order="code",code="QUERY-COMMITMENT-UNION")
    t.revise_binding(oid("QUERY-COMMITMENTS"),q,{"g":goal,"r":req})
    pub=oid("PUB-GOALS-REQUIREMENTS")
    field=oid("publication-definition")
    spec=r.get(pub).data["properties"][field]
    assert len(spec["sections"])==3
    t.revise(pub,properties={field:{**spec,"purpose":"Discover authored commitments through the GOAL and REQUIREMENT categories; inspect standing, criteria and provenance independently.",
        "sections":spec["sections"][:2]}})
    src=t.create(code="SRC-COMMITMENT-SUBSUMPTION",type_id=oid("SOURCE"),
        properties={oid("source-title"):"Owner-endorsed conceptual subsumption correction, superseded motivation pilot #117",
                    oid("source-locator"):"https://github.com/dmarx/luria-substrate/pull/117#issuecomment-7660223955"})
    for v in originals.values():
        t.relate(v.id,origin,src)
    body=("\n## Commitments are an umbrella category, not a mandatory motivating parent\n\n"
          "Owner agreed to represent GOAL and REQUIREMENT as conceptual subtypes of COMMITMENT using existing ontology features and redistribute the residual undertakings. "
          "The earlier #117 direct-motivation candidate passed its scoped checks but was closed unmerged: it addressed an unnecessary requirement to create literal commitment parents. "
          "Preserve the COMMITMENT structural definition's identity as a conceptual umbrella with no direct members under a project convention. Conceptual-subtype-of assertions relate the GOAL and REQUIREMENT type definitions to it. "
          "Native predicate contracts cannot restrict these untyped definition endpoints by structural kind; the assertions are authoring conventions, not inherited contracts or executable subtype membership. Historical specialization transformations are not used as synchronic subsumption. "
          "Reclassify COMMITMENT-001 as REQ-024 (verification coverage during CI optimization), COMMITMENT-002 as REQ-025 (explicit owner acceptance review, conditional on a replacement claim), and COMMITMENT-003 as GOAL-007 (short reliable feedback cycles). Preserve UUIDs, original prose, standing and prior assertions; retain original labels in historical revisions. "
          "REQ-024 and REQ-025 acquire explicit criteria, but no satisfaction assessments; existing assessments remain anchored to their original requirements. "
          "QUERY-COMMITMENTS uses a versioned exact-type union of GOAL and REQUIREMENT. PUB-GOALS-REQUIREMENTS publishes both once, not a duplicated general section. "
          "No inheritance, dynamic hierarchy expansion, abstract-type enforcement, taxonomy of principles/guidelines/decisions, new library machinery or task labeling is adopted.\n")
    f=t.fragment(body,authors=["ChatGPT"])
    obs=t.composition([Placement.slice(f,0,len(body))],code="OBS-050",type_id=oid("OBSERVATION"),standing=oid("Active"))
    t.relate(obs,oid("evidence"),src)
    j.append(t)
    assert not r.lookup("type_members",(commitment,))
    assert members("QUERY-REQUIREMENTS")==old_reqs|new_reqs
    assert members("QUERY-GOALS")==old_goals|{new_goal}
    assert members("QUERY-COMMITMENTS")==old_reqs|old_goals|old_commitments
    assert r.preview(oid("VIEW-COMMITMENTS")).status=="ok"
    assert all(r.get(x).payload==payload for x,payload in preserved.items())
    assert all(r.get(x).payload==payload for x,payload in original_edges.items())
    for old,new,kind,criteria in mapping:
        prior=originals[old]
        current=r.get(oid(new))
        assert current.id==prior.id and current.data["type_id"]==oid(kind)
        assert r.revision(prior.id,prior.number).payload==prior.payload
        assert current.data["text"]==prior.data["text"] and current.data["standing"]==prior.data["standing"]
        assert r.resolve(old) is None
        assert r.lookup("outgoing",(current.id,origin))
    assert {target for _,_,target in r.lookup("outgoing",(goal,p))}=={commitment}
    assert {target for _,_,target in r.lookup("outgoing",(req,p))}=={commitment}
    assert members("ASSESSMENTS-FRESH")==old_assessments and not members("ASSESSMENTS-REVIEW")
    for code in ("DOC-REQUIREMENTS","DOC-ROADMAP","DOC-HANDOFF","PASS-AUTHORITY"):
        d=inspect(r,oid(code))
        if d.status=="stale":
            assert code=="DOC-HANDOFF" and not d.blockers and all(c["status"]=="fresh" for c in d.children)
            assert len(d.changes)==1 and d.changes[0]["code"]=="OBS-050"
            review_document(j,oid(code),actor="ChatGPT",reason="Review handoff after commitment conceptual subsumption; existing guidance remains accurate",expected_head=r.head)
        assert inspect(r,oid(code)).status=="fresh"
    check(r)
    assert not r.obligations()
    print("SUBSUMPTION_SUMMARY="+json.dumps({"goals":len(members("QUERY-GOALS")),"requirements":len(members("QUERY-REQUIREMENTS")),"union":len(members("QUERY-COMMITMENTS")),"direct":len(r.lookup("type_members",(commitment,))),"fresh_assessments":len(members("ASSESSMENTS-FRESH")),"identity_crosswalk":{old:{"new":new,"id":originals[old].id} for old,new,_,_ in mapping}}),flush=True)
    for e in entries(root)[105:]:
        print("SUBSUMPTION_ENTRY="+json.dumps({"path":e.path.name,"raw":e.path.read_text()}),flush=True)
