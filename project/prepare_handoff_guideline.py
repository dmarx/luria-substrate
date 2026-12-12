"""Register owner-directed handoff guideline and scoped defect discovery."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal
from luria_substrate.project_record import check

root = Path(sys.argv[1])
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 88
    tx = r.transaction(actor="ChatGPT", reason="Adopt owner-directed executive-function-preserving handoffs and record interchange regression discovery")
    def source(code, title, url):
        return tx.create(code=code, type_id=r.resolve("SOURCE"), properties={
            r.resolve("source-locator"): url, r.resolve("source-title"): title})
    def composition(code, title, body, typ, **kw):
        text = "\n## " + title + "\n\n" + body + "\n"
        fragment = tx.fragment(text, authors=["ChatGPT"])
        return tx.composition([Placement.slice(fragment, 0, len(text))],
                              code=code, type_id=typ, **kw)
    origin = source("SRC-HANDOFF-GUIDELINE", "Owner direction to adopt executive-function-preserving handoffs",
                    "https://github.com/dmarx/luria-substrate/issues/86#issuecomment-7646482706")
    guideline = composition("GL-019", "Preserve executive function in handoffs",
        "End substantive collaborator replies with a concise, self-contained handoff: what changed or was learned, the current state including any blocker or uncertainty, and the next concrete action with an explicit indication of whether the recipient needs to act. Link the relevant durable artifact when useful. Keep the handoff proportional and actionable; do not repeat the report or require the recipient to reconstruct context from earlier turns. Distinguish completed work from pending work. This is a collaboration guideline, not a claim about a person's cognitive state.",
        r.get(r.resolve("GL-018")).data["type_id"], standing=r.resolve("Active"),
        properties={"548d7cca-31de-4fe2-a9a9-a1892e16dc7b": True})
    tx.relate(guideline, "dca5e000-0000-4000-8000-000000000011", origin)
    tx.relate(guideline, "dca5e000-0000-4000-8000-000000000013", r.resolve("DP-013"))
    tx.relate(guideline, "dca5e000-0000-4000-8000-000000000013", r.resolve("DP-001"))
    evidence = source("SRC-HISTORY-INTERCHANGE-REGRESSION", "Baseline compatibility CI: six interchange tests unsuccessful",
                      "https://github.com/dmarx/luria-substrate/actions/runs/48942209366")
    obs = composition("OBS-042", "V2 interchange requires explicit parent identity",
        "After the format-2 journal pilot, the existing interchange suite had five errors and one assertion failure. The baseline run rejected noninitial changesets because the reader passed a parent digest without a parent UUID into the envelope decoder. Checkpoint restoration has the same missing argument. A repair and adversarial regression cases are committed at 89e36ed9712d22e8f8eb7c955899c1b0d506b926; this observation records the discovered defect, not a verified repair or cutover authorization.",
        r.get(r.resolve("OBS-041")).data["type_id"], standing=r.resolve("Active"))
    tx.relate(obs, r.resolve("evidence"), evidence)
    j.append(tx)
    print("NATIVE_HANDOFF_89=" + json.dumps((root / "000089.json").read_text()))
