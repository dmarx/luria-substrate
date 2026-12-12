"""Prepare the bounded, evidence-linked native successor adoption disposition."""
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
    assert r.head == 91
    tx = r.transaction(actor="ChatGPT", reason="Record final migration execution and bounded owner-authorized adoption disposition")
    def source(code, title, locator):
        return tx.create(code=code, type_id=r.resolve("SOURCE"), properties={
            r.resolve("source-title"): title, r.resolve("source-locator"): locator})
    def body(code, title, text, typ, **kw):
        text = "\n## " + title + "\n\n" + text + "\n"
        f = tx.fragment(text, authors=["ChatGPT"])
        return tx.composition([Placement.slice(f, 0, len(text))],
                              code=code, type_id=r.resolve(typ), **kw)
    owner = source("SRC-HISTORY-MIGRATION-AUTHORITY", "Owner authorization for bounded successor journal reconstruction",
                   "https://github.com/dmarx/luria-substrate/issues/86#issuecomment-7630969693")
    evidence = source("SRC-HISTORY-KERNEL-EQUIVALENCE", "Expanded full-prefix kernel equivalence and counterfeit checks",
                      "https://github.com/dmarx/luria-substrate/actions/runs/48944485538")
    protocol = r.resolve("PROTOCOL-HISTORY-MIGRATION")
    experiment = body("EXPERIMENT-HISTORY-MIGRATION-002", "Final successor migration equivalence",
        "The final 89-entry successor was independently reconstructed twice, and its installed bytes verified against the complete crosswalk and pinned source. "
        "A subsequent run independently checked the Git evidence and compared decoded fact, dependency, partition, contribution, access, search text, ordered commit and commit-time tables plus findings and obligations at all 89 heads for each of three storage formats. "
        "Counterfeit mapping, command and Git timestamp fixtures were rejected. No timing comparison or universal semantic equivalence is claimed.",
        "EXPERIMENT", properties={r.resolve("protocol-revision"): [protocol, r.get(protocol).number],
        r.resolve("experiment-run"): {"source": "https://github.com/dmarx/luria-substrate/actions/runs/48944485538",
        "code_ref": "61e1d2c818e7eed12f66e3cf10a27cff2ad8bcb0",
        "parameters": {"source_head": 89, "storage": ["json", "compact", "interned"],
                       "historical_comparisons": 267, "reconstruction_run": "48943152337",
                       "installed_verification_run": "48943708598"},
        "registration": "PROTOCOL-HISTORY-MIGRATION registered before transformation",
        "departures": ["Eight entries canonically reserialized; exact decoded commands equal and original bytes archived.",
            "Original pre-migration record was a protocol, not a separate ADR.",
            "Four search probes and decoded logical/kernel state comparisons are not exhaustive of all possible queries.",
            "Execution used two reconstructions in the same hosted process; not independent implementations.",
            "Git committer times are attributed proxies only; no native time backfill."]}})
    tx.relate(experiment, r.resolve("executed-under"), protocol)
    obs = body("OBS-044", "Expanded checks reject counterfeit history and preserve tested kernel state",
        "Run 48944485538 completed successfully: all 267 historical decoded kernel-state comparisons across JSON, compact and interned storage agreed, with equal findings and obligations at every head. "
        "A separate counterfeit fixture rejects a missing crosswalk, altered semantic content, or altered Git time even with recomputed hashes. "
        "The archive and installed successor digests are pinned in reports/history-migration-manifest.json. These checks supplement OBS-043, not a claim of exhaustive verification.",
        "OBSERVATION", standing=r.resolve("Active"))
    tx.relate(obs, r.resolve("evidence"), evidence)
    tx.relate(obs, r.resolve("interprets-experiment"), experiment)
    decision = body("ADR-HISTORY-V2", "Adopt the bounded verified successor journal",
        "Adopt the version-2 journal representation for this specific migration, subject to successful final PR #105 CI including upstream parity, and no intervening authoritative journal changes on main. "
        "The owner authorized a reconstructed successor rather than permanent overlay complexity; the original source at be024960976f046a03e71f146d70579989c9a78f and archive/history-pre-v2-89 remains retrievable. "
        "The authoritative migrated prefix has 89 entries, tip digest 09a071e0064aef86bc588e7b4d0791da24d3f3cbf11cf90fdbd1ae9c85821b51. "
        "Keep the full old/new digest and identity crosswalk and source evidence in reports/history-migration-manifest.json. "
        "No force push, Git history rewrite, fabricated recording times or change to semantic ordering. New journal publications record an explicit UTC time; legacy times are unknown. "
        "Stable UUID and original parent identity survive representation-only migration. Reapplication gets a new identity with source provenance; cross-representation changeset translation remains nonautomatic, and broader lineage support remains #87. "
        "This decision authorizes only the bounded successor on the verified evidence, not future journal rewrites. If a gate fails, do not merge. After adoption, rollback requires an explicit reviewed decision preserving both histories and any later transactions. "
        "The original decision was registered as a pre-migration protocol rather than a separate ADR; the retrospective disposition makes that departure explicit.",
        "DECISION", standing=r.resolve("Active"))
    tx.relate(decision, r.resolve("origin"), owner)
    tx.relate(decision, r.resolve("evidence"), evidence)
    tx.relate(decision, r.resolve("evidence"), r.resolve("SRC-HISTORY-CUTOVER-VERIFICATION"))
    tx.relate(decision, r.resolve("depends-on"), r.resolve("ADR-007"))
    tx.relate(decision, r.resolve("depends-on"), r.resolve("ADR-009"))
    j.append(tx)
    for code in ("PASS-AUTHORITY", "DOC-REQUIREMENTS", "DOC-HANDOFF"):
        oid = r.resolve(code)
        info = inspect(r, oid)
        print("ADOPTION_REVIEW=" + json.dumps({"code": code, "status": info.status,
              "changes": info.changes, "children": info.children, "blockers": info.blockers}), flush=True)
        if info.status == "stale":
            assert all(c["status"] == "fresh" for c in info.children)
            assert all(c["code"] in {"OBS-044", "ADR-HISTORY-V2"} for c in info.changes), info.changes
            review_document(j, oid, actor="ChatGPT", reason="Review scoped successor adoption evidence and decision",
                            expected_head=r.head)
        assert inspect(r, oid).status == "fresh"
    check(r)
    for e in entries(root)[91:]:
        print("NATIVE_ADOPTION_ENTRY=" + json.dumps({"path": e.path.name, "raw": e.path.read_text()}), flush=True)
