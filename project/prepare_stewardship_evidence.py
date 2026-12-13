"""Prepare a reviewable native append on a disposable copy; no automatic adoption."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement, Selection
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve

ROOT=Path(sys.argv[1])
BASE="https://github.com/dmarx/luria-substrate/"
NUC="https://github.com/dmarx/nucleation/blob/8c02008f6044ffd7e10cb9337726b4428e4ce72a/record/"
with Journal(ROOT,validate=check) as j:
    r=j.record
    assert r.head==118
    def oid(code):
        return resolve(r,code)
    t=r.transaction(actor="ChatGPT",reason="Owner directs stewardship evidence reconciliation and candidate commitment investigation; preserve existing standing")
    def source(code,title,url):
        assert r.resolve(code) is None
        return t.create(code=code,type_id=oid("SOURCE"),properties={
            oid("source-title"):title,oid("source-locator"):url})
    def material(code,title,body,typ,standing,properties=None):
        assert r.resolve(code) is None
        text=f"\n## {title}\n\n{body}\n"
        f=t.fragment(text,authors=["ChatGPT"])
        return t.composition([Placement.slice(f,0,len(text))],code=code,
            type_id=oid(typ),standing=oid(standing),properties=properties or {})
    def observation(code,title,body,refs):
        obs=material(code,title,body,"OBSERVATION","Active")
        for s in refs:
            t.relate(obs,oid("evidence"),s)
        return obs
    report=source("SRC-STEWARDSHIP-REPORT-PATTERNS","Positive report-pattern controls and failed fixture correction",BASE+"blob/531ea91d5c260273123955d545a9af58e8c31d4e/reports/positive-report-pattern-controls.md")
    run=source("SRC-STEWARDSHIP-REPORT-RUN","Corrected exact positive controls",BASE+"actions/runs/49079681789")
    o1=observation("OBS-059","Positive report controls distinguish interpreted matches from authored references",
        "The corrected pinned Nucleation run compared exact pairs and diagnostic strings for nine patterns. Ten direct authored pairs and eleven interpreted pairs included one converse-only answer; acknowledgement disposition suppressed two reports without changing matches, then anchor standing removed the matches and left one stale directive. The first run failed because six-digit fixture codes were outside the reader reference grammar. Native synthetic verification is separate; full native import and persisted acknowledgement provenance parity remain unestablished. Relevant to REQ-033, not a satisfaction judgment.",[report,run])
    report=source("SRC-STEWARDSHIP-DERIVED-REPORT","Bounded derived-field provenance report",BASE+"blob/531ea91d5c260273123955d545a9af58e8c31d4e/reports/derived-field-provenance-pilot.md")
    run=source("SRC-STEWARDSHIP-DERIVED-RUN","Independent five-shape corpus comparison",BASE+"actions/runs/49080393252")
    o2=observation("OBS-060","Scoped derived-field interpretation agrees on 13019 cells",
        "The pinned independent YAML interpretation agrees with upstream Adr.meta on 13019 effective cells (12989 present, 30 absent). The native fixed plan separately exercises source revisions, ordered tags, written conflicts and missing/blocked/inadmissible results. This is not native corpus import parity, arbitrary expression evaluation or first-class authored rule integration. Relevant to REQ-032 and proposed REQ-037; no promotion or satisfaction follows.",[report,run])
    run=source("SRC-STEWARDSHIP-COVERAGE-RUN","Verified coverage selection and generic publication",BASE+"actions/runs/49087416584")
    preview=source("SRC-STEWARDSHIP-INBOX-PREVIEW","Native inbox generation and configured publication preview",BASE+"actions/runs/49087716007")
    failure=source("SRC-STEWARDSHIP-COVERAGE-FAILURE","Initial coverage experiment reopen harness failure",BASE+"actions/runs/49085947143")
    o3=observation("OBS-061","Expanded discovery exposes previously unselected assessment coverage gaps",
        "At head 117 the initial two provisional-decision categories were empty. The additional typed coverage query identified REQ-024, REQ-025 and REQ-027 through REQ-036 without live assessment links. Independent raw revision comparisons, scratch transitions, reopen and generic publication passed after correcting an oracle closure referencing a closed database. The generated adoption transaction 118 was verified on a disposable copy. No change in adequacy follows from the new selection, and missing links are not a measure of total justificatory debt. Relevant to REQ-029 and REQ-034; no nested realization claim.",[run,preview,failure])
    theory=[]
    for code,path,title in [
        ("SRC-NUC-STEWARDSHIP","terms.d/TERM-217.md","Nucleation TERM-217 justificatory stewardship"),
        ("SRC-NUC-DEBT","terms.d/TERM-218.md","Nucleation TERM-218 justificatory debt"),
        ("SRC-NUC-REVISION","claims.d/CLAIM-293.md","Nucleation CLAIM-293 support topology does not fix revision"),
        ("SRC-NUC-SUCCESSOR-LEAD","leads.d/LEAD-339.md","Nucleation LEAD-339 bounded successor capability experiment")]:
        theory.append(source(code,title,NUC+path))
    for code,title,body,criteria in [
        ("REQ-038","Discover prospective grounds for reconsideration",
         "Support scoped discovery of potentially relevant new evidence independently of revision freshness of an existing judgment. Start with explicitly related verification observations and criterion-specific review candidates. Relevance is a candidate relation, not an automatic finding of insufficiency, semantic warrant, or permission to change a verdict.",
         ["With an existing fresh assessment, add an independently authored relevant observation that is not a pinned premise; discover the candidate while leaving existing freshness and outcome unchanged.","Distinguish unrelated evidence, already considered evidence, unavailable inputs and explicit disposition; verify independent exact candidates after edits, rollback and reopen.","Investigate existing query and annotation mechanisms first; document scope and unsupported semantic relevance discovery."]),
        ("REQ-039","Evaluate successor capability under bounded resources",
         "Investigate whether maintained knowledge enables subsequent collaborators to reconstruct, assess and revise consequential inherited decisions under realistic resource ceilings. Compare governed records with plausible alternative representations of the same evidence; measure both capability and stewardship costs. This candidate does not promise universal superiority.",
         ["Predeclare tasks, evidence, independently justified expected answers and inconclusive cases; compare transcript, summary and governed record with matched model, access and resource budgets.","Measure successful reconstruction, missed grounds, unsupported judgments, feasible correction and cost of upkeep separately; report uncertainty and failure modes.","Use a pinned actual development history, retain exact inputs and outputs and distinguish observed capability from normative adequacy."])]:
        req=material(code,title,body,"REQUIREMENT","Proposed",{
            oid("acceptance-criteria"):criteria,
            oid("promotion-condition"):"Owner reviews scope and overlap with existing commitments after a bounded pilot; no automatic promotion from implementation or green CI."})
        for s in theory:
            t.relate(req,oid("origin"),s)
        t.relate(req,oid("motivated-by-goal"),oid("GOAL-009" if code=="REQ-038" else "GOAL-010"))
    j.append(t)
    assert not r.findings() and not r.obligations()
    for code in ("REQ-038","REQ-039"):
        assert r.revision(oid(code)).data["standing"]==oid("Proposed")
    print("STEWARDSHIP_ENTRY="+json.dumps((ROOT/"000119.json").read_text()),flush=True)
