"""Prepare a bounded verification-stewardship protocol on a disposable journal.

Registration only: no test retirement, execution, or fulfillment judgment.
"""
import argparse
import json
from pathlib import Path

from luria_substrate import Placement, Segment
from luria_substrate.documentation import inspect, review_document
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.publication_profiles import select

NUC = "https://github.com/dmarx/nucleation/blob/8c02008f6044ffd7e10cb9337726b4428e4ce72a/record/claims.d/"
BASE = "https://github.com/dmarx/luria-substrate/"

def prepare(root):
    with Journal(root, validate=check) as j:
        r=j.record
        assert r.head==121
        def oid(c): return resolve(r,c)
        # Reuse the live native vocabulary; no separate test scoring ontology.
        for c in ("UNDERTAKING","applies-in-context","addresses-requirement",
                  "procedure-for","description","origin","evidence","PROTOCOL",
                  "OBSERVATION","REQUIREMENT","SOURCE","acceptance-criteria"):
            assert not r.get(oid(c)).data["withdrawn"],c
        def new(c):
            assert r.resolve(c) is None,c
            return c
        t=r.transaction(actor="ChatGPT",reason="Owner endorses bounded verification stewardship investigation; preserve capability independently of realized use")
        def source(code,title,url):
            return t.create(code=new(code),type_id=oid("SOURCE"),properties={
                oid("source-title"):title,oid("source-locator"):url})
        def material(code,title,body,kind,**kwargs):
            text=f"\n## {title}\n\n{body}\n"
            f=t.fragment(text,authors=["ChatGPT"])
            return t.composition([Placement.slice(f,0,len(text))],code=new(code),type_id=oid(kind),**kwargs)
        owner=source("SRC-VERIFICATION-STEWARDSHIP-REVIEW","Participant report of owner endorsement of prospective test-usefulness inquiry; CI context tracked in PR 165",BASE+"pull/165")
        sources={}
        for code,title in [
            ("CLAIM-577","Last-peak budgeting shrinks what is reachable"),
            ("CLAIM-878","Peak budgets favour provisional dispatch"),
            ("CLAIM-921","Use-following budgets can lose a capability"),
            ("CLAIM-1670","Successful intervention can conceal its own necessity"),
            ("CLAIM-1334","A governing metric allocates two powers"),
            ("CLAIM-1886","Maintenance is illegible to consumption-based allocation (Proposed)")]:
            sources[code]=source("SRC-VERIFICATION-"+code,"Pinned Nucleation: "+title,NUC+code+".md")
        context=t.create(code=new("UNDERTAKING-VERIFICATION"),type_id=oid("UNDERTAKING"),
            properties={oid("description"):"Maintain, exercise and investigate verification capabilities for Substrate, including CI, independent evaluation and artifact delivery."})
        # Explicit project requirement applicability, not a new global
        # compatibility promise or an assertion of fulfillment.
        t.relate(oid("REQ-024"),oid("applies-in-context"),context)
        requirements=[]
        for code,title,body,criteria,grounds in [
            ("REQ-044","Protect verification capabilities independently of observed utilization",
             "Retain a justified capacity to detect consequential faults even during quiet periods. Distinguish a capability from its implementing tests, current exercise schedule and the commitments it protects. Absence of observed failures, high cost or missing rationale alone does not authorize retirement.",
             ["For a candidate reduction identify protected behavior, relevant contexts, rare consequential faults, independence and recovery implications; establish an adequate replacement, obsolete purpose, or explicitly reviewed residual risk before retirement."],
             ["CLAIM-577","CLAIM-878","CLAIM-921"]),
            ("REQ-045","Retain consequential evidence of verification contribution",
             "Record proportionate evidence of realized detection, challenged inherited expectations, known-defect reproduction, deliberate controls, independence, contextual coverage, redundancy and limitations. Distinguish not observed from not exercised or not supported. Preserve revision-specific evidence without turning every passing run into a manually authored observation.",
             ["Pilot records identify the exact mechanism, version, stimulus, observable response, evidence locator, protected behavior and scope; preserve inconclusive and adverse results as well as successful detections."],
             ["CLAIM-1670","CLAIM-1886"]),
            ("REQ-046","Bound the authority of test usefulness measurements",
             "Use measurements to support inquiry and reviewed decisions, not automatic deletion, compulsory proof of productivity, or a single scalar usefulness ranking. Retain independent standing of protected requirements and distinguish actual test failure from implementation defect, obsolete expectation and infrastructure error.",
             ["A review signal cannot itself alter a test or governing commitment; a documented decision addresses preservation, alternatives, uncertainty and owner authority."],
             ["CLAIM-1334","CLAIM-878"]),
            ("REQ-047","Account for verification lifecycle costs and alternatives",
             "Compare execution and maintenance cost, replacement effort, failure detection latency, isolation, restoration feasibility and independent verification. Prefer reducing unnecessary work while preserving capability; distinguish routine regression, delivery and experiment cadence. No claim that every current test must be retained.",
             ["Compare at least one bounded alternative against an explicitly stated protective scope with reproducible controls and costs; retain negative results and distinguish modeled from measured improvements."],
             ["CLAIM-921","CLAIM-1886"])]:
            req=material(code,title,body,"REQUIREMENT",standing=oid("Active"),
                properties={oid("acceptance-criteria"):criteria})
            t.relate(req,oid("applies-in-context"),context)
            t.relate(req,oid("origin"),owner)
            for g in grounds: t.relate(req,oid("origin"),sources[g])
            t.relate(req,oid("motivated-by-goal"),oid("GOAL-005"))
            requirements.append(req)
        protocol=material("PROTOCOL-VERIFICATION-STEWARDSHIP","Prospective verification stewardship pilot",
            "Register for review before execution. Sample consequential verification incidents from normal development rather than demand retrospective justification for every test. Freeze mechanism revision, journal head, environment and comparison scope. Identify protected behavior and applicable commitment when established; explicitly mark unknown rationale. Classify observations as actual defect detection, challenged expectation, deliberate positive or negative control, independent oracle, distinct context, redundancy evidence, cost or unresolved. Retain exact evidence addresses, response and limitations. Existing ordinary observations and sources suffice for the first pilot; do not assert semantic test-to-requirement coverage from a name or passing result. Compare candidate replacements on specified fault classes, independence, isolation and contextual coverage. Test absence of relevant faults as well as their presence. Separate observation from assessment and owner-authorized retirement. Report missing, unexercised and inconclusive evidence without imputing zero value. No automated culling, no test deletions, no compulsory scoring, no claim of capability equivalence outside the tested domain. Review exact protocol revision before conducting the prospective pilot.",
            "PROTOCOL")
        t.relate(protocol,oid("procedure-for"),context)
        for req in requirements: t.relate(protocol,oid("addresses-requirement"),req)
        def obs(code,title,body,refs):
            ob=material(code,title,body,"OBSERVATION",standing=oid("Active"))
            for s in refs: t.relate(ob,oid("evidence"),s)
            return ob
        failed=source("SRC-CI-REBALANCE-RESULT","Rebalanced regression run before runtime consolidation",BASE+"actions/runs/49140385481")
        matched=source("SRC-CI-MATCHED-RUNTIME","Counterbalanced six-replay comparison per interpreter",BASE+"actions/runs/49142078413")
        consolidated=source("SRC-CI-CONSOLIDATED-RESULT","Consolidated regression run on Python 3.11",BASE+"actions/runs/49146884342")
        obs("OBS-070","Timing replay prediction failed to establish CI improvement",
            "A scheduling replay using 233 measured test costs predicted 26.6 percent less critical shard execution; the new run instead took 339 seconds versus 318 seconds on baseline. The slowest Python 3.11 execution step was 258 seconds in both; aggregate recorded test execution increased from 751.190 to 864.395 seconds. This is a negative empirical result, not proof rebalancing cannot help. Separate runner allocations and workload costs confound causal attribution.",[failed,oid("SRC-CI-MAIN-TIMINGS")])
        obs("OBS-071","Matched cold replay favours Python 3.11 on the tested runner",
            "Six counterbalanced cold replays per version on one AMD EPYC 9V45 runner, SQLite 3.46.1, exact journal head 118 and digest f23fcd65eb631508d75190d6327b2df22956310ed74f9bd9585324004d7e3439: Python 3.11.18 median 7.151 s (6.974–7.257), 3.12.16 median 8.006 s (7.879–8.254), 3.13.18 median 8.082 s (7.850–8.204). Ranges do not overlap; runner allocation does not explain within-run difference. Not a general language benchmark or evidence of full dependency compatibility. Owner proposes concentrating experimental support on one empirically selected runtime; PR 165 selects 3.11 provisionally.",[matched,owner])
        obs("OBS-072","Consolidated CI preserves exercised correctness checks with reduced routine work",
            "PR 165 head 45fea0f0dda117052ce0be93e8d6d231b8463e42 completed comprehensive regression in 295 seconds, human publication in 22, columnar in 119 and Luria parity in 32. Four standalone shards replace twelve, human delivery no longer duplicates standalone tests, columnar benchmarks move to explicit dispatch, optional dependency tests remain. This is one measured run, not a causal estimate or evidence all verification needs are satisfied. Required-check protection inspection denied by GitHub integration.",[consolidated,owner])
        # Reuse the general contextual and procedure query definitions.
        b=t.bind(oid("QUERY-CONTEXT-REQUIREMENTS"),{"r":oid("REQUIREMENT"),"p":oid("applies-in-context"),"context":context},
            code=new("VERIFICATION-CONTEXT-REQUIREMENTS"),properties={oid("description"):"Explicit requirement applicability to verification; includes existing REQ-024 and the bounded stewardship requirements."})
        v=t.view([Segment.query(b)],code=new("VIEW-VERIFICATION-REQUIREMENTS"),properties={oid("description"):"Live contextual requirement selection, not fulfillment."})
        p=t.view([Segment.follow(protocol)],code=new("VIEW-VERIFICATION-PROTOCOL"),properties={oid("description"):"Registered prospective pilot procedure, not execution."})
        pub=t.create(code=new("PUB-VERIFICATION-STEWARDSHIP"),type_id=oid("PUBLICATION-SPECIFICATION"),properties={oid("publication-definition"):{
            "version":2,"scope":"views","purpose":"Review verification stewardship requirements and bounded prospective pilot",
            "sections":[{"title":"Contextual requirements","view":v},{"title":"Registered procedure","view":p}],
            "renderers":["view-text-v1","view-html-v1"],"defaults":["view-text-v1"]}})
        j.append(t)
        assert not r.findings() and not r.obligations()
        assert set(r.query_result(b)["members"])==set(requirements)|{oid("REQ-024")}
        assert "Prospective verification stewardship pilot" in select(r,pub).text
        # Review only the enumerated new observations. This acknowledges
        # evidence availability, not the experimental protocol or its success.
        info=inspect(r,oid("DOC-HANDOFF"))
        assert info.status=="stale"
        assert {c["code"] for c in info.changes}=={f"OBS-{n:03}" for n in range(67,73)}
        assert all(c["before"] is None and c["after"]==1 for c in info.changes)
        assert all(c["status"]=="fresh" for c in info.children) and not info.blockers
        review_document(j,oid("DOC-HANDOFF"),actor="ChatGPT",reason="Scoped review of six new observations: metadata capability, actionable handoff error, original CI timings, failed scheduling prediction, matched replay and consolidated run. Not acceptance, execution or retirement authorization.",expected_head=122)
        assert inspect(r,oid("DOC-HANDOFF")).status=="fresh"
    for n in (122,123):
        print(f"VERIFICATION_ENTRY_{n}="+json.dumps((root/f"{n:06}.json").read_text()),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    prepare(p.parse_args().journal)
