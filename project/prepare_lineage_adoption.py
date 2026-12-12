"""Prepare native bounded lineage pilot adoption after verified execution."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check
from luria_substrate.documentation import inspect, review_document

root = Path(sys.argv[1])
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 96
    tx = r.transaction(actor="ChatGPT", reason="Record bounded lineage pilot adoption and receipt-audit evidence")
    def source(code, title, locator):
        return tx.create(code=code, type_id=r.resolve("SOURCE"), properties={
            r.resolve("source-title"): title, r.resolve("source-locator"): locator})
    def body(code, title, text, typ):
        text = "\n## " + title + "\n\n" + text + "\n"
        f = tx.fragment(text, authors=["ChatGPT"])
        return tx.composition([Placement.slice(f, 0, len(text))],
            code=code, type_id=r.resolve(typ), standing=r.resolve("Active"))
    audit = source("SRC-LINEAGE-RECEIPT-AUDIT", "Receipt hardening and repeated lineage execution",
        "https://github.com/dmarx/luria-substrate/actions/runs/48950549035")
    real = source("SRC-LINEAGE-REAL-RECOVERY", "Reviewed real divergent journal recovery",
        "https://github.com/dmarx/luria-substrate/pull/93")
    queries = source("SRC-LINEAGE-QUERY-RECOVERY", "Reviewed non-journal #71 recovery",
        "https://github.com/dmarx/luria-substrate/pull/96")
    obs = body("OBS-047", "Receipt audit rejects inconsistent provenance and preserves counterfactual outcomes",
        "At d9d50371ccab41e249118b9112a782d10a74fd7e, run 48950549035 passed five reconciliation, seven interchange and one counterfactual test plus standalone outcome execution. "
        "The new counterfeit fixture rejects inconsistent original time, actor, parent, ordinal, review hash and absent disposition rationale. The sealed review and exact integration command bindings are retained. "
        "Both alternative arms still blocked the incompatible dependent edit until explicit disposition and preserved baseline and independent outcomes; all six source receipts were accounted for and original bytes unchanged. "
        "The output report is retained at reports/lineage-counterfactual-pilot.json. This is trusted local consistency validation, not reviewer authentication; fresh experiment UUIDs and integration times differ between runs.",
        "OBSERVATION")
    tx.relate(obs, r.resolve("evidence"), audit)
    tx.relate(obs, r.resolve("interprets-experiment"), r.resolve("EXPERIMENT-LINEAGE-001"))
    decision = body("ADR-LINEAGE-PILOT", "Adopt bounded reviewed historical fork and sequential reconciliation pilot",
        "Subject to final PR #106 CI and an unchanged main journal, adopt the bounded stable-identity fork, reviewed ancestry inventory and sequential application API for private disposable candidates. "
        "Each source suffix step is reviewed against its actual source parent and advancing destination; retain exact bytes, original identity and recording time, and separately record integration identity, time, reviewer and every command disposition. "
        "Only plain untyped entity creation and code-only revisions are supported by the generic application pilot. Other commands may be explicitly omitted with rationale, never silently repinned or treated as full semantic recovery. Blocked steps gate later source review. "
        "Real #72/#82 divergence was resolved using the earlier manual recovery PR #93, which accounted for eight transactions and 80 commands, preserved four historical review captures and refreshed documentation; the final whole-contribution audit recovered remaining files. #71 was superseded by merged PR #96 with all eight changed paths accounted for, including independent review-query tests; #82 and #84 were already merged. "
        "These are the bounded manual real-history acceptance and synthetic lineage acceptance, not an unrestricted automatic merge. "
        "Leave typed translation of relations, ontology, arbitrary properties, captures, annotations and revision pins, cross-representation receipt translation, executable complete-lineage plans and atomic multi-step publication to follow-up work. "
        "No causal inference, timestamp ordering, DAG-native kernel, or main history rewrite. Original histories remain recoverable. The fork helper expects a private destination rather than promising atomic directory publication. Reviewer names are not authenticated.",
        "DECISION")
    tx.relate(decision, r.resolve("origin"), r.resolve("SRC-LINEAGE-PILOT-AUTHORITY"))
    for e in (audit, real, queries, r.resolve("SRC-LINEAGE-EXPERIMENT")):
        tx.relate(decision, r.resolve("evidence"), e)
    for dependency in ("ADR-HISTORY-V2", "ADR-007", "ADR-009"):
        tx.relate(decision, r.resolve("depends-on"), r.resolve(dependency))
    j.append(tx)
    for code in ("PASS-AUTHORITY", "DOC-REQUIREMENTS", "DOC-HANDOFF"):
        oid = r.resolve(code)
        info = inspect(r, oid)
        print("LINEAGE_ADOPTION_REVIEW=" + json.dumps({"code": code, "status": info.status,
              "changes": info.changes, "children": info.children, "blockers": info.blockers}), flush=True)
        if info.status == "stale":
            assert all(c["status"] == "fresh" for c in info.children)
            assert all(c["code"] in {"OBS-047", "ADR-LINEAGE-PILOT"} for c in info.changes), info.changes
            review_document(j, oid, actor="ChatGPT", reason="Review bounded lineage adoption and receipt audit",
                            expected_head=r.head)
        assert inspect(r, oid).status == "fresh"
    check(r)
    for e in entries(root)[96:]:
        print("NATIVE_LINEAGE_ADOPTION=" + json.dumps({"path": e.path.name, "raw": e.path.read_text()}), flush=True)
