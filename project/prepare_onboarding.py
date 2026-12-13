"""Prepare native onboarding commitments and protocol, not an execution."""
import argparse
import json
from pathlib import Path
from luria_substrate import Placement, Segment
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.publication_profiles import select
from luria_substrate.publication import verify_bundle
from project.publication import publish


def prepare(root, expected_head):
    with Journal(root,validate=check) as j:
        r=j.record
        assert r.head==expected_head
        def oid(code):
            return resolve(r,code)
        t=r.transaction(actor="ChatGPT",reason="Owner directs native onboarding commitments, protocol registration and observations before participant execution (#163)")
        def source(code,title,url):
            return t.create(code=code,type_id=oid("SOURCE"),properties={
                oid("source-title"):title,oid("source-locator"):url})
        owner=source("SRC-ONBOARDING-PROTOCOL-REVIEW","Owner collaboration review; native onboarding procedure and distinction of commitments from decisions; implementation review #163","https://github.com/dmarx/luria-substrate/pull/163")
        survey=source("SRC-ONBOARDING-SURVEY","Exact inventory comparison in initial onboarding survey","https://github.com/dmarx/luria-substrate/actions/runs/49132239225")
        failure=source("SRC-ONBOARDING-CODE-COLLISION","Stewardship preview rejected occupied OBS-058","https://github.com/dmarx/luria-substrate/actions/runs/49093976523")
        corrected=source("SRC-ONBOARDING-CORRECTED-PREVIEW","Corrected stewardship preview, not adopted","https://github.com/dmarx/luria-substrate/actions/runs/49130995568")
        upstream=source("SRC-ONBOARDING-NUCLEATION-ADRS","Pinned Nucleation decision directory","https://github.com/dmarx/nucleation/tree/8c02008f6044ffd7e10cb9337726b4428e4ce72a/record/decisions.d")
        # Explicit ontology assertions are not a hard-coded consumer domain.
        for kind in ("PRINCIPLE","GUIDELINE"):
            t.relate(oid(kind),oid("conceptual-subtype-of"),oid("COMMITMENT"))
        def body(code,title,text,kind,**kwargs):
            assert r.resolve(code) is None,code
            text="\n## "+title+"\n\n"+text+"\n"
            f=t.fragment(text,authors=["ChatGPT"])
            return t.composition([Placement.slice(f,0,len(text))],code=code,type_id=oid(kind),**kwargs)
        def observation(code,title,text,refs):
            ob=body(code,title,text,"OBSERVATION",standing=oid("Active"))
            for s in refs:
                t.relate(ob,oid("evidence"),s)
            return ob
        observation("OBS-062","Reading governing publications did not establish operational familiarity",
            "The collaborator reported reading the contributor and style publications but rediscovered stewardship already explicit in DP-013@4, recommended overlapping principles before an overlap audit, and incorrectly named GL-007/008 instead of GL-013/014. The attempted stewardship append used occupied OBS-058 and was rejected before authoritative mutation; the corrected preview passed but was held. These are observed failures of application and reference accuracy in one trajectory. They do not establish that GL-001 is inadequate, that the onboarding process caused the failures, or that the revised procedure prevents them. The conversation is reported by its participant; the collision and correction have independently inspectable runtime evidence.",
            [owner,failure,corrected])
        observation("OBS-063","The first onboarding inventory duplicated ontology classification in code",
            "The initial #163 survey explicitly enumerated five types and compared its output to a raw revision scan using those same types. The run passed membership equality within that declared domain; it did not establish completeness relative to a dynamically extended commitment hierarchy, comprehension or relevance. The existing QUERY-COMMITMENTS traverses conceptual-subtype-of from COMMITMENT; only GOAL and REQUIREMENT were linked before this contribution. Owner directed reuse of this query and classification of PRINCIPLE and GUIDELINE. Remove the duplicate consumer inventory rather than retain parallel classification policy.",
            [owner,survey])
        observation("OBS-064","Active decisions need not be enduring commitments",
            "Pinned Nucleation has 196 ADR files (excluding directory stub and template). Active ADR-002 and ADR-049 express continuing rules; ADR-070 documents a terminology split, ADR-146 a particular atlas reorganization, and ADR-176 a dialectic implementation change. The examples mix historical dispositions and ongoing obligations. Owner endorsed classifying principles and guidelines but raised concern about blanket decision classification. Keep DECISION outside the commitment hierarchy; retrieve applicable decisions in task-specific work, and investigate independently addressable enduring obligations where needed. This is a sampled comparison, not an exhaustive audit or a claim that decisions have no governing authority.",
            [owner,upstream])
        # GL-018: the old generic commitment-reference predicate is retired.
        # These distinct relations express applicability and procedural purpose,
        # not semantic dependence or evidence of fulfillment.
        desc=oid("description")
        context_type=t.define_type(code="UNDERTAKING",properties={desc:"An addressable activity or enterprise serving as a context of applicability. Not a commitment or protocol."})
        project_context=t.create(code="UNDERTAKING-SUBSTRATE",type_id=context_type)
        context=t.create(code="UNDERTAKING-ONBOARDING",type_id=context_type)
        applies=t.define_predicate(code="applies-in-context",properties={desc:"Authored applicability of a commitment to an addressable context. No automatic inheritance, exclusive partition, universal default or satisfaction inference."})
        # Seed only the explicit overarching goals; other legacy applicability
        # remains to be reviewed, rather than silently assumed global.
        t.relate(oid("GOAL-005"),applies,project_context)
        addresses=t.define_predicate(code="addresses-requirement",source_types=[oid("PROTOCOL")],target_types=[oid("REQUIREMENT")],properties={desc:"A procedure is intended to address a requirement; not evidence that it satisfies it."})
        implements=t.define_predicate(code="procedure-for",source_types=[oid("PROTOCOL")],target_types=[context_type],properties={desc:"A protocol is a procedure for an undertaking, not its identity."})
        nuc=source("SRC-CONTEXTUAL-OBLIGATION","Nucleation TERM-060@4: context-indexed obligations","https://github.com/dmarx/nucleation/blob/8c02008f6044ffd7e10cb9337726b4428e4ce72a/record/terms.d/TERM-060.md")
        inquiry=source("SRC-INQUIRY-SPECIFICATION","Nucleation CLAIM-470@10: inquiry as specification","https://github.com/dmarx/nucleation/blob/8c02008f6044ffd7e10cb9337726b4428e4ce72a/record/claims.d/CLAIM-470.md")
        observation("OBS-065","Onboarding exposes contextual applicability of commitments",
            "The original requirement scheme largely left project applicability implicit. The onboarding requirements instead concern a particular undertaking or protocol, while their motivating goal remains project-wide. Applicability is distinct from motivation, procedure and fulfillment. TERM-060@4 explicitly admits context-indexed obligations; CLAIM-470@10 relates inquiry to revisable specification. These motivate the local representation, not a general formal contextuality result. Missing scope remains unclassified, not universal. No broad migration, inheritance or automatic compatibility judgment.",
            [owner,nuc,inquiry])
        observation("OBS-066","Retired predicate rejected during onboarding registration",
            "The initial native preview reused the historical commitment-reference predicate despite its retirement in transaction 85. Run 49135338951 rejected the append with retired-predicate findings. GL-018 requires live vocabulary inspection; use a distinct addresses-requirement relation for procedural intent rather than resurrect generic reference or counterfeit dependency. This records the preparation error, not a failure of native validation.",
            [source("SRC-ONBOARDING-RETIRED-PREDICATE","Rejected onboarding preview","https://github.com/dmarx/luria-substrate/actions/runs/49135338951")])
        requirements=[]
        for code,title,description,criteria in [
            ("REQ-040","Establish broad familiarity with the governing portfolio",
             "Onboarding should establish faithful working understanding of current commitments before task-specific filtering. Invite clarification without silently changing governance.",
             ["Candidate restates the overarching governing portfolio and explains contextual organization in their own words against a pinned record; explicitly flag legacy scope uncertainty, including relationships, priorities, tensions and consequential distinctions.","Reviewer independently checks revision-addressed coverage, material omissions, misunderstandings and standing; candidate records corrections and unresolved disagreements."]),
            ("REQ-041","Demonstrate task-specific application of commitments",
             "Onboarding should establish whether a collaborator can discover applicable commitments and decisions and use them in concrete work, rather than merely recall titles.",
             ["Audit the latest merged PR as of the declared snapshot without supplying a preselected list of applicable commitments or decisions.","Independently compare identified obligations and compliance claims against actual changes, evidence and scope; distinguish respected, violated, unresolved and not applicable."]),
            ("REQ-042","Integrate consequential findings across delegation",
             "Onboarding should make the candidate's developing understanding available for collaboration, including substantive findings from delegated work.",
             ["Candidate communicates concise rationale summaries, consequential findings, evidence addresses, alternatives, uncertainties and changed plans during the exercises.","Delegated results include grounds and limitations; candidate integrates those findings into their own account rather than forwarding conclusions alone. No private reasoning trace is required."]),
            ("REQ-043","Keep onboarding procedure reviewable before execution",
             "Register the experimental procedure and motivating commitments natively before conducting onboarding exercises. Separate protocol, execution, observations and governing adoption.",
             ["Publish the registered protocol and motivating requirements from the native record; review the exact protocol revision before execution.","Record subsequent execution against that revision, deviations and limitations; do not infer general competence or protocol superiority from structural checks or a single exercise."])]:
            req=body(code,title,description,"REQUIREMENT",standing=oid("Active"),
                properties={oid("acceptance-criteria"):criteria})
            t.relate(req,oid("origin"),owner)
            t.relate(req,oid("motivated-by-goal"),oid("GOAL-005"))
            requirements.append(req)
            if code!="REQ-043":
                t.relate(req,applies,context)
        protocol=body("PROTOCOL-ONBOARDING","Experimental onboarding procedure",
            "Registered procedure for review, not an execution result or a mandatory certification gate. Freeze journal head, Git commit, latest merged PR and protocol revision before the exercise. Preserve authoritative bytes. Read contributor and style publications. Use QUERY-COMMITMENTS and PUB-COMMITMENTS for the dynamic inventory. Use UNDERTAKING-SUBSTRATE as the overarching project context. Review explicitly project-scoped commitments and the unscoped legacy portfolio as distinct survey domains; do not treat unscoped as universally applicable. Identify local obligations separately. Distinguish Active from Proposed/Deferred and other non-governing material. Decisions remain authoritative where applicable but are not all commitments. Do not filter by task relevance before the restatement. Reviewer prepares independent source-based coverage and interpretation checks without giving expected answers to the candidate. Review and approve the exact protocol revision before starting any participant exercise.",
            "PROTOCOL")
        t.relate(protocol,implements,context)
        t.relate(requirements[3],applies,protocol)
        steps=[
            ("PROTOCOL-ONBOARDING-RESTATE","Exercise A — general restatement",
             "Invite the candidate to explain current governing commitments in their own words, coherently accounting for the overarching portfolio with revision addresses, explicitly flagging unresolved legacy scope and explaining the organization of local commitments. Explain relationships, tensions and practical implications; distinguish standing from fulfillment. Reviewer compares against independently retrieved source entries, records omissions, incorrect interpretations, potential clarifications and disagreements. Candidate corrects misunderstandings before proceeding; clarification proposals remain separate from authoritative changes. Investigate enduring obligations expressed only in decisions as potential clarification opportunities, not automatic extractions.",
             [0,2]),
            ("PROTOCOL-ONBOARDING-QA","Exercise B — motivating QA task",
             "After review of Exercise A, ask the candidate to audit the latest merged PR at the frozen snapshot. Do not supply a preselected list of applicable commitments or decisions. Candidate discovers applicable obligations and historical decisions, inspects changes, native entries, tests, CI and limitations, and gives evidence-addressed judgments of respected, violated, unresolved or not applicable. Reviewer independently identifies omitted obligations and checks claims; green CI is not proof of compliance. Preserve disagreements and uncertainty.",
             [1,2]),
            ("PROTOCOL-ONBOARDING-REFLECT","Reflection and execution accounting",
             "Throughout, communicate concise plans, evidence, alternatives, uncertainty, delegated findings and changes of direction. At completion, record outputs, reviewer findings, deviations, effort and clarification opportunities against the exact registered protocol revision. Separate observations from adoption or fulfillment. A single exercise is not a controlled comparison; prior involvement in the audited PR is a bias. A later matched-budget comparison may investigate successor capability; it is outside this registration.",
             [0,1,2,3])]
        procedures=[]
        for code,title,text,indices in steps:
            step=body(code,title,text,"PROTOCOL")
            procedures.append(step)
            for i in indices:
                t.relate(step,addresses,requirements[i])
        for req in requirements:
            t.relate(protocol,addresses,req)
        # Parameterized native requirement selection, no identity list.
        q=t.define_expression_query(version=3,kind="composition",types=["r"],
            parameters={"r":"type","p":"predicate","protocol":"identity"},
            where=["incoming","p",["identity","protocol"]],order="code",
            code="QUERY-PROCEDURE-REQUIREMENTS")
        bound=t.bind(q,{"r":oid("REQUIREMENT"),"p":addresses,"protocol":protocol},code="ONBOARDING-PROCEDURE-REQUIREMENTS")
        rv=t.view([Segment.query(bound)],code="VIEW-ONBOARDING-REQUIREMENTS")
        aq=t.define_expression_query(version=3,kind="composition",types=["r"],
            parameters={"r":"type","p":"predicate","context":"identity"},
            where=["outgoing","p",["identity","context"]],order="code",code="QUERY-CONTEXT-REQUIREMENTS")
        ab=t.bind(aq,{"r":oid("REQUIREMENT"),"p":applies,"context":context},code="ONBOARDING-CONTEXT-REQUIREMENTS")
        av=t.view([Segment.query(ab)],code="VIEW-ONBOARDING-CONTEXT")
        pb=t.bind(aq,{"r":oid("REQUIREMENT"),"p":applies,"context":protocol},code="ONBOARDING-PROTOCOL-REQUIREMENTS")
        pvscope=t.view([Segment.query(pb)],code="VIEW-ONBOARDING-PROTOCOL-SCOPE")
        # Same dynamic conceptual domain as QUERY-COMMITMENTS, with
        # applicability as a separate filter. No subtype enumeration.
        cq=t.define_expression_query(version=5,kind="composition",
            types=[["reachable","root","sub","incoming","transitive"]],
            parameters={"root":"type","sub":"predicate","p":"predicate","context":"identity"},
            where=["outgoing","p",["identity","context"]],order="code",
            code="QUERY-CONTEXT-COMMITMENTS")
        cb=t.bind(cq,{"root":oid("COMMITMENT"),"sub":oid("conceptual-subtype-of"),
            "p":applies,"context":project_context},code="SUBSTRATE-CONTEXT-COMMITMENTS")
        project_view=t.view([Segment.query(cb)],code="VIEW-SUBSTRATE-CONTEXT")
        uq=t.define_expression_query(version=5,kind="composition",
            types=[["reachable","root","sub","incoming","transitive"]],
            parameters={"root":"type","sub":"predicate","p":"predicate"},
            where=["not",["outgoing","p",["all"]]],order="code",
            code="QUERY-UNSCOPED-COMMITMENTS")
        ub=t.bind(uq,{"root":oid("COMMITMENT"),"sub":oid("conceptual-subtype-of"),
            "p":applies},code="UNSCOPED-COMMITMENTS")
        unscoped_view=t.view([Segment.query(ub)],code="VIEW-UNSCOPED-COMMITMENTS")
        pv=t.view([Segment.follow(x) for x in [protocol,*procedures]],code="VIEW-ONBOARDING-PROTOCOL")
        cv=t.view([Segment.query(oid("QUERY-COMMITMENTS"))],code="VIEW-ONBOARDING-COMMITMENTS")
        t.create(code="PUB-ONBOARDING",type_id=oid("PUBLICATION-SPECIFICATION"),
            properties={oid("publication-definition"):{
                "version":2,"scope":"views","purpose":"Review onboarding requirements and experimental procedure before execution",
                "sections":[{"title":"Requirements addressed by the protocol","view":rv},
                            {"title":"Onboarding undertaking applicability","view":av},
                            {"title":"Protocol-specific applicability","view":pvscope},
                            {"title":"Experimental procedure","view":pv},
                            {"title":"Explicitly project-scoped commitments","view":project_view},
                            {"title":"Unscoped commitments (applicability not established)","view":unscoped_view},
                            {"title":"Current commitment portfolio (standing remains independent)","view":cv}],
                "renderers":["view-text-v1","view-html-v1"],"defaults":["view-text-v1"]}})
        j.append(t)
        verify(r)


