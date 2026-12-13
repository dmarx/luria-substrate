"""One-time native adoption and scoped evidence recording for #119."""
import json
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect, review_document, document_ids

root = Path("record/transactions")
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 112
    def oid(code):
        return resolve(r, code)
    before = r.query_result(oid("QUERY-COMMITMENTS"))
    assert len(before["members"]) == 46
    assert "candidate_types" not in before
    old_assessments = {code:r.query_result(oid(code)) for code in
                       ("ASSESSMENTS-ALL","ASSESSMENTS-FRESH","ASSESSMENTS-REVIEW")}
    old_docs = {d:inspect(r,d).status for d in document_ids(r)}
    q,b,v = (oid(code) for code in
             ("QUERY-COMMITMENT-UNION","QUERY-COMMITMENTS","VIEW-COMMITMENTS"))
    t = r.transaction(actor="ChatGPT",reason="Adopt owner-directed dynamic commitment selection after merged #123; record bounded Nucleation source oracle evidence", expected_head=r.head)
    t.revise_expression_query(q,version=5,kind="composition",order="code",
        types=[["reachable","root","p","incoming","transitive"]],
        parameters={"root":"type","p":"predicate"},where=["all"])
    t.revise_binding(b,q,{"root":oid("COMMITMENT"),"p":oid("conceptual-subtype-of")})
    t.create(code="PUB-COMMITMENTS",type_id=oid("PUBLICATION-SPECIFICATION"),
        properties={oid("publication-definition"):{
            "version":2,"scope":"views","purpose":"Discover commitments through the authored conceptual-subtype-of hierarchy; structural contracts and standing remain independent.",
            "sections":[{"title":"Commitments","view":v}],
            "renderers":["view-text-v1","view-html-v1"],"defaults":["view-text-v1"]}})
    def source(code,title,locator):
        return t.create(code=code,type_id=oid("SOURCE"),properties={
            oid("source-title"):title,oid("source-locator"):locator})
    def observation(code,title,body,sources):
        text="\n## "+title+"\n\n"+body+"\n"
        f=t.fragment(text,authors=["ChatGPT"])
        x=t.composition([Placement.slice(f,0,len(text))],code=code,
                         type_id=oid("OBSERVATION"),standing=oid("Active"))
        for s in sources:
            t.relate(x,oid("evidence"),s)
        return x
    pilot=source("SRC-DYNAMIC-QUERY-123","Merged #123 independent dynamic domain and compatibility verification",
                 "https://github.com/dmarx/luria-substrate/actions/runs/49063395363")
    parity=source("SRC-DYNAMIC-QUERY-123-PARITY","Merged #123 upstream parity run",
                 "https://github.com/dmarx/luria-substrate/actions/runs/49063395335")
    observation("OBS-055","Dynamic commitment selection can follow asserted conceptual subtype edges",
        "The #123 pilot uses a reusable callback worklist with tracked adjacency and type-member reads, including empty reads and independently bound consumers. The independent three-format fixtures exercise cycles, duplicate support, withdrawal, restoration, rollback/reopen and copy migration from earlier plans. Restricted publication scopes reject v5 conservatively. Its initial standard CI and upstream parity passed. The owner merged #123 and #124. This contribution revises the existing QUERY-COMMITMENT-UNION and QUERY-COMMITMENTS identities in place to follow incoming transitive conceptual-subtype-of edges, with a separate unrestricted PUB-COMMITMENTS. Exact GOAL and REQUIREMENT publications remain unchanged. At native head 112 the exact union has 46 members; adoption must preserve the exact set and expose the two candidate types. Tests must exercise the adopted query without restaging its definition. This is reachability, not inherited structural contracts, semantic proof, automatic classification or unrestricted recursion. No satisfaction assessment is implied by the pilot or adoption.",[pilot,parity])
    corpus=source("SRC-NUCLEATION-QUERY-ORACLE","Pinned Nucleation independent source-scan workload run",
                  "https://github.com/dmarx/luria-substrate/actions/runs/49066890711")
    corpus_pr=source("SRC-NUCLEATION-QUERY-ORACLE-IMPLEMENTATION","Exact source oracle and inventory revision",
                  "https://github.com/dmarx/luria-substrate/blob/bf37dc462892656454e6a344c17161c6559386c1/project/nucleation_query_workloads.py")
    observation("OBS-056","Pinned Nucleation source scan agrees with scoped generated workload results",
        "The #125 source oracle in PR #136 scanned 13,778 selected-scheme frontmatter documents at Nucleation 8c02008. Independent raw-field scans matched the complete 348 argument-to-conclusion pairs and 41 conclusion/argument/undercutter triples from the generated outline, with zero missing or extra rows. The agent backlog count 265 and exact published top 15 order agreed. Reading headline counts 1110 active, 971 with a line, 139 without a line agreed; these counts alone are not row-level parity. The separately computed argued_from triples are expected rows for #126, not an upstream chain-parity claim. A Rejected ARG can be visible in the outline while not contributing an argued_from step; eligibility belongs to each query. The pilot does not establish native import fidelity, native query parity, full-corpus performance, or replacement readiness. The run retains source hashes and complete scoped outputs in its artifact. Normal PR CI passed; #136 was marked ready for review, not merged.",[corpus,corpus_pr])
    j.append(t)
    after=r.query_result(b)
    assert set(after["members"])==set(before["members"])
    assert set(after["candidate_types"])=={oid("GOAL"),oid("REQUIREMENT")}
    for code,old in old_assessments.items():
        assert r.query_result(oid(code))==old, code
    for d,old in old_docs.items():
        info=inspect(r,d)
        if info.status != old:
            print("DOC_CHANGE="+json.dumps({"code":info.code,"before":old,"after":info.status,"changes":info.changes}),flush=True)
            assert info.code=="DOC-HANDOFF" and old=="fresh" and info.status=="stale"
            assert not info.blockers and all(c["status"]=="fresh" for c in info.children)
            assert {c["code"] for c in info.changes} <= {"OBS-055","OBS-056"}
            review_document(j,d,actor="ChatGPT",reason="Review handoff after scoped query pilot and source oracle observations",expected_head=r.head)
            assert inspect(r,d).status=="fresh"
    check(r)
    assert not r.findings() and not r.obligations()
    print("NATIVE_ADOPTION="+json.dumps({"head":r.head,"members":len(after["members"]),"candidate_types":after["candidate_types"],"digest":j.digest}),flush=True)
