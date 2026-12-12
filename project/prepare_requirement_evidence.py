"""Complete provenance and record the bounded requirement inquiry pilot."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check
from luria_substrate.requirements import inspect as inspect_requirement
from luria_substrate.documentation import inspect, review_document

root = Path(sys.argv[1])
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 98
    tx = r.transaction(actor="ChatGPT", reason="Complete requirement pilot provenance and record verified assessment lifecycle behavior")
    def source(code, title, locator):
        return tx.create(code=code, type_id=r.resolve("SOURCE"), properties={
            r.resolve("source-title"): title, r.resolve("source-locator"): locator})
    def link(a, p, b):
        assert a and p and b
        if b not in {target for _, _, target in r.lookup("outgoing", (a, p))}:
            tx.relate(a, p, b)
    origin = r.resolve("origin")
    for code, sources in (
        ("GOAL-001", ("SRC-REQUIREMENTS-PILOT", "SRC-LOCAL-ADOPTION-DEFAULT")),
        ("REQ-001", ("SRC-REQUIREMENTS-PILOT", "SRC-LOCAL-ADOPTION-DEFAULT")),
        ("GOAL-002", ("SRC-RUNTIME-INDEPENDENCE",)),
        ("REQ-002", ("SRC-RUNTIME-INDEPENDENCE",)),
    ):
        for s in sources:
            link(r.resolve(code), origin, r.resolve(s))
    work = source("SRC-ONTOLOGY-CONSTRAINT-WORK", "Owner ontology constraint proposal and dictionary completeness work item",
                  "https://github.com/dmarx/luria-substrate/issues/88")
    tx.relate(r.resolve("REQ-001"), origin, work)
    fail = source("SRC-ASSESSMENT-LIFECYCLE-DEFECT", "Assessment lifecycle regression counterexamples",
                  "https://github.com/dmarx/luria-substrate/actions/runs/48991566247")
    passed = source("SRC-ASSESSMENT-LIFECYCLE-VERIFICATION", "Corrected assessment lifecycle and native inquiry",
                    "https://github.com/dmarx/luria-substrate/actions/runs/48991784423")
    body = ("\n## Requirement assessment order and withdrawal must not silently resurrect verdicts\n\n"
            "Run 48991566247 reproduced two failures: a cosmetic rename reordered the latest assessment and withdrawing a newer assessment resurrected an older positive verdict. "
            "Run 48991784423 passed the corrected tests, including conflicting same-commit assessments, immutable verdict payload, introducing actor, stale evidence and requirement revisions, unrelated edits, and invalid pins. "
            "The query now orders by original publication commit and retains withdrawn assessments; ambiguous, stale or withdrawn latest results are questionable. "
            "At native head 98 both active requirements were unassessed, with zero contract findings or migration obligations. "
            "The pilot uses a read-time revision scan, not a maintained native query index. No assessment of REQ-001 or REQ-002 satisfaction, wholesale document migration or prioritization rule is implied.\n")
    f = tx.fragment(body, authors=["ChatGPT"])
    obs = tx.composition([Placement.slice(f, 0, len(body))], code="OBS-048",
                         type_id=r.resolve("OBSERVATION"), standing=r.resolve("Active"))
    for source_id in (fail, passed):
        tx.relate(obs, r.resolve("evidence"), source_id)
    j.append(tx)
    for code in ("REQ-001", "REQ-002"):
        report = inspect_requirement(r, r.resolve(code))
        assert report["commitment"] == "Active" and report["satisfaction"] == "not-assessed"
    for code in ("PASS-AUTHORITY", "DOC-REQUIREMENTS", "DOC-HANDOFF"):
        oid = r.resolve(code)
        info = inspect(r, oid)
        print("REQ_REVIEW=" + json.dumps({"code": code, "status": info.status, "changes": info.changes,
             "children": info.children, "blockers": info.blockers}), flush=True)
        if info.status == "stale":
            assert all(c["status"] == "fresh" for c in info.children)
            assert all(c["code"] in {"OBS-048"} for c in info.changes), info.changes
            review_document(j, oid, actor="ChatGPT", reason="Review scoped assessment lifecycle observation",
                            expected_head=r.head)
        assert inspect(r, oid).status == "fresh"
    check(r)
    for e in entries(root)[98:]:
        print("NATIVE_REQUIREMENT_EVIDENCE=" + json.dumps({"path": e.path.name, "raw": e.path.read_text()}), flush=True)
