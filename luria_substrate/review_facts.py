"""Review observations over native revisions, with explicit tracked reads.

No project type codes, hidden policy callbacks, or automatic review.
These functions evaluate in the query operator's Reader. They return
facts with exact revision references, not claims of semantic approval.
"""
import json

from .native import InvalidMutation, _id
from .text import Selection, _map


def current(reader, oid):
    rows = reader.lookup("current_of", (oid,))
    if not rows:
        return None
    _, kind, revision, commit, raw = next(iter(rows))
    return {"id": oid, "kind": kind, "revision": revision, "commit": commit,
            "data": json.loads(raw)}


def ref(value):
    return {k: value[k] for k in ("id", "kind", "revision", "commit")}


def retired(data):
    return bool(data["withdrawn"] or data["successors"])


def anchor_fact(reader, annotation):
    """Exact placement continuity, independent of the read-time review API.

    Use immutable placement descriptors, not quote matching. No text bytes
    are needed to establish continuity of a structurally valid selection.
    The independent existing annotation_review API is a comparison oracle.
    """
    payload = annotation["data"]["text"]
    anchor = Selection(*payload["selection"])
    target = current(reader, anchor.target)
    layer = current(reader, payload["layer"])
    fact = {"anchor": anchor.data(), "target": ref(target), "layer": ref(layer),
            "status": None, "candidate": None}
    if retired(annotation["data"]):
        fact["status"] = "retired"
    elif retired(target["data"]) or retired(layer["data"]):
        fact["status"] = "blocked"
    elif target["revision"] == anchor.revision:
        fact["status"] = "current"
    elif target["kind"] != "composition":
        fact["status"] = "stale-unmapped"
    else:
        _, _, commit, raw = next(iter(reader.lookup("revision_of", (anchor.target, anchor.revision))))
        before = tuple(_map(json.loads(raw)["text"]["pieces"]))
        after = {s.placement: s for s in _map(target["data"]["text"]["pieces"])}
        result = []
        # Each original interval may split around inserted occurrences.
        # Reordering or losing an old placement is not exact continuity.
        for start, end in anchor.intervals:
            ranges = []
            for s in before:
                old = s.clip(start, end)
                if old is None:
                    continue
                new = after.get(old.placement)
                if (new is None or new.fragment != old.fragment
                        or not new.start <= old.start < old.end <= new.end):
                    fact["status"] = "stale-unmapped"
                    return fact
                a = new.output_start + old.start - new.start
                b = new.output_start + old.end - new.start
                if ((ranges and a < ranges[-1][1]) or
                        (not ranges and result and a < result[-1][1])):
                    fact["status"] = "stale-unmapped"
                    return fact
                if ranges and ranges[-1][1] == a:
                    ranges[-1] = (ranges[-1][0], b)
                else:
                    ranges.append((a, b))
            if not ranges:
                fact["status"] = "stale-unmapped"
                return fact
            result.extend(ranges)
        fact["status"] = "stale-mappable"
        fact["candidate"] = Selection(anchor.target, target["revision"], tuple(result)).data()
    return fact


def pin_fact(reader, annotation, key, predicate):
    """Explicitly selected annotation-value pin list, checked against edges.

    The caller's declarative query supplies the key and predicate identity.
    Unsupported/malformed values are observable blocked inputs; no
    convention is inferred from arbitrary annotation text.
    """
    value = annotation["data"]["text"]["value"]
    pins = value.get(key) if type(value) is dict else None
    edges = sorted(t for _, _, t in reader.lookup("outgoing", (annotation["id"], predicate)))
    pred = current(reader, predicate)
    fact = {"key": key, "predicate": ref(pred), "edges": edges, "pins": [],
            "status": "current", "error": None}
    def block(reason):
        fact["status"] = "blocked"
        fact["error"] = reason
        return fact

    if type(pins) is not list or not pins:
        return block("expected nonempty revision pin list")
    seen = set()
    for pin in pins:
        try:
            if type(pin) is not list or len(pin) != 2:
                raise InvalidMutation("invalid pin")
            oid = _id(pin[0])
            number = pin[1]
            if type(number) is not int or number <= 0 or oid in seen:
                raise InvalidMutation("invalid or duplicate pin")
        except InvalidMutation:
            return block("invalid or duplicate revision pin")
        seen.add(oid)
        rows = reader.lookup("revision_of", (oid, number))
        now = current(reader, oid)
        if not rows or now is None:
            return block("unavailable pinned revision")
        _, _, commit, raw = next(iter(rows))
        if commit > annotation["commit"] or retired(json.loads(raw)):
            return block("premise revision was not available for annotation")
        status = ("blocked" if retired(now["data"]) else
                  "current" if now["revision"] == number else "stale")
        fact["pins"].append({"id": oid, "revision": number, "commit": commit,
                             "current": ref(now), "status": status})
    if seen != set(edges):
        return block("asserted edges differ from revision pins")
    statuses = {p["status"] for p in fact["pins"]}
    fact["status"] = "blocked" if "blocked" in statuses else "stale" if "stale" in statuses else "current"
    if retired(annotation["data"]):
        fact["status"] = "retired"
    return fact
