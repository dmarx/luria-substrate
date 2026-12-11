"""Span-level justification, distinct from source attribution.

A typed annotation carries an explanatory bridge and explicit reviewed
premise revision pins. Native justified-by edges support graph traversal.
No implicit semantic reanchor or premise revalidation.
"""
from .journal import JournalError
from .native import InvalidMutation
from .text import Selection

TYPE = "JUSTIFICATION-ANNOTATION"
LAYER = "justification"
PREDICATE = "justified-by"
TARGET_TYPES = ("DOCUMENTATION", "DOCUMENTATION-PASSAGE")
PREMISE_TYPES = ("PRINCIPLE", "GUIDELINE", "DECISION", "OBSERVATION")


def install(tx, record):
    typ = tx.define_type(code=TYPE, closed=True)
    layer = tx.create("term", code=LAYER)
    predicate = tx.define_predicate(code=PREDICATE, source_types=[typ],
                                    target_types=[record.resolve(x) for x in PREMISE_TYPES])
    return typ, layer, predicate


def _payload(record, rev):
    if rev.kind != "annotation" or rev.data["type_id"] != record.resolve(TYPE):
        raise JournalError("expected justification annotation")
    text = rev.data["text"]
    if text["layer"] != record.resolve(LAYER):
        raise JournalError("justification annotation must use justification layer")
    anchor = Selection(*text["selection"])
    target = record.revision(anchor.target, anchor.revision)
    if target.kind != "composition" or target.data["type_id"] not in {record.resolve(x) for x in TARGET_TYPES}:
        raise JournalError("justification must anchor a native documentation body")
    value = text["value"]
    if type(value) is not dict or set(value) != {"rationale", "premises"} or type(value["rationale"]) is not str or not value["rationale"].strip():
        raise JournalError("justification requires rationale and pinned premises")
    pins = value["premises"]
    if type(pins) is not list or not pins:
        raise JournalError("justification requires at least one premise revision")
    seen = set()
    for pin in pins:
        if type(pin) is not list or len(pin) != 2 or type(pin[0]) is not str or type(pin[1]) is not int or pin[1] <= 0 or pin[0] in seen:
            raise JournalError("invalid or duplicate justification premise pin")
        try:
            premise = record.revision(*pin)
        except (InvalidMutation, ValueError) as exc:
            raise JournalError("unknown justification premise revision") from exc
        if premise.commit > rev.commit or premise.kind != "composition" or premise.data["type_id"] not in {record.resolve(x) for x in PREMISE_TYPES} or premise.data["withdrawn"]:
            raise JournalError("justification premise must be available material at annotation revision")
        seen.add(pin[0])
    return anchor, value, seen


def validate_justifications(record):
    typ = record.resolve(TYPE)
    if typ is None:
        return
    pred = record.resolve(PREDICATE)
    for _, oid in record.lookup("type_members", (typ,)):
        rev = record.get(oid)
        anchor, _, seen = _payload(record, rev)
        edges = {target for _, _, target in record.lookup("outgoing", (oid, pred))}
        if edges != seen:
            raise JournalError("justification graph edges differ from pinned premises")
        # Every span premise participates in the existing document-level
        # review view. The reverse need not hold: other premises may apply
        # to the document as a whole.
        from .documentation import RELIANCE
        target = record.get(anchor.target)
        view = record.get(target.data["properties"][record.resolve(RELIANCE)])
        followed = {row[1] for row in view.data["realization"]["segments"] if row[2] == "follow"}
        if not seen <= followed:
            raise JournalError("span justification premise missing from document review")


def inspect(record, oid):
    with record.snapshot():
        rev = record.revision(oid)
        anchor, value, _ = _payload(record, rev)
        assessment = record.annotation_review(oid)
        premises = []
        for ident, number in value["premises"]:
            old = record.revision(ident, number)
            now = record.revision(ident)
            status = ("blocked" if now.data["withdrawn"] or now.data["successors"]
                      else "current" if now.number == number else "stale")
            premises.append({"id": ident, "code": old.data["code"] or ident,
                             "revision": number, "current_revision": now.number, "status": status})
        state = ("retired" if assessment.status == "retired" else
                 "blocked" if assessment.status == "blocked" or any(p["status"] == "blocked" for p in premises) else
                 "stale" if assessment.status != "current" or any(p["status"] != "current" for p in premises) else "current")
        return {"id": oid, "code": rev.data["code"] or oid, "revision": rev.number,
                "commit": rev.commit, "anchor": anchor.data(), "quote": list(record.read_selection(anchor)),
                "rationale": value["rationale"], "premises": premises, "status": state,
                "anchor_status": assessment.status,
                "candidate": assessment.candidate.data() if assessment.candidate else None}


def for_target(record, target):
    typ = record.resolve(TYPE)
    if typ is None:
        return ()
    return tuple(inspect(record, a.annotation) for a in record.annotation_reviews(target, layer=record.resolve(LAYER))
                 if record.get(a.annotation).data["type_id"] == typ and a.status != "retired")
