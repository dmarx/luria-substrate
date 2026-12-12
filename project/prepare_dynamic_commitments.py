"""Adopt the verified dynamic domain pilot on the project record."""
import json
import os
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect, review_document

root=Path(sys.argv[1])
with Journal(root,validate=check) as j:
    r=j.record
    assert r.head==107 and j.digest=="25194b0666dc06361716fdbdd4b922fc7965fb5edecf13880ab2aa8523b4b711"
    def oid(code): return resolve(r,code)
    b=oid("QUERY-COMMITMENTS")
    q=oid("QUERY-COMMITMENT-UNION")
    v=oid("VIEW-COMMITMENTS")
    before=set(r.query_result(b)["members"])
    fresh=set(r.query_result(oid("ASSESSMENTS-FRESH"))["members"])
    assert len(before)==32 and len(fresh)==23
    t=r.transaction(actor="ChatGPT",reason="Owner-directed dynamic commitment selection using generic relationship-derived type domains")
    t.revise_expression_query(q,version=5,kind="composition",order="code",
        types=[["reachable","root","p","incoming","transitive"]],
        parameters={"root":"type","p":"predicate"},where=["all"])
    t.revise_binding(b,q,{"root":oid("COMMITMENT"),"p":oid("conceptual-subtype-of")})
    t.create(code="PUB-COMMITMENTS",type_id=oid("PUBLICATION-SPECIFICATION"),
        properties={oid("publication-definition"):{
        "version":2,"scope":"views","purpose":"Discover commitments through the authored conceptual-subtype-of hierarchy; exact structural contracts and standing remain independent.",
        "sections":[{"title":"Commitments","view":v}],
        "renderers":["view-text-v1","view-html-v1"],"defaults":["view-text-v1"]}})
    source=t.create(code="SRC-DYNAMIC-QUERY-DOMAIN-PILOT",type_id=oid("SOURCE"),
        properties={oid("source-title"):"Dynamic type domain independent oracle and legacy query contract verification",
        oid("source-locator"):"https://github.com/dmarx/luria-substrate/actions/runs/"+os.environ["GITHUB_RUN_ID"]})
    body=("\n## Conceptual subsumption can drive a dynamic candidate domain\n\n"
        "Owner asked that a new conceptual-subtype-of relationship extend QUERY-COMMITMENTS without editing the query or binding. "
        "The prior #118 exact-type union had to be edited to extend its domain. The version 5 text query pilot follows a named asserted predicate in a declared direction, directly or transitively, through nonwithdrawn structural types. "
        "It selects their exact type partitions, excludes the root unless explicitly included, terminates cycles and deduplicates paths. It tracks empty adjacency and membership reads. "
        "The independent revision-scan oracle, mutation fixtures in three physical formats, blocked root/predicate, rollback/reopen, restricted scope rejection and verified copy upgrade tests precede this candidate. "
        "The first copy-upgrade test exposed a missing v4 family suffix; the corrected pilot verifies it. "
        "The existing commitment query and binding identities are revised in place to follow incoming transitive conceptual-subtype-of edges from COMMITMENT. The new PUB-COMMITMENTS consumes the dynamic view; PUB-GOALS-REQUIREMENTS remains a distinct exact-category publication. "
        "The result manifest records the selected domain, including empty types, not path proofs or semantic reliance. "
        "Restricted documentation and context evidence selections reject unbounded dynamic domains conservatively. No structural inheritance, automatic classification, generic nested endpoint expressions, recursive differential scheduler, arbitrary joins, new commitment assessment or priority claim.\n")
    f=t.fragment(body,authors=["ChatGPT"])
    obs=t.composition([Placement.slice(f,0,len(body))],code="OBS-051",type_id=oid("OBSERVATION"),standing=oid("Active"))
    t.relate(obs,oid("evidence"),source)
    j.append(t)
    assert set(r.query_result(b)["members"])==before
    assert set(r.query_result(b)["candidate_types"])=={oid("GOAL"),oid("REQUIREMENT")}
    assert set(r.query_result(oid("ASSESSMENTS-FRESH"))["members"])==fresh
    for code in ("DOC-REQUIREMENTS","DOC-ROADMAP","DOC-HANDOFF","PASS-AUTHORITY"):
        d=inspect(r,oid(code))
        if d.status=="stale":
            assert code=="DOC-HANDOFF" and not d.blockers and all(c["status"]=="fresh" for c in d.children)
            assert len(d.changes)==1 and d.changes[0]["code"]=="OBS-051"
            review_document(j,oid(code),actor="ChatGPT",reason="Review handoff after dynamic commitment selection observation",expected_head=r.head)
        assert inspect(r,oid(code)).status=="fresh"
    check(r)
    for e in entries(root)[107:]:
        print("DYNAMIC_NATIVE_ENTRY="+json.dumps({"path":e.path.name,"raw":e.path.read_text()}),flush=True)
