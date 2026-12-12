"""Recover handoff requirements as project-local native knowledge.

No substrate feature change. Historical statements are sources, not new
owner quotations; Active denotes an established contract grounded in
already Active native policy. Proposed gates require explicit review.
"""
import json
import sys
from pathlib import Path

from luria_substrate import Placement, Segment
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect, review_document

BASE = "2ce28015ef67244bea34804b230eec32a1168274"
HANDOFF = "f3e7482a40a9f2dd1ba5d7040bc8ec97c58a2cdb"
ROOT_URL = "https://github.com/dmarx/luria-substrate/blob/"

# These are independently assessable contracts, not implementation choices.
# The established table is recovered at its original granularity except for
# runtime independence (REQ-002) and ontology constraint addressability
# (REQ-001), already represented and deliberately not duplicated.
ESTABLISHED = [
    ("REQ-003", "Preserve stable semantic identities and immutable revision history",
     "Identity must be independent of mutable labels and physical storage handles. Preserve historical revisions, explicit lifecycle, actor and rationale; distinguish transaction identity and native recording time from local ordinal and Git provenance.",
     ["Renaming, storage conversion and copy migration preserve stable object and transaction identity and original revisions.",
      "Exact historical revisions, lifecycle, actor/reason and parent provenance remain inspectable; unavailable historical native time is explicitly unknown."],
     ["DP-002","DP-011"], ["handoff","native","readme","migration"]),
    ("REQ-004", "Preserve independent assertions and support",
     "Relations have independent identities and support; asserted and derived edges are distinct. Retraction of one assertion must not remove another's support.",
     ["Independent assertions with equivalent endpoints retain separate identity, history and attribution.",
      "Duplicate support exchange and removal preserve exactly the supported derived edge set, including across replay."],
     ["DP-005","DP-007","DP-011"], ["handoff","native","readme"]),
    ("REQ-005", "Maintain committed derived state equivalent to fresh evaluation",
     "Derived state must equal fresh evaluation of the same committed base and definitions. Track empty and negative reads and consolidate net contribution changes before downstream propagation.",
     ["Complete derived outputs match an independent oracle or explicitly scoped fresh rebuild after relevant mutations, negative reads and reopen.",
      "Net unchanged union output does not propagate a false downstream change; missing, blocked and empty results remain distinguishable."],
     ["DP-004","DP-009","DP-010"], ["handoff","readme"]),
    ("REQ-006", "Apply semantic changes atomically with explicit leases",
     "Base facts, history, derived state, dependencies and search must commit atomically; expected-head checks and candidate validation prevent stale or vetoed publication.",
     ["A stale lease, rejected structural mutation or validation veto leaves the previous authoritative and maintained state unchanged.",
      "Successful batches preserve history and consistent search/derived projections after reopen."],
     ["ADR-003","ADR-004"], ["handoff","native","readme"]),
    ("REQ-007", "Evolve ontology without silent reclassification or deletion",
     "Definitions are revisioned knowledge. Preserve conceptual transformations, pinned inputs and review obligations; standing, withdrawal, findings and enforcement are distinct.",
     ["Changes to native type, field, predicate and vocabulary contracts retain historical definitions and expose affected current findings.",
      "A split/fusion or other review-enabled transformation preserves its participants and explicit migration obligations; review does not silently reclassify or delete instances."],
     ["DP-008","ADR-004"], ["handoff","native"]),
    ("REQ-008", "Preserve attributed text, selection and occurrence provenance",
     "Material, authorship, introducing actor, placement and revision remain independently inspectable. Support half-open Unicode code-point selections, overlapping annotations, historical source maps and search across piece boundaries.",
     ["Shared/repeated text retains its original source and distinct occurrence provenance through local edits.",
      "Pinned historical selections and overlapping/discontinuous annotations remain readable; exact cross-piece search results retain source correspondence."],
     ["DP-011","ADR-005"], ["handoff","native"]),
    ("REQ-009", "Distinguish live realization from immutable relied-upon artifacts",
     "Live views follow dependencies; captures pin the actual committed source revisions, query membership and provenance. Provenance-only changes can make review stale.",
     ["A live selection changes when its declared inputs change; a prior capture's text, membership and manifest remain unchanged.",
      "Relevant revision/provenance changes surface stale or blocked review without automatic acceptance or repinning."],
     ["ADR-006","DP-007"], ["handoff","native"]),
    ("REQ-010", "Preserve authority across verified copy migration and cutover",
     "Explicit coherent copy/rebuild preserves exact authoritative history; the original remains intact until reviewed cutover. Physical layout is not semantic identity.",
     ["A supported migration preserves authoritative fact/history equality, rebuilds derived and search state and verifies destination integrity.",
      "Failure, incompatible plan or destination collision refuses publication without altering source authority; cutover is explicit."],
     ["ADR-007","ADR-003"], ["handoff","migration"]),
    ("REQ-011", "Keep collaboration authority singular and derived projections nonauthoritative",
     "The native journal is the Git-portable project authority. Preserve adopted standing, provenance and proposals; do not maintain independently edited policy copies.",
     ["Current documentation, agent context and analytical exports derive from the native record with inspectable source revision provenance.",
      "Conflicting journal histories are reviewed/reconciled explicitly without silent overwrite; candidate validation and review preserve distinct adoption and evidence."],
     ["DP-002","ADR-001","ADR-002"], ["handoff","native","interchange"]),
]
# Proposed acceptance gates are not claims of present readiness, nor new
# adoption of the provisional ADRs or a mandate to implement every option.
PROPOSED = [
    ("REQ-012", "Faithfully import and reconcile representative legacy source knowledge",
     "Preserve original authored bytes and parsed/interpreted values distinctly, including unsupported declarations, unresolved references, identity ambiguity and successive snapshots. Review a representative mapping before corpus-wide translation.",
     ["Recover exact source bytes and independently compare scoped native semantics with pinned legacy sources.",
      "Document supported and unsupported constructs, defaults, unresolved/ambiguous references and reconciliation choices; preserve identity and historical source states across successive imports."],
     ["ADR-009","Q-001"], ["handoff","native","roadmap"]),
    ("REQ-013", "Verify needed governance semantics against independent upstream results",
     "Define the needed rule, lint, view and failure-behavior acceptance matrix for a pilot; preserve the distinction between structural findings, policy veto and human review.",
     ["Compare complete pinned scoped outputs with independent upstream/oracle results, including counterexamples and negative dependencies.",
      "Enumerate unsupported semantics, scope of enforcement, resource costs and owner-reviewed coverage before a replacement claim."],
     ["ADR-008","Q-001"], ["handoff","native","roadmap"]),
    ("REQ-014", "Establish representative native workload and storage evidence",
     "Measure pinned real-corpus import/replay, local and ontology edits, reopens, search, churn, cache/memory, disk and WAL across supported formats before changing defaults or claiming native-scale benefit.",
     ["Review representative sample fidelity; report reproducible inputs, complete logical equality, repeated measurements, resource limits and hardware/runtime provenance.",
      "Compare costs and tradeoffs under representative mutations and explicit scale boundaries; owner reviews any proposed storage default change."],
     ["ADR-010","Q-001"], ["handoff","native","roadmap"]),
    ("REQ-015", "Enable reviewed portable semantic collaboration across histories",
     "Portable changesets/checkpoints and explicit reviewed conflict handling must preserve historical identity, attribution and reference meaning. Derived analytical outputs are not recovery bundles. Existing bounded pilot is evidence, not unrestricted collaboration.",
     ["Restore pinned checkpoints with exact authoritative history and scoped derived equivalence.",
      "Review divergent contribution dispositions and typed revision correspondence; reject ambiguous or unavailable references and preserve originals and receipts.",
      "State supported operations and unresolved limitations rather than claiming universal merge."],
     ["Q-002"], ["handoff","interchange"]),
    ("REQ-016", "Validate operational recovery before production reliance",
     "Demonstrate backup, restore, compatible migration and controlled cutover before relying on production data. Distinguish consistency checks from authentication.",
     ["Restore a pinned checkpoint, compare exact authoritative history and representative derived/search results, exercise failure and incompatible-version drills.",
      "Document writer quiescence, backups including WAL, retention, access and cutover procedure appropriate to the chosen deployment."],
     ["ADR-007"], ["handoff","native","migration","roadmap"]),
    ("REQ-017", "Support governed human-agent collaboration with attributable invocation evidence",
     "Assemble exact task context and prompts from native material, capture actual invocation and tool/model provenance, and expose constrained reviewable mutation proposals through a trusted broker. Editable context and externally enforced audit evidence are distinct.",
     ["Demonstrate a controlled workflow assembling and capturing the actual prompt and tool results with source/model provenance.",
      "Human review can inspect, approve or reject proposed semantic mutations; untrusted agents lack direct database, shell and filesystem write authority.",
      "Verify least-privilege permissions, rejected actions and audit/replay under the selected deployment."],
     ["ADR-001","ADR-006"], ["handoff","native","roadmap"]),
]
with Journal(Path(sys.argv[1]), validate=check) as j:
    r = j.record
    assert r.head == 100
    def oid(code):
        return resolve(r, code)
    def revision_label(code):
        return f"{code}@{r.get(oid(code)).number}"
    def standing(code):
        v = r.get(oid(code))
        return r.get(v.data["standing"]).data["code"] if v.data["standing"] else "-"
    for _, _, _, _, anchors, _ in ESTABLISHED:
        assert all(standing(c) == "Active" for c in anchors), [(c,standing(c)) for c in anchors]
    t = r.transaction(actor="ChatGPT", reason="Recover independently addressable requirements from established handoff contracts and proposed acceptance gates; owner requested internalization, not new adoption")
    def source(code, title, locator):
        assert r.resolve(code) is None
        return t.create(code=code, type_id=oid("SOURCE"),
            properties={oid("source-title"):title, oid("source-locator"):locator})
    sources = {
        "handoff":source("SRC-HANDOFF-REQUIREMENTS", "Historical requirements and acceptance boundaries (established table and proposed gates)",ROOT_URL+HANDOFF+"/docs/requirements.md"),
        "roadmap":source("SRC-HANDOFF-ROADMAP", "Historical handoff roadmap; planning guidance, not adoption",ROOT_URL+HANDOFF+"/docs/roadmap.md"),
        "readme":source("SRC-README-CONTRACT", "README architecture and correctness contract",ROOT_URL+BASE+"/README.md#architecture-and-correctness-contract"),
        "migration":source("SRC-PLAN-MIGRATION-CONTRACT", "Verified copy migration and cutover contract",ROOT_URL+BASE+"/docs/plan-migration.md"),
        "interchange":source("SRC-INTERCHANGE-CONTRACT", "Bounded semantic interchange and reconciliation contract",ROOT_URL+BASE+"/docs/semantic-interchange.md"),
        "native":source("SRC-NATIVE-REQUIREMENTS-DOC",
            "Native DOC-REQUIREMENTS and reusable passages at baseline 100: "+", ".join(revision_label(c) for c in ("DOC-REQUIREMENTS","PASS-AUTHORITY","PASS-REALIZATION","PASS-ACCEPTANCE")),
            ROOT_URL+BASE+"/record/transactions/000022.json"),
    }
    # Reuse the existing promotion condition vocabulary for proposed goals
    # and requirements, not a new policy evaluator.
    condition = oid("promotion-condition")
    for name in ("GOAL","REQUIREMENT"):
        typ = oid(name)
        definition = r.get(typ).data["ontology"]
        if condition not in definition["fields"]:
            t.revise_definition(typ, {**definition,"fields":[*definition["fields"],condition]})
    def comp(code, title, body, kind, status, anchors, keys, properties=None):
        assert r.resolve(code) is None
        provenance = "Recovered from the pinned source material; governing/interpretive anchors at migration: " + ", ".join(revision_label(c) for c in anchors) + "."
        text = f"\n## {title}\n\n{body}\n\n{provenance}\n"
        f = t.fragment(text, authors=["ChatGPT"])
        obj = t.composition([Placement.slice(f,0,len(text))], code=code, type_id=oid(kind),
            standing=oid(status),properties=properties or {})
        for k in keys:
            t.relate(obj,oid("origin"),sources[k])
        return obj
    goal = comp("GOAL-003","Support shared attributable human-agent research knowledge",
        "Recover the documented project purpose: independently evolving knowledge and ontology, incremental governance, reusable attributed material, reproducible context and manuscripts. This is the established direction, not a claim that the whole goal is satisfied.",
        "GOAL","Active",["DP-001","ADR-001"],["handoff","native"])
    replacement = comp("GOAL-004","Establish evidence sufficient for a reviewed Luria replacement",
        "Recover the handoff's proposed acceptance direction. Replacement readiness is scoped to reviewed required semantics and operational constraints; it is not inferred from a prototype milestone.",
        "GOAL","Proposed",["ADR-008","ADR-009","ADR-010","Q-001"],["handoff","native","roadmap"],
        {condition:"Owner reviews intended replacement scope and explicitly adopts the goal."})
    for status, items, parent in (("Active",ESTABLISHED,goal),("Proposed",PROPOSED,replacement)):
        for code,title,body,criteria,anchors,keys in items:
            props = {oid("acceptance-criteria"):criteria}
            if status == "Proposed":
                props[condition] = "Owner reviews this recovered gate, its scope and relation to existing commitments; explicitly adopts it before treating it as a binding requirement."
            req = comp(code,title,body,"REQUIREMENT",status,anchors,keys,props)
            t.relate(req,oid("motivated-by-goal"),parent)
    # Specific review undertaking, not a new general rule or a verdict.
    comp("COMMITMENT-002","Reserve replacement acceptance for explicit scoped owner review",
        "The handoff identifies an owner acceptance decision after source mapping/history, required lint parity, representative resource measurements and recovery/controlled integration. Record the proposed undertaking separately from the individual capabilities. A merged task does not authorize a replacement claim.",
        "COMMITMENT","Proposed",["ADR-008","ADR-009","ADR-010","DP-007"],["handoff","native","roadmap"],
        {condition:"Owner confirms the acceptance undertaking and its scope; review the recovered proposed requirements."})
    # Existing native query/view capabilities supply the commitment directory.
    binding = t.bind(oid("QUERY-COMMITMENT-MATERIAL"),{"t":oid("COMMITMENT")},code="QUERY-COMMITMENTS")
    view = t.view([Segment.query(binding)],code="VIEW-COMMITMENTS")
    pub = oid("PUB-GOALS-REQUIREMENTS")
    field = oid("publication-definition")
    spec = r.get(pub).data["properties"][field]
    t.revise(pub,properties={field:{**spec,"purpose":"Discover authored goals, requirements and general commitments; inspect native standing, criteria and provenance separately.",
        "sections":[*spec["sections"],{"title":"General commitments","view":view}]}})
    j.append(t)
    for code, expected in (("QUERY-GOALS",4),("QUERY-REQUIREMENTS",17),("QUERY-COMMITMENTS",2)):
        members = r.query_result(oid(code))["members"]
        assert len(members)==expected,(code,len(members),expected)
        print("RECOVERED_MEMBERS="+json.dumps({"query":code,"members":[{"code":r.get(x).data["code"],"standing":standing(r.get(x).data["code"])} for x in members]}),flush=True)
    assert not r.query_result(oid("ASSESSMENTS-ALL"))["members"]
    # Do not change existing DOC-REQUIREMENTS / ROADMAP prose or claim
    # unrelated document review. Show status instead.
    for code in ("PASS-AUTHORITY","DOC-REQUIREMENTS","DOC-ROADMAP","DOC-HANDOFF"):
        info=inspect(r,oid(code))
        print("RECOVERY_DOCUMENT_STATUS="+json.dumps({"code":code,"status":info.status,"changes":info.changes}),flush=True)
        assert info.status=="fresh",(code,info.status,info.changes)
    check(r)
    for entry in entries(j.directory)[100:]:
        print("RECOVERED_NATIVE_ENTRY="+json.dumps({"path":entry.path.name,"raw":entry.path.read_text()}),flush=True)
