"""Second recovery pass: current adopted policy versus historical handoff."""
import json
import sys
from pathlib import Path

from luria_substrate import Placement
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect

BASE = "452d4c9e505ec6edffcddc7f987d1a2f2e401ab5"
ROOT = "https://github.com/dmarx/luria-substrate/blob/" + BASE + "/"

# Each recovered object has a distinct assessment boundary; do not turn
# every style guideline, implementation detail or issue into a requirement.
with Journal(Path(sys.argv[1]), validate=check) as j:
    r = j.record
    assert r.head == 101
    def oid(code):
        return resolve(r,code)
    def standing(code):
        v = r.get(oid(code))
        return r.get(v.data["standing"]).data["code"] if v.data["standing"] else "-"
    t = r.transaction(actor="ChatGPT", reason="Recover commitments from current adopted native choices; correct historical standing of conditional acceptance gates without adopting replacement scope")
    criteria = oid("acceptance-criteria")
    condition = oid("promotion-condition")
    origins = {}
    def source(key,title,locator):
        if key not in origins:
            assert r.resolve(key) is None
            origins[key] = t.create(code=key,type_id=oid("SOURCE"),
                properties={oid("source-title"):title,oid("source-locator"):locator})
        return origins[key]
    def anchor(code):
        v = r.get(oid(code))
        assert standing(code) == "Active", (code,standing(code))
        return source("SRC-AUDIT-"+code,
            f"Current adopted {code}@{v.number}, native identity {v.id}, transaction {v.commit}",
            ROOT+f"record/transactions/{v.commit:06}.json")
    def document(key,path,title):
        return source("SRC-AUDIT-"+key,title,ROOT+path)
    def connect(obj,anchors,extra=()):
        for src in dict.fromkeys([*(anchor(c) for c in anchors),*extra]):
            t.relate(obj,oid("origin"),src)
    def material(title,body,anchors):
        labels = ", ".join(f"{code}@{r.get(oid(code)).number}" for code in anchors)
        text = f"\n## {title}\n\n{body}\n\nRecovered from adopted project knowledge: {labels}. This is an explicit assessment boundary, not a claim of satisfaction.\n"
        f = t.fragment(text,authors=["ChatGPT"])
        return [Placement.slice(f,0,len(text))]
    def compose(code,title,body,kind,anchors,extra=(),acceptance=None,goal=None):
        assert r.resolve(code) is None
        obj = t.composition(material(title,body,anchors),code=code,type_id=oid(kind),
            standing=oid("Active"),properties={criteria:acceptance} if acceptance else {})
        connect(obj,anchors,extra)
        if goal:
            t.relate(obj,oid("motivated-by-goal"),goal)
        return obj
    def revise_gate(code,title,body,anchors,acceptance=None):
        assert standing(code)=="Proposed"
        obj=oid(code)
        props=dict(r.get(obj).data["properties"])
        props.pop(condition,None)
        if acceptance is not None:
            props[criteria]=acceptance
        t.revise_composition(obj,material(title,body,anchors),standing=oid("Active"),properties=props)
        connect(obj,anchors)

    # These are conditional acceptance constraints already established in
    # active ADRs, not adoption of GOAL-004 or of a new implementation plan.
    revise_gate("REQ-013","Verify needed governance semantics before a replacement claim",
        "Before claiming replacement, define a scoped acceptance matrix for required source semantics, lint, views and failure behavior; compare complete independent results or explicitly enumerate differences. Preserve findings, veto and human review distinctions. The scope and whether to pursue replacement remain separate decisions.",
        ["ADR-008","ADR-004","DP-004"],
        ["Compare complete pinned scoped outputs with an independent upstream evaluator or oracle, including relevant counterexamples and negative dependencies.",
         "Document unsupported semantics, enforcement scope and measured costs, and obtain owner review of the required coverage before making a replacement claim."])
    revise_gate("REQ-014","Require representative workload evidence for replacement or storage-default changes",
        "Before making native-scale performance/replacement claims or changing physical format defaults, measure representative native storage, mutation and search workloads and verify logical compatibility. The historical detailed benchmark inventory is a candidate workload design, not an adopted mandatory benchmark suite or a numeric SLA.",
        ["ADR-008","ADR-010","DP-010","GL-003"],
        ["Use pinned, reviewed representative workloads with explicit scope and resource bounds; preserve complete logical equality and reproducible measurement provenance.",
         "Compare relevant costs and variability under representative mutations, including native storage/search and reopens when consequential; explain unsupported workloads and limits.",
         "Review the evidence and explicitly decide before changing a default or asserting replacement readiness."])
    revise_gate("COMMITMENT-002","Reserve replacement acceptance for explicit scoped owner review",
        "If replacement readiness is claimed, reserve the decision for explicit owner review of scope, independent verification, representative measurements and applicable operational boundaries. This does not commit the project to pursuing replacement now or adopt GOAL-004 or every proposed gate. A merged task does not establish acceptance.",
        ["ADR-008","GL-005","DP-007"])

    just=compose("GOAL-005","Make consequential knowledge progressively more justifiable",
        "Make grounds, objections, gaps and corrections increasingly retrievable and challengeable by collaborators; preserve historic grounds and proportionate recording cost. No monotonic numerical coverage or truth guarantee.",
        "GOAL",["DP-013","DP-014"])
    library=compose("GOAL-006","Keep the substrate reusable across independent knowledge projects",
        "Grow reusable capability while keeping project ontology, policies, presentation and adapters explicit and local. Prefer demonstrated consumer demand over domain-specific library machinery.",
        "GOAL",["GL-011","GL-018","DP-012"])
    shared=oid("GOAL-003")
    doc=document("DOCUMENTATION","docs/documentation-publication.md","Native documentation and publication contract")
    human=document("HUMAN-PUBLICATION","docs/human-publication.md","Human-facing publication contract")
    config=document("PRESENTATION","docs/publication-configuration.md","Publication configuration and derived observability contract")
    interchange=document("INTERCHANGE","docs/semantic-interchange.md","Bounded historical lineage reconciliation protocol and acceptance")
    import_doc=document("IMPORT","reports/native-import-pilot.md","Bounded source-to-native import evidence and limitations")
    readme=oid("SRC-README-CONTRACT")
    compose("REQ-018","Make consequential justifications and review gaps independently retrievable",
        "A collaborator should be able to navigate from a consequential choice or claim to attributable reasons, evidence and alternatives, inspect exact historical reliance, and identify missing, stale, blocked or contested grounds without equating link count with warrant. Preserve proportional granularity and explicit unknowns.",
        "REQUIREMENT",["DP-013","DP-014","GL-012","GL-013"],(doc,),
        ["Representative consequential entries have stable resolvable references to their actual grounds and relevant revisions; an unfamiliar collaborator can inspect them.",
         "A changed or unavailable premise exposes review need without silently repinning or withdrawing the conclusion; historical grounds remain readable.",
         "Missing grounds are discoverable as review candidates, not fabricated justifications or automatic invalidation."],just)
    compose("REQ-019","Deliver reviewable, source-pinned native publications",
        "Derive documents, context and analytical outputs from explicit native selections and a coherent record snapshot. Bind selected revisions, review state, presentation and output bytes to the source. Review and rendering are distinct.",
        "REQUIREMENT",["DP-002","ADR-006","GL-011","GL-012"],(doc,human,config),
        ["A published bundle identifies source head/digest/ref, native selection, renderer/presentation provenance and output hashes; verify exact emitted bytes.",
         "Configured outputs derive from the same intended native selection and mark stale/blocked review; blocked material is not silently published as complete.",
         "Reviewing a child or changing a template does not silently accept a parent or change semantic standing."],shared)
    compose("REQ-020","Keep project-specific ontology and policy outside reusable library mechanisms",
        "Project vocabulary, admission policy, filenames and presentation are explicit project inputs or adapters. Generic mechanisms must not require the substrate project's own domain definitions; runtime independence is separately REQ-002.",
        "REQUIREMENT",["GL-011","GL-018","DP-012"],(config,),
        ["An independent record can define its own ontology, policy and configured publication without importing substrate's local project governance.",
         "New project-local requirements or other domain schemes use existing generic authoring/query capabilities when sufficient; any generic extension has a separately demonstrated need.",
         "Verify representative independent use cases; do not infer complete library separation from one fixture."],library)
    compose("REQ-021","Preserve authored values and missingness during legacy field translation",
        "Recover source bytes and authored/interpreted metadata separately. Record declared defaults on definitions, never invent document values. Preserve unknown/undeclared keys, multivalue ordering and duplicates, and unresolved references; distinguish null/unset from inadmissible values. This established mapping contract is narrower than the proposed broader import/reconciliation capability REQ-012.",
        "REQUIREMENT",["ADR-009","ADR-014","DP-005","DP-009"],(import_doc,),
        ["Exact source bytes and metadata remain recoverable; no fabricated reference targets or authored converse assertions.",
         "Declared default and explicit document value remain distinguishable; undeclared keys retain native field identity and status.",
         "Fixtures exercise missing/blank/inadmissible values, ordered duplicate multivalues and unresolved references with explicit behavior."],shared)
    compose("REQ-022","Account for every reviewed historical contribution without silent loss",
        "For the adopted bounded lineage pilot, preserve original histories, transaction identity, source bytes and reference meaning. Review source suffix steps against actual source parents and advancing destination, account for every command and entire source contribution, preserve explicit omissions and integration attribution. Broader typed translation remains proposed under REQ-015.",
        "REQUIREMENT",["ADR-LINEAGE-PILOT","DP-002","DP-007"],(interchange,),
        ["Source and destination prefixes remain independently recoverable; exact receipts bind original bytes/identity, source parent, reviewed destination and each disposition.",
         "Stale leases, unsupported or ambiguous references and unreviewed earlier steps block or require explicit omission; no silent repinning or full-merge claim.",
         "A final whole-contribution audit accounts for nonjournal paths and independent tests before superseding a source contribution."],shared)
    compose("REQ-023","Maintain inspectable human access to current project ontology membership",
        "Expose structural definitions, current typed membership and exact revision/provenance on the derived human site. The owner requested counts and click-through member reports; this is a project observability requirement, not a new generic kernel feature.",
        "REQUIREMENT",["DP-001","DP-014","GL-011"],(config,human,
            source("SRC-AUDIT-DICTIONARY-MEMBERS","Owner-directed linked type counts and member pages, merged PR #111","https://github.com/dmarx/luria-substrate/pull/111")),
        ["Every reported structural type has a count and navigable member report, including zero-member types; counting semantics and lifecycle inclusion are explicit.",
         "Counts and listed identities/revisions agree with an independent native scan; member content and stable references are inspectable."],just)
    compose("COMMITMENT-003","Preserve short and reliable feedback cycles",
        "Maintain proportionate feedback on consequential changes, investigate rising development friction and measure interventions without trading away verification confidence. This is an ongoing undertaking, not a fixed latency SLA or a commitment to any particular optimization.",
        "COMMITMENT",["GL-016","DP-004","DP-010"],(document("CI","docs/ci-parity-scope.md","Measured CI parity intervention and scope"),))
    j.append(t)
    for code,count in (("QUERY-GOALS",6),("QUERY-REQUIREMENTS",23),("QUERY-COMMITMENTS",3)):
        members=r.query_result(oid(code))["members"]
        assert len(members)==count,(code,len(members),count)
        print("AUDIT_MEMBERS="+json.dumps({"query":code,"members":[{"code":r.get(x).data["code"],"standing":standing(r.get(x).data["code"])} for x in members]}),flush=True)
    assert not r.query_result(oid("ASSESSMENTS-ALL"))["members"]
    for code in ("DOC-REQUIREMENTS","DOC-ROADMAP","DOC-HANDOFF","PASS-AUTHORITY"):
        info=inspect(r,oid(code))
        print("AUDIT_DOCUMENT="+json.dumps({"code":code,"status":info.status,"changes":info.changes}),flush=True)
        assert info.status=="fresh",(code,info.status)
    check(r)
    for entry in entries(j.directory)[101:]:
        print("AUDIT_NATIVE_ENTRY="+json.dumps({"path":entry.path.name,"raw":entry.path.read_text()}),flush=True)
