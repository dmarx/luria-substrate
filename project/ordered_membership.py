"""Project-only #129/#130 pilot: ordered authored term fields and group counts.

Raw occurrences and eligible membership have different semantics. In
particular an inadmissible first value cannot promote the next authored
value to first. The vocabulary is a declared set, not an authored ordering.
"""
from dataclasses import dataclass
import json

from luria_substrate.kernel import Collection, AccessPath, Domain, Operator
from luria_substrate.native import _id, canonical
from luria_substrate.review_facts import current


@dataclass(frozen=True)
class Membership:
    member_type: str
    field: str
    vocabulary: str

    def __post_init__(self):
        for value in (self.member_type, self.field, self.vocabulary):
            _id(value)


def membership_plan(spec):
    version = canonical(["ordered-membership-v1", spec.member_type,
                         spec.field, spec.vocabulary])
    collections, paths, operators = [], [], []

    def add(name, arity, reads, evaluate, domain=None, **indexes):
        collections.append(Collection(name, arity))
        paths.extend(AccessPath(path, name, cols) for path, cols in indexes.items())
        operators.append(Operator(name, name, reads, evaluate, domain, version))

    def live(reader, oid, kind):
        return (oid, kind) in reader.lookup("ontology_live_of", (oid,))

    def schema(key, reader):
        rows = reader.lookup("definition_of", (spec.field,))
        definition = json.loads(next(iter(rows))[2]) if rows else {}
        compatible = (definition.get("many") is True
                      and definition.get("value_type") == "term"
                      and definition.get("vocabulary") == spec.vocabulary)
        checks = [live(reader, oid, kind) for oid, kind in (
            (spec.field, "field"), (spec.member_type, "type"),
            (spec.vocabulary, "vocabulary"))]
        return {("ok" if compatible and all(checks) else "blocked",)}

    add("mv_status", 1, ("definition_of", "ontology_live_of"), schema, mv_state=())

    def enabled(reader):
        return ("ok",) in reader.lookup("mv_state")

    members = Domain("type_members", (spec.member_type,), (1,))

    def authored(key, reader):
        oid, = key
        obj = current(reader, oid)
        if not enabled(reader) or not obj or obj["data"]["withdrawn"]:
            return set()
        properties = obj["data"]["properties"]
        if spec.field not in properties:
            return {(oid, "missing", -1, "")}
        value = properties[spec.field]
        if type(value) is not list:
            return {(oid, "invalid-shape", -1, canonical(value))}
        if not value:
            return {(oid, "empty", -1, "")}
        return {(oid, "occurrence", i, canonical(v)) for i, v in enumerate(value)}

    add("mv_authored", 4, ("mv_state", "current_of"), authored, members, mv_authored_of=(0,))

    def universe(key, reader):
        if not enabled(reader):
            return set()
        # The native vocabulary definition is a set, not an ordered list
        # of presentation labels. Keep the declared live empty groups.
        return {(term,) for _, term in reader.lookup("vocabulary_members", (spec.vocabulary,))
                if live(reader, term, "term")}

    add("mv_group", 1, ("mv_state", "vocabulary_members", "ontology_live_of"),
        universe, mv_group_all=(), mv_group_of=(0,))

    def eligible(key, reader):
        oid, = key
        result = set()
        for _, status, i, raw in reader.lookup("mv_authored_of", key):
            if status != "occurrence":
                continue
            value = json.loads(raw)
            if type(value) is str and (value,) in reader.lookup("mv_group_of", (value,)):
                result.add((oid, i, value))
        return result

    add("mv_eligible", 3, ("mv_authored_of", "mv_group_of"), eligible,
        members, mv_eligible_of=(0,))

    def membership(key, reader):
        # Distinct membership is different from occurrences. Only position
        # zero can support primary membership, even if it is ineligible.
        return {(term, oid, "any") for oid, _, term in reader.lookup("mv_eligible_of", key)} | {
            (term, oid, "first") for oid, i, term in reader.lookup("mv_eligible_of", key) if i == 0}

    add("mv_membership", 3, ("mv_eligible_of",), membership, members,
        mv_members_of=(0,))

    def counts(key, reader):
        term, = key
        rows = reader.lookup("mv_members_of", key)
        return {(term, sum(mode == "any" for _, _, mode in rows),
                 sum(mode == "first" for _, _, mode in rows))}

    add("mv_count", 3, ("mv_members_of",), counts,
        Domain("mv_group_all", (), (0,)), mv_count_of=(0,))
    return dict(collections=collections, paths=paths, operators=operators)
