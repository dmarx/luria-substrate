"""Opt-in project protocol pilot; native objects remain the authority.

Identity edges support discovery; exact revision pins determine defect scope.
A defect is a review trigger, not a withdrawal of measurements or conclusions.
No scheduler or native storage-plan changes.
"""
from .journal import JournalError
from .native import InvalidMutation

PROTOCOL = "PROTOCOL"
EXPERIMENT = "EXPERIMENT"
DEFECT = "PROTOCOL-DEFECT"
PIN = "protocol-revision"
RUN = "experiment-run"
RATIONALE = "protocol-defect-reason"
USES = "executed-under"
REPORTS = "interprets-experiment"
AFFECTS = "defect-in-protocol"


def install(tx, record):
    pin = tx.define_field("json", code=PIN)
    run = tx.define_field("json", code=RUN)
    reason = tx.define_field("string", code=RATIONALE)
    protocol = tx.define_type(code=PROTOCOL, closed=True)
    experiment = tx.define_type(code=EXPERIMENT, fields=[pin, run],
                                required=[pin, run], closed=True)
    defect = tx.define_type(code=DEFECT, fields=[pin, reason],
                            required=[pin, reason], closed=True)
    uses = tx.define_predicate(code=USES, source_types=[experiment],
                               target_types=[protocol])
    reports = tx.define_predicate(code=REPORTS,
                                  source_types=[record.resolve("OBSERVATION")],
                                  target_types=[experiment])
    affects = tx.define_predicate(code=AFFECTS, source_types=[defect],
                                  target_types=[protocol])
    return dict(protocol=protocol, experiment=experiment, defect=defect,
                pin=pin, run=run, reason=reason, uses=uses, reports=reports,
                affects=affects)


def _members(record, code):
    typ = record.resolve(code)
    return {oid for _, oid in record.lookup("type_members", (typ,))} if typ else set()


def _targets(record, oid, predicate):
    return {target for _, _, target in
            record.lookup("outgoing", (oid, record.resolve(predicate)))}


def _pin(record, rev, predicate):
    pin = rev.data["properties"].get(record.resolve(PIN))
    if (type(pin) is not list or len(pin) != 2 or type(pin[0]) is not str
            or type(pin[1]) is not int or pin[1] < 1):
        raise JournalError("expected exact protocol identity and positive revision")
    try:
        historical = record.revision(*pin)
    except (InvalidMutation, ValueError, KeyError) as exc:
        raise JournalError("unknown protocol revision") from exc
    if (historical.kind != "composition"
            or historical.data["type_id"] != record.resolve(PROTOCOL)
            or historical.data["withdrawn"] or historical.commit >= rev.commit):
        raise JournalError("protocol pin must identify earlier available protocol material")
    if _targets(record, rev.id, predicate) != {pin[0]}:
        raise JournalError("protocol identity edge differs from historical pin")
    return tuple(pin)


def validate_protocols(record):
    if record.resolve(PROTOCOL) is None:
        return
    for kind in (PROTOCOL, EXPERIMENT, DEFECT):
        for oid in _members(record, kind):
            rev = record.get(oid)
            if rev.kind != "composition" or not rev.data["code"]:
                raise JournalError("protocol pilot requires coded compositions")
            if kind == PROTOCOL:
                continue
            if rev.data["withdrawn"]:
                continue
            _pin(record, rev, USES if kind == EXPERIMENT else AFFECTS)
            props = rev.data["properties"]
            if kind == EXPERIMENT:
                metadata = props[record.resolve(RUN)]
                required = {"source", "code_ref", "parameters", "registration", "departures"}
                if (type(metadata) is not dict or not required <= metadata.keys()
                        or any(type(metadata[k]) is not str or not metadata[k].strip()
                               for k in ("source", "code_ref", "registration"))
                        or type(metadata["parameters"]) is not dict
                        or type(metadata["departures"]) is not list):
                    raise JournalError("experiment requires execution provenance")
                # Execution identity is not a mutable interpretation. Corrections
                # belong in a separately attributed record, not a changed pin.
                first = record.revision(oid, 1)
                if first.data["properties"] != props:
                    raise JournalError("execution provenance cannot be rewritten")
            elif not props[record.resolve(RATIONALE)].strip():
                raise JournalError("defect requires scoped rationale")


def impact(record, defect):
    """Return exact affected executions and direct observations, not verdicts.

    Scope is a single explicit historical protocol revision. Transitive
    decision reliance and disposition tracking are outside this first pilot.
    """
    with record.snapshot():
        rev = record.get(defect)
        if (rev is None or rev.data["type_id"] != record.resolve(DEFECT)
                or rev.data["withdrawn"]):
            raise JournalError("expected live protocol defect")
        pin = _pin(record, rev, AFFECTS)
        experiments = sorted(oid for oid in _members(record, EXPERIMENT)
                             if not record.get(oid).data["withdrawn"]
                             and _pin(record, record.get(oid), USES) == pin)
        affected = set(experiments)
        observations = sorted(oid for oid in _members(record, "OBSERVATION")
                              if not record.get(oid).data["withdrawn"]
                              and _targets(record, oid, REPORTS) & affected)
        return {"protocol": list(pin), "experiments": experiments,
                "observations": observations}
