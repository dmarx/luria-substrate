"""Project goal and requirement pilot; assessments are evidence, not adoption.

Native identities, standing and revision history remain authoritative.
Read-time assessment inquiry is intentionally separate from the kernel.
"""
import json

from .journal import JournalError
from .native import InvalidMutation

GOAL = "GOAL"
REQ = "REQUIREMENT"
ASSESS = "REQUIREMENT-ASSESSMENT"
CRITERIA = "acceptance-criteria"
PAYLOAD = "satisfaction-assessment"
MOTIVATES = "motivated-by-goal"
ASSESSES = "assesses-requirement"
EVIDENCE = "assessment-evidence"
OUTCOMES = ("unsatisfied", "partially-satisfied", "demonstrated-satisfied")


def install(tx, record):
    desc = record.resolve("description")
    def described(text):
        return {"properties": {desc: text}} if desc else {}
    standing = record.resolve("record-standing")
    criteria = tx.define_field("json", code=CRITERIA, **described(
        "Nonempty list of assessable acceptance criteria for the requirement."))
    payload = tx.define_field("json", code=PAYLOAD, **described(
        "Exact requirement and observation revision pins, assessed outcome and rationale."))
    goal = tx.define_type(code=GOAL, closed=True, standing_vocabulary=standing,
                          require_standing=True, **described("Desired future project state; commitment is independent of realization."))
    req = tx.define_type(code=REQ, fields=[criteria], required=[criteria], closed=True,
                         standing_vocabulary=standing, require_standing=True,
                         **described("Required capability with explicit acceptance criteria; adoption is not satisfaction."))
    assess = tx.define_type(code=ASSESS, fields=[payload], required=[payload], closed=True,
                            **described("Independently attributed assessment of an exact historical requirement revision."))
    motivates = tx.define_predicate(code=MOTIVATES, source_types=[req], target_types=[goal],
                                    **described("Requirement contributes to a desired future state."))
    assesses = tx.define_predicate(code=ASSESSES, source_types=[assess], target_types=[req],
                                   **described("Identity-level discovery of an assessment's requirement."))
    evidence = tx.define_predicate(code=EVIDENCE, source_types=[assess],
                                   target_types=[record.resolve("OBSERVATION")],
                                   **described("Observation relied upon by a satisfaction assessment; exact pin is in the assessment."))
    return dict(goal=goal, req=req, assess=assess, criteria=criteria, payload=payload,
                motivates=motivates, assesses=assesses, evidence=evidence)


def _members(r, code):
    typ = r.resolve(code)
    return {oid for _, oid in r.lookup("type_members", (typ,))} if typ else set()


def _targets(r, oid, pred):
    return {target for _, _, target in r.lookup("outgoing", (oid, r.resolve(pred)))}


def _pin(r, pin, typ, before):
    if (type(pin) is not list or len(pin) != 2 or type(pin[0]) is not str
            or type(pin[1]) is not int or pin[1] < 1):
        raise JournalError("invalid assessment revision pin")
    try:
        v = r.revision(*pin)
    except (InvalidMutation, ValueError, KeyError) as exc:
        raise JournalError("unknown assessment revision pin") from exc
    if (v is None or v.kind != "composition" or v.data["type_id"] != r.resolve(typ)
            or v.data["withdrawn"] or v.commit >= before):
        raise JournalError("assessment pin must refer to earlier available typed material")
    return v


def _assessment_ids(r):
    """Include withdrawn and reclassified assessments, unlike live membership.

    This bounded read-time inquiry scans immutable revision rows; no new
    maintained index or physical schema is introduced.
    """
    typ = r.resolve(ASSESS)
    if typ is None:
        return set()
    return {oid for oid, _, _, raw in r.facts("revision")
            if json.loads(raw).get("type_id") == typ}


