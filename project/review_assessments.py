"""Review the newly registered scoped assessment observation."""
import json
import sys
from pathlib import Path
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect, review_document

root = Path(sys.argv[1])
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 104
    assert j.digest == "e4491dbfc560596a3a421581ac021640e910a0890d8af1ceb54badadb9f78c93"
    oid = resolve(r, "DOC-HANDOFF")
    info = inspect(r, oid)
    assert info.status == "stale" and not info.blockers
    assert all(c["status"] == "fresh" for c in info.children)
    assert len(info.changes) == 1 and info.changes[0]["code"] == "OBS-049"
    # This is a review of handoff prose and its changed observation selection,
    # not an endorsement or re-assessment of all requirement judgments.
    review_document(j, oid, actor="ChatGPT",
        reason="Review handoff after OBS-049 scoped baseline assessment evidence; unchanged guidance remains accurate; no acceptance of satisfaction judgments implied",
        expected_head=r.head)
    assert inspect(r, oid).status == "fresh"
    check(r)
    assert len(r.query_result(resolve(r,"ASSESSMENTS-FRESH"))["members"]) == 23
    for e in entries(root)[104:]:
        print("ASSESSMENT_REVIEW_ENTRY="+json.dumps({"path":e.path.name,"raw":e.path.read_text()}),flush=True)
