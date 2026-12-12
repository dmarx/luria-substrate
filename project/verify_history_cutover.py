"""Verify transported successor bytes, then prepare scoped native evidence and review."""
import json
import subprocess
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal, entries, _hash
from luria_substrate.project_record import check
from luria_substrate.documentation import inspect, review_document
from luria_substrate.columnar import logical_digest, rows

manifest = json.loads(Path("reports/history-migration-manifest.json").read_text())
root = Path(sys.argv[1])
chain = entries(root)
assert len(chain) == manifest["source_head"] == 89
for e, item in zip(chain, manifest["entries"]):
    assert e.digest == item["migrated_digest"]
    assert e.transaction_id == item["id"]
    old = subprocess.check_output(["git", "show", manifest["source_commit"] + ":record/transactions/" + e.path.name])
    assert _hash(old) == item["original_digest"]
    data = json.loads(old)
    assert all(data[k] == e.data[k] for k in ("actor", "reason", "expected_head", "commands"))
    assert data.get("recorded_at") == e.data["recorded_at"]
assert chain[-1].digest == manifest["successor_digest"]
with Journal(root, validate=check) as j:
    r = j.record
    assert logical_digest(rows(r)) == manifest["verified_logical_digests"]["json"]
    tx = r.transaction(actor="ChatGPT", reason="Register final successor equivalence evidence before adoption")
    source = tx.create(code="SRC-HISTORY-CUTOVER-VERIFICATION", type_id=r.resolve("SOURCE"), properties={
        r.resolve("source-locator"): manifest["verification_run"],
        r.resolve("source-title"): "Final historical successor journal equivalence run"})
    body = ("\n## Successor journal equivalence at head 89\n\n"
            "The corrected cutover run reconstructed all 89 transactions twice with identical outputs. "
            "The tested logical states agreed at every historical head in JSON, compact and interned storage. "
            "The first cutover run failed an extra byte-format assertion for legacy command JSON; eight entries "
            "required canonical reserialization, with exact decoded command equality and original bytes retained. "
            "The full original-to-successor digest crosswalk and attributed Git publication evidence are in "
            "reports/history-migration-manifest.json. Installed bytes were checked against every mapped digest "
            "and the archive. This observation records verified equivalence within the exercised checks, "
            "not exhaustive query equivalence or authorization to merge before full CI.\n")
    f = tx.fragment(body, authors=["ChatGPT"])
    obs = tx.composition([Placement.slice(f, 0, len(body))], code="OBS-043",
        type_id=r.get(r.resolve("OBS-041")).data["type_id"], standing=r.resolve("Active"))
    tx.relate(obs, r.resolve("evidence"), source)
    j.append(tx)
    for code in ("PASS-AUTHORITY", "DOC-REQUIREMENTS", "DOC-HANDOFF"):
        oid = r.resolve(code)
        info = inspect(r, oid)
        print("REVIEW_STATE=" + json.dumps({"code": code, "status": info.status,
             "changes": info.changes, "children": info.children, "blockers": info.blockers}), flush=True)
        if info.status == "stale":
            # The new observation is scoped and does not change the governing
            # requirements or shared authority passage. Review only this
            # explicitly inspected dependency state; never repin unrelated docs.
            assert code == "DOC-HANDOFF", (code, info.changes)
            assert all(c["status"] == "fresh" for c in info.children)
            review_document(j, oid, actor="ChatGPT",
                reason="Review handoff with verified history-migration and interchange evidence", expected_head=r.head)
        assert inspect(r, oid).status == "fresh"
    check(r)
    for e in entries(root)[89:]:
        print("NATIVE_CUTOVER_ENTRY=" + json.dumps({"path": e.path.name, "raw": e.path.read_text()}), flush=True)