def _assessment(r, v):
    first = r.revision(v.id, 1)
    if (first.kind != "composition" or first.data["type_id"] != r.resolve(ASSESS)
            or v.data["type_id"] != first.data["type_id"]
            or first.data["properties"] != v.data["properties"]
            or first.data["text"] != v.data["text"]):
        raise JournalError("assessment provenance cannot be rewritten; append another assessment")
    p = first.data["properties"].get(r.resolve(PAYLOAD))
    if (type(p) is not dict or set(p) != {"requirement", "evidence", "outcome", "rationale"}
            or p["outcome"] not in OUTCOMES or type(p["rationale"]) is not str
            or not p["rationale"].strip() or type(p["evidence"]) is not list):
        raise JournalError("invalid satisfaction assessment")
    req = _pin(r, p["requirement"], REQ, first.commit)
    ev = [_pin(r, pin, "OBSERVATION", first.commit) for pin in p["evidence"]]
    if len({x.id for x in ev}) != len(ev):
        raise JournalError("duplicate assessment evidence")
    if p["outcome"] != "unsatisfied" and not ev:
        raise JournalError("positive assessment requires evidence")
    if _targets(r, v.id, ASSESSES) != {req.id} or _targets(r, v.id, EVIDENCE) != {x.id for x in ev}:
        raise JournalError("assessment edges disagree with revision pins")
    return p, req, ev


def validate_requirements(r):
    if r.resolve(REQ) is None:
        return
    for typ in (GOAL, REQ):
        for oid in _members(r, typ):
            v = r.get(oid)
            if v.data["withdrawn"]:
                continue
            if v.kind != "composition" or not v.data["code"]:
                raise JournalError("goal pilot requires coded compositions")
            if typ == REQ:
                criteria = v.data["properties"].get(r.resolve(CRITERIA))
                if (type(criteria) is not list or not criteria or
                        any(type(c) is not str or not c.strip() for c in criteria)):
                    raise JournalError("requirement needs explicit acceptance criteria")
                if not _targets(r, oid, MOTIVATES):
                    raise JournalError("requirement needs motivating goal")
    for oid in _assessment_ids(r):
        _assessment(r, r.get(oid))


def inspect(r, oid):
    """Return standing separately from latest assessment and its freshness.

    Historical assessments remain available via their own identities.
    Concurrent assessments at the same commit are all reported, not ranked.
    """
    with r.snapshot():
        v = r.get(oid)
        if v is None or v.data["type_id"] != r.resolve(REQ) or v.data["withdrawn"]:
            raise JournalError("expected live requirement")
        reports = []
        for aid in sorted(_assessment_ids(r)):
            a = r.get(aid)
            p, req, ev = _assessment(r, a)
            if req.id != oid:
                continue
            first = r.revision(aid, 1)
            attribution = r.commit_info(first.commit)
            stale = any(r.get(x.id).number != x.number or r.get(x.id).data["withdrawn"]
                        for x in [req] + ev)
            reports.append(dict(id=aid, code=a.data["code"], commit=first.commit,
                                current_revision=a.number, last_changed=a.commit,
                                actor=attribution.actor, reason=attribution.reason,
                                recorded_at=attribution.recorded_at,
                                withdrawn=a.data["withdrawn"],
                                freshness="withdrawn" if a.data["withdrawn"] else
                                    "stale" if stale else "current", **p))
        latest = max((x["commit"] for x in reports), default=None)
        newest = [x for x in reports if x["commit"] == latest]
        outcomes = {x["outcome"] for x in newest}
        satisfaction = ("not-assessed" if not newest else
                        "questionable" if len(outcomes) != 1 or
                        any(x["freshness"] != "current" for x in newest) else
                        newest[0]["outcome"])
        standing = v.data["standing"]
        return {"code":v.data["code"], "revision":v.number,
                "commitment":r.get(standing).data["code"] if standing else None,
                "criteria":v.data["properties"][r.resolve(CRITERIA)],
                "goals":sorted(_targets(r, oid, MOTIVATES)),
                "assessments":reports,
                "latest":newest,
                "satisfaction":satisfaction}
