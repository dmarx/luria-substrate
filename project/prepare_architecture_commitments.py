"""File the owner-reviewed architectural commitment additions at native head 127.

Use the native API, preserve old material and criteria, and do not infer satisfaction.
The two discussion candidates remain Proposed pending their own adoption decisions.
"""
import argparse
import base64
import json
from pathlib import Path

from luria_substrate import Placement
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve

BASE = "9ec678caaf147fa4e20f800e3269ad236cb091f9"
REPO = "https://github.com/dmarx/luria-substrate"

def prepare(root, review_pr):
    with Journal(root, validate=check) as j:
        r = j.record
        assert r.head == 127, "Rebase the semantic contribution on the actual journal head"
        def oid(code):
            v = r.get(resolve(r, code))
            assert not v.data["withdrawn"], code
            return v.id
        active, proposed = oid("Active"), oid("Proposed")
        context = oid("UNDERTAKING-SUBSTRATE")
        criteria, condition = oid("acceptance-criteria"), oid("promotion-condition")
        origin, applies = oid("origin"), oid("applies-in-context")
        motivation, operationalizes = oid("motivated-by-goal"), oid("operationalizes")
        evidence, depends = oid("evidence"), oid("depends-on")
        old = {c: r.get(oid(c)) for c in ("REQ-019", "REQ-035")}
        prior_text = {c: r.realize(v.id).text for c,v in old.items()}
        assert all(v.number == 1 and v.data["standing"] == active for v in old.values())
        before = set(r.query_result(oid("QUERY-COMMITMENTS"))["members"])
        t = r.transaction(actor="ChatGPT", reason="Owner approves filing architecture commitment review: four active additions, two active requirement extensions and two provisional discussion candidates; no satisfaction assessment")
        def source(code,title,locator):
            assert r.resolve(code) is None, code
            return t.create(code=code,type_id=oid("SOURCE"),properties={
                oid("source-title"):title,oid("source-locator"):locator})
        review = source("SRC-ARCHITECTURE-COMMITMENT-REVIEW",
            "Participant report of owner approval to submit the architectural commitment additions; PR is implementation and review trace, not a transcript of the conversation or a satisfaction assessment.",
            f"{REPO}/pull/{review_pr}")
        arch = source("SRC-ARCHITECTURE-COMMITMENT-BASE",
            "Pinned system architecture and implemented contract boundaries reviewed at native head 127",
            f"{REPO}/blob/{BASE}/docs/architecture.md")
        native = source("SRC-ARCHITECTURE-READ-CONTRACT",
            "Pinned native record transaction and snapshot contract",
            f"{REPO}/blob/{BASE}/docs/native-record.md")
        bench = source("SRC-ARCHITECTURE-READ-BENCHMARK",
            "Pinned bounded native Nucleation benchmark, including concurrent-reader observations; not general satisfaction evidence",
            f"{REPO}/blob/{BASE}/reports/native-nucleation-benchmark.md")
        exchange = source("SRC-ARCHITECTURE-AUTHORITY-BOUNDARIES",
            "Pinned semantic interchange trust and authority boundaries",
            f"{REPO}/blob/{BASE}/docs/semantic-interchange.md")
        kernel = source("SRC-ARCHITECTURE-EVALUATOR-CONTRACT",
            "Pinned kernel operator compatibility contract and limitations",
            f"{REPO}/blob/{BASE}/README.md#architecture-and-correctness-contract")
        publication = source("SRC-ARCHITECTURE-PUBLICATION-CONTRACT",
            "Pinned purpose-specific publication selection, budgets and verification contract",
            f"{REPO}/blob/{BASE}/docs/documentation-publication.md")
        dogfood = source("SRC-ARCHITECTURE-DOGFOOD-ADR",
            "ADR-001@1, native dogfooding decision, viewed in pinned publication context; this source points to the authoritative journal bootstrap",
            f"{REPO}/blob/{BASE}/record/transactions/000001.json")
        new = {}
        def body(code,title,material,kind,standing=active,acceptance=None,promotion=None,sources=()):
            assert r.resolve(code) is None, code
            props={}
            if acceptance is not None: props[criteria]=acceptance
            if promotion is not None: props[condition]=promotion
            text="\n## "+title+"\n\n"+material.strip()+"\n"
            f=t.fragment(text,authors=["ChatGPT"])
            entry=t.composition([Placement.slice(f,0,len(text))],code=code,type_id=oid(kind),
                                standing=standing,properties=props)
            new[code]=entry
            for s in (review,*sources): t.relate(entry,origin,s)
            t.relate(entry,applies,context)
            return entry
        a=body("REQ-048","Make consequential computational maintenance inspectable",
            """Provide proportionate means of inspecting why maintained computations were evaluated, invalidated, blocked or left unchanged. Expose relevant computational dependencies, partition changes, contributing inputs and propagation behavior without conflating operational dependence with semantic support or epistemic justification.

Diagnostic mechanisms must preserve the semantics of the computation being observed. Make their limitations, resource costs and completeness boundaries explicit. This is motivated by DP-010, DP-013, REQ-036 and the scoped maintenance diagnostics recorded in OBS-032@1; existing traces are not a satisfaction judgment.""",
            "REQUIREMENT",acceptance=[
                "Representative diagnostics distinguish empty-read invalidation, unchanged output, changed support, partition retirement and candidate veto, with independently specified expected behavior.",
                "Diagnostic activation does not alter committed semantic results, including under rollback; compare complete results against an uninstrumented or fresh execution.",
                "Diagnostic scope, resource costs and incomplete or truncated traces are explicitly distinguishable from complete traces."],sources=[arch,kernel])
        b=body("REQ-049","Preserve coherent knowledge across dependent reads",
            """Provide explicit means for consumers to inspect multiple dependent aspects of the record against a coherent committed state. Distinguish current reads, snapshot-scoped reads, revision-pinned reads and reconstructed historical reads. Do not silently represent results assembled from incompatible states as a coherent realization of the record.

Expose consistency boundaries of native queries, search, material realization and external integrations. This complements REQ-006, REQ-009 and REQ-019; a write-atomic system does not by itself guarantee coherence of multi-operation reads.""",
            "REQUIREMENT",acceptance=[
                "During concurrent mutation, a snapshot-scoped reader retains consistent object revisions, query results, realized text, source correspondence and search results against the same committed state.",
                "After releasing the snapshot, a reader can observe the new committed state; verify old and new results with independent expected results.",
                "Unsupported historical queries or integration consistency guarantees are explicitly unavailable rather than silently substituting current results."],sources=[native,bench,arch])
        for entry,principles in ((a,("DP-010","DP-013")),(b,("DP-002","DP-011"))):
            t.relate(entry,motivation,oid("GOAL-005"))
            for c in principles: t.relate(entry,operationalizes,oid(c))
        dp=body("DP-016","Capability does not confer authority",
            """Distinguish what a mechanism can perform, what it can validate, and what its caller is authorized to undertake.

Make trust assumptions and authority boundaries explicit. Do not mistake structural validity, successful execution, recorded attribution, integrity checks or restricted semantic selection for authentication, authorization or warranted adoption.

Where a consumer requires an authority boundary that the substrate does not supply, expose that limitation and require an appropriate external mechanism before relying upon it. This is not a commitment to implement an identity provider, untrusted-agent execution environment or the broader Proposed REQ-017.""",
            "PRINCIPLE",sources=[native,exchange,arch])
        for c in ("DP-006","DP-007","ADR-004"): t.relate(dp,depends,oid(c))
        gl=body("GL-020","Subject the substrate to its own intended conditions of use",
            """Use the substrate's native capabilities to support the project's own consequential knowledge, collaboration, review and development wherever those capabilities are adequate.

Treat friction, workarounds, failures and unmet needs encountered through this use as evidence for inquiry into the design. Do not counterfeit successful dogfooding by moving unresolved obligations outside the system or by assuming internal use establishes adequacy for other consumers.

Preserve explicit external alternatives and independent verification where needed. This recovers the continuing methodological obligation of ADR-001 without replacing that decision or classifying all decisions as commitments.""",
            "GUIDELINE",sources=[dogfood,arch])
        t.relate(gl,depends,oid("ADR-001"))
        for c in ("DP-001","DP-013","DP-015"): t.relate(gl,operationalizes,oid(c))
        dp2=body("DP-017","Preserve distinctions without imposing unnecessary distinctions on consumers",
            """Preserve independently consequential differences in identity, provenance, lifecycle and semantic organization.

Where distinct representations support a common meaningful operation, provide a common affordance when doing so does not erase information relevant to that operation. Do not require consumers to reconstruct representation-specific machinery merely to perform an operation whose semantics are shared. Conversely, do not unify operations whose preconditions, consequences or meaning differ materially.

Establish the need for such abstractions through observed consumer behavior rather than speculative uniformity. DP-005, DP-011, DP-015, GL-015 and OBS-030@1 motivate the candidate; material reading is a concrete example, not evidence that every representation needs a common interface.""",
            "PRINCIPLE",standing=proposed,promotion="Owner reviews whether this supplies an independent design criterion beyond DP-005, DP-011 and DP-015, using a worked example that preserves meaningful distinctions and rejects counterfeit unification.",sources=[arch])
        t.relate(dp2,evidence,oid("OBS-030"))
        for c in ("DP-005","DP-011","DP-015"): t.relate(dp2,depends,oid(c))
        goal=body("GOAL-011","Preserve the capacity for inquiry through changes in its organization",
            """Enable sustained collaborative inquiry across changes in participants, objectives, conceptual distinctions, knowledge organization and computational realization.

Preserve the material, histories, grounds and relationships needed for successors to understand and reorganize existing knowledge without requiring its original organization or implementation to remain fixed.

Treat the ability to undertake informed reorganization as an important outcome of the substrate, distinct from mere persistence of stored knowledge. The candidate synthesizes GOAL-003, GOAL-005 and DP-011; its independent assessment boundary remains to be established.""",
            "GOAL",standing=proposed,promotion="Owner identifies an independent assessment or architectural consequence not already captured by GOAL-003, GOAL-005 and DP-011, then explicitly adopts or declines the goal.",sources=[arch])
        def extend(code,addition,checks,sources):
            v=old[code]
            text="\n"+addition.strip()+"\n"
            f=t.fragment(text,authors=["ChatGPT"])
            pieces=[Placement(*p) for p in v.data["text"]["pieces"]]
            props=dict(v.data["properties"])
            props[criteria]=[*props[criteria],*checks]
            t.revise_composition(v.id,[*pieces,Placement.slice(f,0,len(text))],properties=props)
            for s in (review,*sources): t.relate(v.id,origin,s)
            if context not in {target for _,_,target in r.lookup("outgoing",(v.id,applies))}:
                t.relate(v.id,applies,context)
        extend("REQ-035",
            """Maintain an explicit compatibility contract between persisted computational state and the executable semantics responsible for maintaining it, including evaluator plans beyond native query-language changes. Changes to consequential evaluator behavior must be accompanied by an appropriate compatibility disposition: verified equivalence, explicit version change and rebuild, or reviewed migration. Do not silently continue maintaining derived state under incompatible evaluator semantics.

OBS-034@1 motivates this extension: undeclared evaluator drift can leave mixed-generation results. The obligation does not prescribe code fingerprinting or a particular migration mechanism.""",
            ["Demonstrate detection or explicit prevention of continued maintenance under incompatible evaluator semantics, including a mixed-generation counterfeit caused by a partially affected update.",
             "For a reviewed compatibility disposition, verify resulting complete derived state against fresh evaluation and preserve authoritative history; state limitations of the evaluator-version contract."],
            [kernel,arch])
        extend("REQ-019",
            """Support purpose-specific, bounded realizations of knowledge while preserving the semantic obligations of the selected publication. Make selection scope, mandatory material, omissions and applicable resource budgets explicit. Do not silently satisfy a delivery constraint by removing required knowledge or presenting an incomplete realization as complete. If the declared publication contract cannot be satisfied, expose the blocking condition.

Distinguish semantic scope, resource bounds and access-control boundaries. Required governing context is determined by the applicable project publication contract, not a universal library inclusion policy. OBS-025@1 and OBS-054@1 motivate this extension; a currently correct member list alone does not establish selector semantics.""",
            ["Exercise oversized selections, unavailable required inputs, previously empty eligible domains acquiring members, and unsupported selector shapes; compare against independently specified scope and mandatory inclusion.",
             "Verify that delivery bounds fail explicitly rather than silently truncate required material; distinguish incomplete or blocked selection from a complete empty selection."],
            [publication,arch])
        j.append(t)
        assert not r.findings() and not r.obligations()
        after=set(r.query_result(oid("QUERY-COMMITMENTS"))["members"])
        assert after == before | set(new.values())
        for code,entry in new.items():
            v=r.get(entry)
            assert v.data["standing"] == (proposed if code in {"DP-017","GOAL-011"} else active)
            assert context in {target for _,_,target in r.lookup("outgoing",(entry,applies))}
            assert r.lookup("outgoing",(entry,origin))
        for code,v in old.items():
            current=r.get(v.id)
            assert current.number == v.number+1 and current.data["standing"] == active
            assert r.realize(v.id,v.number).text == prior_text[code]
            assert r.realize(v.id).text.startswith(prior_text[code])
            assert current.data["properties"][criteria][:len(v.data["properties"][criteria])] == v.data["properties"][criteria]
        print("ARCHITECTURE_COMMITMENTS",json.dumps(sorted(new)),flush=True)
        from luria_substrate.documentation import inspect_all
        print("DOCUMENT_REVIEW_STATES",json.dumps({v.code:v.status for v in inspect_all(r).values()}),flush=True)
    with Journal(root,validate=check) as j:
        assert j.record.head==128
        assert j.record.resolve("REQ-048") and j.record.resolve("GOAL-011")
    # The preview job transports the API-produced bytes, not hand-authored JSON.
    raw=(root/"000128.json").read_bytes()
    encoded=base64.b64encode(raw).decode("ascii")
    for i in range(0,len(encoded),2000):
        print("ARCH_TX_CHUNK",i//2000,encoded[i:i+2000],flush=True)
    print("ARCH_TX_COMPLETE",len(encoded),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    p.add_argument("--review-pr",type=int,required=True)
    args=p.parse_args()
    prepare(args.journal,args.review_pr)
