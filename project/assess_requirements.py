"""First attributable assessment pass; no new evaluation machinery."""
import json
import os
import sys
from pathlib import Path

from luria_substrate import Placement, Selection
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect

# Judgments are scoped to the reviewed baseline and exact criterion text.
# Partial means demonstrated components and a known remaining gap.
# Inconclusive means evidence is insufficient to judge overall satisfaction;
# it is not a negative verdict. Unsatisfied identifies a concrete missing gate.
ROWS = [
 ("REQ-001","unsatisfied",["OBS-031","OBS-040","OBS-048"],"Dictionary descriptions and the independent completeness test exist, and native review queries can expose stale or blocked assessment evidence. These are not the required independently addressed completeness constraint with native findings, correction parity and explicit enforcement. #88 remains open; do not confuse reflection or an assessment annotation with enforcement."),
 ("REQ-002","satisfied",[],"Core metadata declares no required third-party packages. This run checks core import, journal replay and representative native operations in a fresh no-pip virtual environment without optional packages; the baseline 3.11/3.12/3.13 standalone matrix also passed. Scope is the declared core, not optional import, columnar or developer dependencies; the clean isolated execution was on Python 3.12."),
 ("REQ-003","inconclusive",["OBS-003","OBS-013","OBS-041","OBS-043","OBS-044"],"Copy migration, bounded source rename reconciliation and verified v2 history translation give direct evidence of preserved identities, history and unknown native times. The audit has not independently compared every supported storage conversion and arbitrary identity-changing workflow to all criteria. Retain the known scope of the migration evidence."),
 ("REQ-004","inconclusive",["OBS-012","OBS-032","OBS-033","OBS-038"],"Maintained converse rows, redundant support exchange and one-hop relation queries exercise independent support. The scoped graph and native oracles are positive evidence; complete replay and attribution equivalence for all relevant relation families has not been separately established in this audit."),
 ("REQ-005","inconclusive",["OBS-029","OBS-032","OBS-033","OBS-034","OBS-038"],"Independent oracles, negative lookups and unchanged union tests discriminate maintained from counterfeit output in exercised cases. OBS-034 establishes mixed-generation state if callers violate the version contract; #74 remains unresolved. No general semantic proof or exhaustive operator equivalence, and detection of forgotten version changes is not established."),
 ("REQ-006","inconclusive",["OBS-003","OBS-017","OBS-033","OBS-044"],"Existing rollback, stale-lease, replay and copy tests support atomic changes. The initial audit has not assembled a single cross-surface verification matrix covering authoritative state, all maintained dependencies and FTS under each failure and reopen condition. This is an evidence gap, not an observed atomicity failure; overall judgment remains inconclusive."),
 ("REQ-007","partial",["OBS-015","OBS-021","OBS-040"],"Native contracts, reviewed transformations and explicit findings exist. OBS-040 documents incomplete predicate assignment migration obligations. Do not claim full affected-instance coverage across every supported transformation until that limitation and corresponding fixtures are reviewed."),
 ("REQ-008","inconclusive",["OBS-023","OBS-027","OBS-030"],"Shared passages, annotation review and common material realization preserve source correspondence in tested cases, including historical selections. The audit has not independently established exact cross-piece search and source correspondence across all intended occurrence scenarios; #59 and #60 remain separate extensions."),
 ("REQ-009","inconclusive",["OBS-022","OBS-023","OBS-027","OBS-048"],"Capture/review freshness, composed passages and annotation anchor/pin queries exercise source revision and membership changes without implicit repinning. Exact capture and live provenance-only behavior should be checked against each current consumer; no automatic equivalence of fresh pins and substantive approval."),
 ("REQ-010","inconclusive",["OBS-003","OBS-041","OBS-043","OBS-044"],"Verified copy and bounded history migration preserve exact authority and rebuild tested state; counterfeit and incompatible inputs have rejection evidence. Full operational restore/cutover evidence including writer coordination is not yet assembled; #25 is a separate operational gate. No power-loss guarantee."),
 ("REQ-011","inconclusive",["OBS-022","OBS-024","OBS-025","OBS-026","OBS-039","OBS-047"],"Native journal, configured derived publications and actual divergent-history recovery support singular authority, with exact receipts and explicit review. Reconciliation is intentionally bounded and the whole-contribution audit is still a procedure, not a generic enforced guarantee. No proof that every repository copy or consumer honors the authority boundary."),
 ("REQ-012","partial",["OBS-005","OBS-011","OBS-013","OBS-021"],"Bounded legacy samples recover original source and translated values, including rename and explicit unknown cases. Representative corpus mapping and successive history at scale remain to be reviewed; do not infer full import or identity reconciliation from sample success. Standing remains Proposed."),
 ("REQ-013","partial",["OBS-015","OBS-033","OBS-046"],"Scoped imported field parity and pinned upstream tests establish selected behavior, not the owner-reviewed matrix of required lint, views, failure behavior and unsupported semantics for replacement. #20 remains open. Conditional gate applies only to a replacement claim."),
 ("REQ-014","partial",["OBS-014","OBS-035","OBS-036","OBS-037","OBS-041"],"Bounded native corpus and paired replay/storage experiments provide useful evidence and preserve opt-in defaults. No representative larger corpus cost matrix or owner decision supports a general native-scale claim; #19/#75 remain open. No numeric SLA inferred."),
 ("REQ-015","partial",["OBS-017","OBS-039","OBS-042","OBS-045","OBS-047"],"Checkpoint/changeset, actual recovered divergence and bounded reviewed sequential application establish useful progress. Typed reference and cross-representation receipt translation, executable broader plans and atomic multi-step publication remain outside #106; #108 remains open. Proposed standing is unchanged."),
 ("REQ-016","partial",["OBS-003","OBS-017","OBS-043","OBS-044"],"Verified copy and checkpoint/replay evidence address some recovery mechanics. The production operational checklist, backup/WAL and writer cutover drills and access/retention decisions are not established by these pilots. #25 remains open; no production recovery guarantee."),
 ("REQ-017","unsatisfied",["OBS-022","OBS-025","OBS-026","OBS-027"],"Scoped source-pinned context and historical capture/review provide prerequisites for governed integration. No end-to-end controlled prompt/tool/model execution, mutation broker and least-privilege audit/replay demonstration; #24 remains open. Proposed standing is unchanged."),
 ("REQ-018","inconclusive",["OBS-027","OBS-029","OBS-038","OBS-048"],"Native review facts, negative queries and exact annotation pins make some missing and stale grounds discoverable. No representative coverage and unfamiliar-collaborator retrieval audit across consequential choices; link count is not adequacy. #58/#98 remain relevant."),
 ("REQ-019","inconclusive",["OBS-022","OBS-023","OBS-024","OBS-025","OBS-026","OBS-028"],"Native publication selection, immutable review and bundle verification have scoped evidence; the baseline HTML/columnar workflows passed. The audit has not independently exercised every configured output's blocked and stale behavior against all criteria at this head. Do not interpret a rendered artifact as review approval."),
 ("REQ-020","partial",["OBS-028","OBS-031","OBS-048"],"Independent ontology publication fixture and retirement of requirements-specific runtime code establish concrete reuse. Project record and experimental protocol adapters still need boundary review; #99 asks for genuinely independent examples and core-only verification. No assertion of complete library separation."),
 ("REQ-021","inconclusive",["OBS-005","OBS-011","OBS-012","OBS-021"],"Pinned source samples verify recoverable bytes, declared defaults, undeclared keys and independent converse support. A consolidated fixture-by-criterion audit of blank/inadmissible values, ordered duplicates and unresolved references under the current translation is not yet filed. No claim of general legacy fidelity."),
 ("REQ-022","inconclusive",["OBS-039","OBS-045","OBS-047"],"Actual whole-contribution reconciliation and receipt/counterfactual tests directly support the bounded adopted pilot. Whole-path accounting is a reviewed procedure; automatic typed correspondence is unsupported. Not all current receipt and source provenance criteria have been independently rechecked against a new real-history case; scope is not a universal merge guarantee."),
 ("REQ-023","satisfied",[],"The current native dictionary test independently scans every nonwithdrawn typed identity and compares exact membership/revisions against the manifest, counts and link destinations, including empty types; checks current goal and requirement page content. The focused test and verified bundle run passed at this baseline. Scope is the selected structural types, with documented lifecycle inclusion, not every conceivable taxonomy or a visual/accessibility certification."),
]
BASE = "5b6dcbbfa542af917f1c83893404a6ed8b454060"
run = os.environ["GITHUB_RUN_ID"]
with Journal(Path(sys.argv[1]),validate=check) as j:
    r=j.record
    assert r.head==102
    def oid(code): return resolve(r,code)
    def members(code): return set(r.query_result(oid(code))["members"])
    assert not members("ASSESSMENTS-ALL")
    assert {oid(row[0]) for row in ROWS} == members("QUERY-REQUIREMENTS")
    before={x:r.get(x).payload for x in members("QUERY-REQUIREMENTS")|members("QUERY-GOALS")|members("QUERY-COMMITMENTS")}
    t=r.transaction(actor="ChatGPT",reason="Register scoped assessment evidence and native inconclusive outcome to distinguish evidence gaps from partial fulfillment")
    def source(code,title,locator):
        return t.create(code=code,type_id=oid("SOURCE"),properties={oid("source-title"):title,oid("source-locator"):locator})
    # Native project vocabulary only: explicitly distinguish an audited but
    # inconclusive outcome from absence of any assessment and partial fulfillment.
    vocabulary=oid("assessment-outcomes")
    definition=r.get(vocabulary).data["ontology"]
    inconclusive=t.create("term",code="assessment-inconclusive",properties={
        oid("description"):"An attributable assessment that examines evidence but cannot establish a satisfaction judgment. Distinct from partial fulfillment, unsatisfied and not assessed."})
    t.revise_definition(vocabulary,{**definition,"members":[*definition["members"],inconclusive]})
    links=[
        source("SRC-ASSESSMENT-BASELINE","Baseline native commitment integration, standalone matrix and exact coverage accounting (PR #115)", "https://github.com/dmarx/luria-substrate/actions/runs/49023668854"),
        source("SRC-ASSESSMENT-HTML","Baseline human publication workflow (PR #115)","https://github.com/dmarx/luria-substrate/actions/runs/49023668867"),
        source("SRC-ASSESSMENT-COLUMNAR","Baseline columnar publication workflow (PR #115)","https://github.com/dmarx/luria-substrate/actions/runs/49023668921"),
        source("SRC-ASSESSMENT-FOCUSED","Fresh Python 3.12 no-pip virtual environment and dictionary regression verification",f"https://github.com/dmarx/luria-substrate/actions/runs/{run}"),
        source("SRC-ASSESSMENT-DICTIONARY-TEST","Exact independent dictionary member scan and link verification fixture",f"https://github.com/dmarx/luria-substrate/blob/{BASE}/tests/test_ontology_publication.py"),
        source("SRC-ASSESSMENT-METADATA","Core package dependency metadata",f"https://github.com/dmarx/luria-substrate/blob/{BASE}/pyproject.toml"),
    ]
    body=("\n## Scoped baseline requirement evidence audit\n\n"
          f"Reviewed Git baseline {BASE}, journal head 102, digest {j.digest}. PR #115 exact-head prototype matrix passed on Python 3.11–3.13 with disjoint discovery checks (183 discovered test IDs; standalone audit reports 22 upstream-sensitive skips, not parity evidence); native check returned zero findings and migration obligations. HTML and columnar publication workflows passed. In run {run}, a fresh Python 3.12 virtual environment without pip or optional packages verified metadata, core import, exact journal replay and representative native authoring/reopen; the focused ontology publication tests verified actual member counts, identities/revisions, empty-type pages and links against an independent scan and verified the bundle. This is evidence for exercised behavior, not blanket verification of every criterion. "
          "Prior native observations are retained as scoped evidence, not re-executed by this audit. The assessment rationale distinguishes concrete missing gates, demonstrated partial fulfillment and inconclusive evidence. An inconclusive assessment records the inquiry without asserting satisfaction or failure. Proposed standing is independent of assessment. No overall replacement-readiness or production claim.\n")
    f=t.fragment(body,authors=["ChatGPT"])
    obs=t.composition([Placement.slice(f,0,len(body))],code="OBS-049",type_id=oid("OBSERVATION"),standing=oid("Active"))
    for src in links: t.relate(obs,oid("evidence"),src)
    j.append(t)
    t=r.transaction(actor="ChatGPT",reason="Author first independently attributable revision-pinned requirement assessments; preserve standing and explicit evidence gaps")
    counts={}
    for code,outcome,evidence,rationale in ROWS:
        target=oid(code)
        pins=[(oid(c),r.get(oid(c)).number) for c in evidence]+[(obs,r.get(obs).number)]
        a=t.annotate(Selection(target,r.get(target).number,((0,len(r.realize(target).text)),)),
            oid("requirement-assessment-layer"),{"rationale":rationale,"reasons":[list(p) for p in pins]},
            type_id=oid("REQUIREMENT-ASSESSMENT"),code="ASSESSMENT-"+code+"-001",
            properties={oid("assessment-outcome"):oid("assessment-"+outcome)})
        t.relate(a,oid("assesses-requirement"),target)
        for e,_ in pins: t.relate(a,oid("assessment-evidence"),e)
        counts[outcome]=counts.get(outcome,0)+1
    j.append(t)
    assert len(members("ASSESSMENTS-ALL"))==len(ROWS)
    assert members("ASSESSMENTS-FRESH")==members("ASSESSMENTS-ALL")
    assert not members("ASSESSMENTS-REVIEW")
    assert all(r.get(x).payload==p for x,p in before.items())
    for code in ("DOC-REQUIREMENTS","DOC-ROADMAP","DOC-HANDOFF","PASS-AUTHORITY"):
        d=inspect(r,oid(code))
        print("ASSESSMENT_DOC="+json.dumps({"code":code,"status":d.status,"changes":d.changes}),flush=True)
    check(r)
    print("ASSESSMENT_SUMMARY="+json.dumps({"outcomes":counts,"all":len(members("ASSESSMENTS-ALL")),"fresh":len(members("ASSESSMENTS-FRESH")),"review":len(members("ASSESSMENTS-REVIEW")),"standing_preserved":True}),flush=True)
    for entry in entries(j.directory)[102:]:
        print("ASSESSMENT_NATIVE_ENTRY="+json.dumps({"path":entry.path.name,"raw":entry.path.read_text()}),flush=True)