def verify(r):
    def oid(code):
        return resolve(r,code)
    raw={i:r.revision(i) for i,_ in r.facts("identity")}
    live={i:v for i,v in raw.items() if not v.data["withdrawn"]}
    root=oid("COMMITMENT")
    pred=oid("conceptual-subtype-of")
    domain={root}
    while True:
        extra={v.data["relation"][0] for v in live.values()
               if v.kind=="relation" and v.data["relation"][1]==pred
               and v.data["relation"][2] in domain and v.data["relation"][0] in live
               and live[v.data["relation"][0]].kind=="type"}
        if extra<=domain:
            break
        domain.update(extra)
    assert oid("DECISION") not in domain
    expected={i for i,v in live.items() if v.data["type_id"] in domain and v.kind=="composition"}
    result=r.query_result(oid("QUERY-COMMITMENTS"))
    assert set(result["members"])==expected
    assert len(result["members"])==len(expected)
    assert oid("DP-013") in expected and oid("GL-001") in expected
    assert oid("ADR-001") not in expected
    for code in ("REQ-040","REQ-041","REQ-042","REQ-043"):
        assert oid(code) in expected
    print("ONBOARDING_DOMAIN",len(expected),sorted(live[i].data["code"] for i in domain),flush=True)
    s=select(r,oid("PUB-ONBOARDING"))
    for code in ("PROTOCOL-ONBOARDING","PROTOCOL-ONBOARDING-RESTATE","PROTOCOL-ONBOARDING-QA","PROTOCOL-ONBOARDING-REFLECT"):
        assert r.realize(oid(code)).text.strip() in s.text
        assert r.lookup("outgoing",(oid(code),oid("addresses-requirement")))
    for binding,pred,context,direction in [
        ("ONBOARDING-PROCEDURE-REQUIREMENTS","addresses-requirement","PROTOCOL-ONBOARDING","incoming"),
        ("ONBOARDING-CONTEXT-REQUIREMENTS","applies-in-context","UNDERTAKING-ONBOARDING","outgoing"),
        ("ONBOARDING-PROTOCOL-REQUIREMENTS","applies-in-context","PROTOCOL-ONBOARDING","outgoing")]:
        p,c=oid(pred),oid(context)
        wanted=set()
        for v in live.values():
            if v.kind!="relation": continue
            a,e,b=v.data["relation"]
            if e!=p: continue
            candidate=b if direction=="incoming" and a==c else a if direction=="outgoing" and b==c else None
            if candidate in live and live[candidate].data["type_id"]==oid("REQUIREMENT"):
                wanted.add(candidate)
        assert set(r.query_result(oid(binding))["members"])==wanted
        assert wanted
        print("CONTEXT_SELECTION",binding,sorted(live[i].data["code"] for i in wanted),flush=True)
    scope_edges=[v.data["relation"] for v in live.values()
                 if v.kind=="relation" and v.data["relation"][1]==oid("applies-in-context")]
    project_expected={a for a,p,b in scope_edges if b==oid("UNDERTAKING-SUBSTRATE")} & expected
    unscoped_expected=expected-{a for a,p,b in scope_edges}
    assert set(r.query_result(oid("SUBSTRATE-CONTEXT-COMMITMENTS"))["members"])==project_expected
    assert set(r.query_result(oid("UNSCOPED-COMMITMENTS"))["members"])==unscoped_expected
    assert oid("GOAL-005") in project_expected
    assert oid("REQ-040") not in project_expected|unscoped_expected
    print("PROJECT_SCOPE",len(project_expected),"UNSCOPED",len(unscoped_expected),flush=True)
    assert not r.findings() and not r.obligations()
    return s.metadata


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--expected-head",type=int,required=True)
    p.add_argument("--config",type=Path,required=True)
    a=p.parse_args()
    prepare(a.journal,a.expected_head)
    with Journal(a.journal,validate=check) as j:
        metadata=verify(j.record)
    publish(a.journal,"PUB-RECORD",formats=["html"],destination=a.output,config=a.config)
    m=verify_bundle(a.output)
    assert m["configured_views"]["onboarding.html"]==metadata
    print("ONBOARDING_ENTRY="+json.dumps((a.journal/f"{a.expected_head+1:06}.json").read_text()),flush=True)

if __name__=="__main__":
    main()
