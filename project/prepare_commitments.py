"""Install the bounded commitment scheme after CI pilot native head 83."""
import json
import sys
from pathlib import Path

from luria_substrate import Placement
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve

with Journal(Path(sys.argv[1]), validate=check) as j:
    r = j.record
    assert r.head == 83
    t = r.transaction(actor="ChatGPT", reason="Owner requests general commitment scheme; preserve existing specialized commitment identities")
    # Native project ontology, authored through the existing generic API.
    desc = resolve(r, "description")
    typ = t.define_type(code="COMMITMENT", closed=True,
                        fields=[resolve(r, "promotion-condition")],
                        standing_vocabulary=resolve(r, "record-standing"),
                        require_standing=True,
                        properties={desc: "An independently addressable undertaking not better represented by a specialized commitment type. Standing is not fulfillment."})
    origin = t.define_predicate(code="commitment-origin", source_types=[typ],
                                target_types=[resolve(r, "SOURCE")],
                                properties={desc: "Attributed source of a general undertaking."})
    reference = t.define_predicate(code="commitment-reference",
        target_types=[resolve(r, code) for code in ("PRINCIPLE", "GUIDELINE", "DECISION", "GOAL", "REQUIREMENT")] + [typ],
        properties={desc: "Reference to a commitment motivating or contextualizing the source; not evidence of fulfillment or automatic adoption."})
    scheme = {"type": typ, "origin": origin, "reference": reference}
    body = ("\n## Preserve verification coverage during CI optimization\n\n"
            "For the #97 optimization, maintain accessible accounting of the existing verification "
            "obligations and test identities. Distinguish runner changes from changes in coverage, "
            "environment and cadence. Investigate an unknown test rationale rather than assuming "
            "it can safely be discarded. Document deliberate verification policy changes and their "
            "risk; do not infer equivalent confidence from green status alone. This undertaking "
            "does not require retaining every existing test or running every suite on every PR.\n")
    f = t.fragment(body, authors=["ChatGPT"])
    c = t.composition([Placement.slice(f, 0, len(body))], code="COMMITMENT-001",
                      type_id=scheme["type"], standing=resolve(r, "Active"))
    s = t.create(code="SRC-VERIFICATION-COMMITMENT", type_id=resolve(r, "SOURCE"),
                 properties={resolve(r, "source-locator"): "https://github.com/dmarx/luria-substrate/issues/98",
                             resolve(r, "source-title"): "Owner-directed test justification and coverage accounting discussion"})
    t.relate(c, scheme["origin"], s)
    for code in ("DP-013", "DP-014", "GL-016", "REQ-002"):
        t.relate(c, scheme["reference"], resolve(r, code))
    t.relate(resolve(r, "PROTOCOL-CI-LATENCY"), scheme["reference"], c)
    j.append(t)
    assert r.get(c).data["type_id"] == typ
    assert r.lookup("outgoing", (c, origin))
    print("NATIVE_COMMITMENT_84="+json.dumps((Path(sys.argv[1])/"000084.json").read_text()))
