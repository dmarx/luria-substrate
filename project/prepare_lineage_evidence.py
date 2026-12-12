"""Record executed lineage and CI scope evidence in a coordinated native journal."""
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
    assert r.head == 94
    tx = r.transaction(actor="ChatGPT", reason="Register verified lineage pilot and measured CI parity scope evidence")
    def source(code, title, locator):
        return tx.create(code=code, type_id=r.resolve("SOURCE"), properties={
            r.resolve("source-title"): title, r.resolve("source-locator"): locator})
    def body(code, title, text, typ, **kw):
        text = "\n## " + title + "\n\n" + text + "\n"
        f = tx.fragment(text, authors=["ChatGPT"])
        return tx.composition([Placement.slice(f, 0, len(text))],
                              code=code, type_id=r.resolve(typ), **kw)
    lineage = source("SRC-LINEAGE-EXPERIMENT", "Counterfactual lineage pilot with explicit dispositions",
                     "https://github.com/dmarx/luria-substrate/actions/runs/48948019945")
    combined = source("SRC-LINEAGE-COMBINED-CI", "Lineage and targeted parity combined checks",
                      "https://github.com/dmarx/luria-substrate/actions/runs/48949924028")
    ci = source("SRC-TARGETED-PARITY-CI", "Same-commit measured targeted parity comparison",
                "https://github.com/dmarx/luria-substrate/blob/5c7d79374593a2a2ac709f76397d60a6eb80c9df/reports/ci-parity-scope-pilot.json")
    owner = r.resolve("SRC-LINEAGE-PILOT-AUTHORITY")
    protocol = r.resolve("PROTOCOL-LINEAGE-RECONCILIATION")
    experiment = body("EXPERIMENT-LINEAGE-001", "Bounded sequential reconciliation and counterfactual fork",
        "The registered protocol was exercised on disposable synthetic journals. Four reconciliation and seven interchange tests passed in run 48947841317. "
        "Run 48948019945 preserved the original four-entry lineage, forked at its first transaction identity and exact digest, omitted or substituted the intervention, rejected unreviewed conflicting descendants without mutation, and recorded all three source suffix dispositions per arm. "
        "The declared existence/code queries found the baseline and independent descendant in all three final lineages; the intervention was absent in the omission arm and had code ALTERNATIVE-OUTCOME in the substitution arm. The original code was DEPENDENT-OUTCOME. Both arms reopened with exact tested facts and receipt accounting.",
        "EXPERIMENT", properties={r.resolve("protocol-revision"): [protocol, r.get(protocol).number],
        r.resolve("experiment-run"): {"source": "https://github.com/dmarx/luria-substrate/actions/runs/48948019945",
        "code_ref": "58306aa0a8e8c5b4913fdb6f2f731898dd995503",
        "parameters": {"arms": ["original", "omission", "substitution"], "outcome_queries": ["baseline", "intervention", "independent"],
                       "source_head": 4, "integration_receipts": 6, "sequential_test_run": "48947841317"},
        "registration": "PROTOCOL-LINEAGE-RECONCILIATION at native head 94",
        "departures": ["Only plain untyped entity creations and code revisions supported.",
            "Revision-bearing and other unsupported commands explicitly omitted rather than translated.",
            "No claim of general causal inference or full semantic reconciliation.",
            "Real #72 history scope remains the earlier bounded reviewed recovery PR #93, not a new generic replay.",
            "Receipt integrity was subsequently strengthened; this evidence refers to the original successful experiment run."]}})
    tx.relate(experiment, r.resolve("executed-under"), protocol)
    obs = body("OBS-045", "Reviewed counterfactual branches preserve source history and distinguish blocked outcomes",
        "In the synthetic experiment, both alternative arms blocked the dependent edit until explicit review; the independent creation could not bypass the missing disposition. "
        "Omission retained no intervention entity; substitution produced ALTERNATIVE-OUTCOME. Both retained the baseline and independent entity, all six source receipts were accounted for, and the original bytes remained unchanged. "
        "The prior sequential fixture also exercised source-parent review, stale leases, timestamp inversion, collision, omission and pinned capture refusal. These observations support bounded reviewed application, not general merge or causal inference.",
        "OBSERVATION", standing=r.resolve("Active"))
    tx.relate(obs, r.resolve("evidence"), lineage)
    tx.relate(obs, r.resolve("evidence"), combined)
    tx.relate(obs, r.resolve("interprets-experiment"), experiment)
    ci_obs = body("OBS-046", "Targeted upstream parity removes duplicate PR test execution",
        "At commit c91a3f87985f39f1c3e7b7c95448acaa23b58b92, targeted parity passed 24 tests with no skips and real upstream sample import/reopen in 34 seconds workflow elapsed (31 job, 10 test step). "
        "The full control passed 175 tests with 3 optional skips in 374 seconds elapsed (371 job, 354 test step). Standalone discovery located 22 upstream-dependent skips within the five registered modules; the full standalone matrix passed in 181 seconds. "
        "The final PR #107 parity passed in 28 seconds; main post-merge CI passed. The full upstream-enabled suite remains nightly/manual. "
        "Single separate-runner measurements are not statistical performance estimates. The audit covers explicit unittest skip conventions, not arbitrary environment interactions or independent exact JUnit ID comparison. The pilot was registered in issue #97 before execution and the evidence is retained in reports/ci-parity-scope-pilot.json; native registration is retrospective to avoid competing journal heads.",
        "OBSERVATION", standing=r.resolve("Active"))
    tx.relate(ci_obs, r.resolve("evidence"), ci)
    j.append(tx)
    for code in ("PASS-AUTHORITY", "DOC-REQUIREMENTS", "DOC-HANDOFF"):
        oid = r.resolve(code)
        info = inspect(r, oid)
        print("LINEAGE_EVIDENCE_REVIEW=" + json.dumps({"code": code, "status": info.status,
              "changes": info.changes, "children": info.children, "blockers": info.blockers}), flush=True)
        if info.status == "stale":
            assert all(c["status"] == "fresh" for c in info.children)
            assert all(c["code"] in {"OBS-045", "OBS-046"} for c in info.changes), info.changes
            review_document(j, oid, actor="ChatGPT", reason="Review new scoped lineage and CI observations",
                            expected_head=r.head)
        assert inspect(r, oid).status == "fresh"
    check(r)
    for e in entries(root)[94:]:
        print("NATIVE_LINEAGE_EVIDENCE=" + json.dumps({"path": e.path.name, "raw": e.path.read_text()}), flush=True)
