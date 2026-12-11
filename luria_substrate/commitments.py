"""Project-level commitment scheme, not a new kernel kind or inheritance.

Principles, guidelines, decisions, goals and requirements already express
commitments. Discover them under their existing identities. COMMITMENT is
the residual structural type for undertakings without a more specific type.
Standing describes adoption, not truth, fulfillment or evidence strength.
"""
from .journal import JournalError

TYPE = "COMMITMENT"
TYPES = ("PRINCIPLE", "GUIDELINE", "DECISION", "GOAL", "REQUIREMENT", TYPE)
ORIGIN = "commitment-origin"
GROUNDS = "commitment-reference"


def install(tx, record):
    desc = record.resolve("description")
    def described(body):
        return {"properties": {desc: body}} if desc else {}
    condition = record.resolve("promotion-condition")
    typ = tx.define_type(code=TYPE, closed=True,
                         fields=[condition] if condition else [],
                         standing_vocabulary=record.resolve("record-standing"),
                         require_standing=True, **described(
        "An independently addressable undertaking not better represented by a specialized commitment type. Standing is not fulfillment."))
    origin = tx.define_predicate(code=ORIGIN, source_types=[typ],
                                 target_types=[record.resolve("SOURCE")],
                                 **described("Attribution of a general undertaking to its source."))
    targets = [record.resolve(c) for c in TYPES[:-1] if record.resolve(c)] + [typ]
    grounds = tx.define_predicate(code=GROUNDS, target_types=targets,
                                  **described("Explicit reference to a commitment motivating or contextualizing the source; neither evidence of fulfillment nor automatic adoption."))
    return {"type": typ, "origin": origin, "reference": grounds}


def inventory(record):
    """One coherent read; preserve identity and specialized type."""
    with record.snapshot():
        result = []
        for code in TYPES:
            typ = record.resolve(code)
            if typ is None:
                continue
            for _, oid in record.lookup("type_members", (typ,)):
                v = record.get(oid)
                if v.data["withdrawn"]:
                    continue
                standing = v.data["standing"]
                result.append({"id": oid, "code": v.data["code"], "type": code,
                               "revision": v.number, "commit": v.commit,
                               "standing": record.get(standing).data["code"] if standing else None,
                               "superseded": bool(v.data["successors"])})
        return sorted(result, key=lambda x: (x["type"], x["code"] or x["id"]))


def validate_commitments(record):
    typ = record.resolve(TYPE)
    if typ is None:
        return
    origin = record.resolve(ORIGIN)
    if origin is None or record.resolve(GROUNDS) is None:
        raise JournalError("incomplete commitment scheme")
    for _, oid in record.lookup("type_members", (typ,)):
        v = record.get(oid)
        if v.data["withdrawn"]:
            continue
        if v.kind != "composition" or not v.data["code"]:
            raise JournalError("commitment requires coded composition")
        if not record.realize(oid).text.startswith("\n## "):
            raise JournalError("commitment requires readable heading")
        if not record.lookup("outgoing", (oid, origin)):
            raise JournalError("commitment needs attributed origin")
        if v.data["standing"] in (record.resolve("Proposed"), record.resolve("Deferred")):
            condition = v.data["properties"].get(record.resolve("promotion-condition"))
            if not isinstance(condition, str) or not condition.strip():
                raise JournalError("provisional commitment needs promotion condition")
