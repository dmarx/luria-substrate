"""Reflective ontology and review obligations over the native text plan.

Definitions are versioned objects, not DDL. Structural errors reject a
transaction; admissibility findings are maintained and optionally enforced.
Conceptual transformations are immutable historical events, not rewrites.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from uuid import uuid4

from .kernel import AccessPath, Collection, Domain, Operator
from .native import EDITABLE, KINDS, InvalidMutation, canonical, _id
from .text import TEXT_KINDS, Selection, TextRecord, TextTransaction

CONCEPTS = frozenset(("type", "field", "term", "predicate", "vocabulary"))
EXTRA_KINDS = frozenset(("vocabulary", "transformation", "migration_decision"))
VALUE_TYPES = frozenset(("json", "string", "integer", "number", "boolean",
                         "reference", "term"))
TRANSFORMATIONS = frozenset(("partition", "specialization", "factorization",
                             "fusion", "recomposition"))


def _definition(r, oid):
    rows = r.lookup("definition_of", (oid,))
    return json.loads(next(iter(rows))[2]) if rows else None


def _live(r, oid):
    return bool(r.lookup("ontology_live_of", (oid,)))


def _current(r, key):
    _, kind, number, _, payload = next(iter(r.lookup("current_of", key)))
    return kind, number, json.loads(payload)


def _definitions(key, r):
    kind, _, data = _current(r, key)
    if "ontology" in data:
        return {(key[0], kind, canonical(data["ontology"]))}
    return set()


def _live_objects(key, r):
    kind, _, data = _current(r, key)
    return {(key[0], kind)} if not data["withdrawn"] else set()


def _vocab(key, r):
    definition = _definition(r, key[0])
    return {(key[0], term) for term in definition["members"]} if definition else set()


def _member(r, vocabulary, term):
    return (vocabulary, term) in r.lookup("vocabulary_contains", (vocabulary, term))


def _matches(value, kind):
    t = type(value)
    return (kind == "json" or
            kind == "string" and t is str or
            kind == "integer" and t is int or
            kind == "number" and t in (int, float) or
            kind == "boolean" and t is bool or
            kind in ("reference", "term") and t is str)


def _assignment_rows(key, r):
    oid = key[0]
    if not _live(r, oid):
        return set()
    out = {(oid, "type", "", typ) for typ, _ in r.lookup("classification_of", key)}
    out |= {(oid, "standing", "", term) for term, _ in r.lookup("standing_of", key)}
    for _, field, encoded in r.lookup("properties_of", key):
        spec = _definition(r, field)
        if spec is None or spec["value_type"] != "term":
            continue
        value = json.loads(encoded)
        values = value if spec["many"] and isinstance(value, list) else [value]
        for term in values:
            if type(term) is str:
                # Retain assignments even when vocabulary membership is
                # invalid or the term is withdrawn.
                out.add((oid, "term", field, term))
    return out


def _findings(key, r):
    oid = key[0]
    if not _live(r, oid):
        return set()
    out = set()
    def add(rule, context, detail):
        out.add((rule, oid, context, detail))
    def check_vocab(vocab, term, context):
        if not _live(r, vocab):
            add("retired-vocabulary", context, vocab)
        if not _member(r, vocab, term):
            add("outside-vocabulary", context, term)
    fields = {f: json.loads(v) for _, f, v in r.lookup("properties_of", key)}
    types = r.lookup("classification_of", key)
    contract = None
    if types:
        typ, _ = next(iter(types))
        if not _live(r, typ):
            add("retired-type", typ, typ)
        contract = _definition(r, typ)
        if contract:
            for field in contract["required"]:
                if field not in fields:
                    add("required-field", typ, field)
            if contract["closed"]:
                for field in fields.keys() - set(contract["fields"]):
                    add("undeclared-field", typ, field)
    standing = r.lookup("standing_of", key)
    if standing:
        term, _ = next(iter(standing))
        if not _live(r, term):
            add("retired-standing", term, term)
        if contract and contract["standing_vocabulary"]:
            check_vocab(contract["standing_vocabulary"], term, "standing")
    elif contract and contract["require_standing"]:
        add("required-standing", typ, "")
    for field, value in fields.items():
        if not _live(r, field):
            add("retired-field", field, field)
        spec = _definition(r, field)
        if not spec:
            continue
        if spec["many"] and type(value) is not list:
            add("expected-list", field, "")
            continue
        values = value if spec["many"] else [value]
        for i, item in enumerate(values):
            if not _matches(item, spec["value_type"]):
                add("invalid-value-type", field, str(i))
                continue
            if spec["value_type"] in ("reference", "term"):
                kinds = r.lookup("ontology_identity_of", (item,))
                if not kinds:
                    add("unresolved-value", field, item)
                    continue
                if not _live(r, item):
                    add("retired-value", field, item)
                if spec["value_type"] == "term" and (item, "term") not in kinds:
                    add("wrong-value-kind", field, item)
                if spec["target_kind"] and (item, spec["target_kind"]) not in kinds:
                    add("wrong-value-kind", field, item)
                if spec["vocabulary"]:
                    check_vocab(spec["vocabulary"], item, field)
    # Endpoint contracts consume normalized facts, not the full object.
    for source, predicate, target, _ in r.lookup("relation_of", key):
        if not _live(r, predicate):
            add("retired-predicate", predicate, predicate)
        spec = _definition(r, predicate)
        if spec:
            for endpoint, side in ((source, "source"), (target, "target")):
                allowed = spec[side + "_types"]
                assigned = {t for t, _ in r.lookup("classification_of", (endpoint,))}
                if allowed is not None and not assigned.intersection(allowed):
                    add("inadmissible-" + side, predicate, endpoint)
                if not _live(r, endpoint):
                    add("retired-" + side, predicate, endpoint)
    return out


def _participants(key, r):
    d = _definition(r, key[0])
    return {(concept, key[0], side, number)
            for side in ("inputs", "outputs") for concept, number in d[side]}


def _migration_sources(key, r):
    d = _definition(r, key[0])
    if not d["review"]:
        return set()
    result = set()
    for concept, _ in d["inputs"]:
        (_, kind), = r.lookup("ontology_identity_of", (concept,))
        if kind not in ("type", "term"):
            continue
        candidates = [ref for ref in d["outputs"] if ref[0] != concept and
                      (ref[0], kind) in r.lookup("ontology_identity_of", (ref[0],))]
        result.add((concept, key[0], canonical(candidates)))
    return result


def _decisions(key, r):
    if not _live(r, key[0]):
        return set()
    d = _definition(r, key[0])
    return {(d["transformation"], d["subject"], d["axis"], d["field"],
             d["concept"], d["subject_revision"], key[0])}


def _obligations(key, r):
    out = set()
    for subject, axis, field, concept in r.lookup("assignments_of", key):
        for _, transformation, candidates in r.lookup("migration_sources_of", (concept,)):
            # Decisions are revision-pinned, not permanent exemptions.
            decisions = r.lookup("decisions_for", (transformation, subject, axis, field, concept))
            if decisions:
                _, number, _ = _current(r, key)
                if any(row[5] == number for row in decisions):
                    continue
            out.add((subject, transformation, axis, field, concept, candidates))
    return out


DOMAIN = Domain("identities", (), (0,))
def _kind(kind):
    return Domain("ontology_kind", (kind,), (0,))


COLLECTIONS = tuple(Collection(n, a) for n, a in (
    ("ontology_definition", 3), ("ontology_live", 2), ("vocabulary_member", 2),
    ("ontology_assignment", 4), ("contract_finding", 4),
    ("transformation_participant", 4), ("migration_source", 3),
    ("migration_decision", 7), ("migration_obligation", 6),
))
PATHS = tuple(AccessPath(n, c, cols) for n, c, cols in (
    ("ontology_kind", "identity", (1,)),
    ("ontology_identity_of", "identity", (0,)),
    ("definition_of", "ontology_definition", (0,)),
    ("ontology_live_of", "ontology_live", (0,)),
    ("vocabulary_members", "vocabulary_member", (0,)),
    ("vocabulary_contains", "vocabulary_member", (0, 1)),
    ("classification_of", "classification", (1,)),
    ("standing_of", "standing", (1,)),
    ("properties_of", "property", (0,)),
    ("assignments_of", "ontology_assignment", (0,)),
    ("assigned_concept", "ontology_assignment", (3,)),
    ("findings_of", "contract_finding", (1,)),
    ("lineage_of", "transformation_participant", (0,)),
    ("migration_sources_of", "migration_source", (0,)),
    ("decisions_for", "migration_decision", (0, 1, 2, 3, 4)),
    ("migration_for_subject", "migration_obligation", (0,)),
    ("migration_for_transformation", "migration_obligation", (1,)),
))
OPERATORS = (
    Operator("ontology_definition", "ontology_definition", ("current_of",), _definitions, DOMAIN),
    Operator("ontology_live", "ontology_live", ("current_of",), _live_objects, DOMAIN),
    Operator("vocabulary_member", "vocabulary_member", ("definition_of",), _vocab, _kind("vocabulary")),
    Operator("ontology_assignment", "ontology_assignment",
             ("ontology_live_of", "classification_of", "standing_of", "properties_of",
              "definition_of"), _assignment_rows, DOMAIN),
    Operator("contract_finding", "contract_finding",
             ("ontology_live_of", "classification_of", "standing_of", "properties_of",
              "definition_of", "ontology_identity_of", "vocabulary_contains", "relation_of"),
             _findings, DOMAIN),
    Operator("transformation_participant", "transformation_participant",
             ("definition_of",), _participants, _kind("transformation")),
    Operator("migration_source", "migration_source",
             ("definition_of", "ontology_identity_of"), _migration_sources, _kind("transformation")),
    Operator("migration_decision", "migration_decision",
             ("definition_of", "ontology_live_of"), _decisions, _kind("migration_decision")),
    Operator("migration_obligation", "migration_obligation",
             ("assignments_of", "migration_sources_of", "decisions_for", "current_of"),
             _obligations, DOMAIN),
)


@dataclass(frozen=True)
class MigrationObligation:
    subject: str
    transformation: str
    axis: str
    field: str
    concept: str
    candidates: tuple[tuple[str, int], ...]


class ContractViolation(InvalidMutation):
    """Strict policy rejected a candidate with current contract findings."""


class OntologyRecord(TextRecord):
    """Separate opt-in computation plan with native text and ontology."""
    def __init__(self, filename=":memory:", *, collections=(), paths=(), operators=(), storage="json"):
        super().__init__(filename, collections=COLLECTIONS + tuple(collections),
                         paths=PATHS + tuple(paths), operators=OPERATORS + tuple(operators), storage=storage)

    def transaction(self, *, actor, reason, expected_head=None):
        return OntologyTransaction(self, actor, reason,
                                   self.head if expected_head is None else expected_head)

    def findings(self, subject=None):
        return (self.facts("contract_finding") if subject is None
                else self.lookup("findings_of", (_id(subject),)))

    def obligations(self, *, subject=None, transformation=None):
        if subject is not None and transformation is not None:
            raise ValueError("select by subject or transformation, not both")
        if subject is not None:
            rows = self.lookup("migration_for_subject", (_id(subject),))
        elif transformation is not None:
            rows = self.lookup("migration_for_transformation", (_id(transformation),))
        else:
            rows = self.facts("migration_obligation")
        return tuple(MigrationObligation(s, t, axis, f, c, tuple(map(tuple, json.loads(candidates))))
                     for s, t, axis, f, c, candidates in sorted(rows))

    def lineage(self, concept):
        """Immediate historical participants, not subclass inheritance."""
        return self.lookup("lineage_of", (_id(concept),))


def _type_spec(fields, required, closed, standing_vocabulary, require_standing, transitions):
    return dict(fields=sorted(set(fields)), required=sorted(set(required)), closed=closed,
                standing_vocabulary=standing_vocabulary, require_standing=require_standing,
                transitions=None if transitions is None else [list(pair) for pair in sorted(
                    {tuple(pair) for pair in transitions}, key=repr)])
    

def _field_spec(value_type, many, vocabulary, target_kind):
    return dict(value_type=value_type, many=many, vocabulary=vocabulary, target_kind=target_kind)


class OntologyTransaction(TextTransaction):
    def _define(self, kind, definition, *, object_id=None, code=None,
                type_id=None, standing=None, properties=None):
        return self._stage(str(uuid4()) if object_id is None else object_id, "create", kind, {
            "code": code, "type_id": type_id, "standing": standing,
            "properties": {} if properties is None else properties,
            "relation": None, "withdrawn": False, "successors": [],
            "ontology": definition,
        })

    def define_type(self, *, fields=(), required=(), closed=False, standing_vocabulary=None,
                    require_standing=False, transitions=None, **kwargs):
        return self._define("type", _type_spec(fields, required, closed,
                            standing_vocabulary, require_standing, transitions), **kwargs)

    def define_field(self, value_type="json", *, many=False, vocabulary=None,
                     target_kind=None, **kwargs):
        return self._define("field", _field_spec(value_type, many, vocabulary, target_kind), **kwargs)

    def vocabulary(self, members=(), **kwargs):
        return self._define("vocabulary", {"members": sorted(set(members))}, **kwargs)

    def define_predicate(self, *, source_types=None, target_types=None, **kwargs):
        return self._define("predicate", {
            "source_types": None if source_types is None else sorted(set(source_types)),
            "target_types": None if target_types is None else sorted(set(target_types)),
        }, **kwargs)

    def revise_definition(self, oid, definition, **changes):
        """Replace a complete definition; use the same schema as create helpers."""
        if not changes.keys() <= EDITABLE:
            raise InvalidMutation("unknown editable fields")
        self._stage(oid, "revise", None, {**changes, "ontology": definition})

    def transform(self, kind, inputs, outputs, *, review=None, rationale=None,
                  exhaustive=None, disjoint=None, **kwargs):
        """Participants are explicit (identity, revision) pairs.

        Inputs must already exist at the base commit; outputs may be staged.
        This operation does not withdraw, revise or reclassify participants.
        """
        return self._define("transformation", {
            "kind": kind, "inputs": sorted([list(r) for r in inputs]),
            "outputs": sorted([list(r) for r in outputs]),
            "review": kind != "specialization" if review is None else review,
            "rationale": rationale.data() if rationale is not None else None,
            "exhaustive": exhaustive, "disjoint": disjoint,
        }, **kwargs)

    def review_migration(self, obligation: MigrationObligation, *, disposition, rationale, **kwargs):
        """Acknowledge a current obligation on its exact subject revision."""
        rev = self.record.get(obligation.subject)
        if rev is None:
            raise InvalidMutation("unknown review subject")
        return self._define("migration_decision", {
            "transformation": obligation.transformation, "subject": obligation.subject,
            "axis": obligation.axis, "field": obligation.field, "concept": obligation.concept,
            "subject_revision": rev.number, "disposition": disposition, "rationale": rationale,
        }, **kwargs)

    def _validate_extra(self, before, after, lookup):
        base = {oid: rev for oid, rev in after.items() if rev.kind not in EXTRA_KINDS}
        super()._validate_extra(before, base, lookup)

        def expect(oid, kind):
            rev = lookup(oid)
            if rev.kind != kind:
                raise InvalidMutation(f"expected {kind}: {oid}")
            return rev

        def pinned(ref, *, prior=False):
            if type(ref) is not list or len(ref) != 2 or type(ref[1]) is not int or ref[1] < 1:
                raise InvalidMutation("expected [identity, revision]")
            oid, number = ref
            rev = lookup(oid)
            if not prior and rev.number == number:
                return rev
            return self.record.revision(oid, number)

        def ids(values, kind):
            if type(values) is not list or len(set(_id(v) for v in values)) != len(values):
                raise InvalidMutation("expected distinct identities")
            for value in values:
                expect(value, kind)

        def shape(d, keys):
            if type(d) is not dict or d.keys() != set(keys.split()):
                raise InvalidMutation("invalid ontology definition shape")

        for oid, rev in after.items():
            old = before[oid]
            data = rev.data
            d = data.get("ontology")
            kind = rev.kind
            if kind in EXTRA_KINDS and ("text" in data or d is None):
                raise InvalidMutation("missing ontology payload or unexpected text")
            if d is not None:
                if kind == "type":
                    shape(d, "fields required closed standing_vocabulary require_standing transitions")
                    ids(d["fields"], "field")
                    ids(d["required"], "field")
                    if not set(d["required"]) <= set(d["fields"]):
                        raise InvalidMutation("required fields must be declared")
                    if any(type(d[k]) is not bool for k in ("closed", "require_standing")):
                        raise InvalidMutation("expected boolean type contract flags")
                    if d["standing_vocabulary"] is not None:
                        expect(d["standing_vocabulary"], "vocabulary")
                    if d["transitions"] is not None:
                        if type(d["transitions"]) is not list:
                            raise InvalidMutation("transitions must be a list or absent")
                        for pair in d["transitions"]:
                            if type(pair) is not list or len(pair) != 2:
                                raise InvalidMutation("transition requires two standing terms")
                            for term in pair:
                                if term is not None:
                                    expect(term, "term")
                elif kind == "field":
                    shape(d, "value_type many vocabulary target_kind")
                    if d["value_type"] not in VALUE_TYPES or type(d["many"]) is not bool:
                        raise InvalidMutation("invalid field value type or cardinality")
                    if d["vocabulary"] is not None:
                        if d["value_type"] != "term":
                            raise InvalidMutation("vocabulary requires term value type")
                        expect(d["vocabulary"], "vocabulary")
                    if d["target_kind"] is not None and (
                        d["value_type"] != "reference" or d["target_kind"] not in KINDS | TEXT_KINDS | EXTRA_KINDS
                    ):
                        raise InvalidMutation("target kind requires a reference field")
                elif kind == "vocabulary":
                    shape(d, "members")
                    ids(d["members"], "term")
                elif kind == "predicate":
                    shape(d, "source_types target_types")
                    for side in ("source_types", "target_types"):
                        if d[side] is not None:
                            ids(d[side], "type")
                elif kind == "transformation":
                    if old is not None:
                        raise InvalidMutation("transformations are immutable historical events")
                    shape(d, "kind inputs outputs review rationale exhaustive disjoint")
                    k = d["kind"]
                    inputs, outputs = d["inputs"], d["outputs"]
                    if k not in TRANSFORMATIONS or not inputs or not outputs:
                        raise InvalidMutation("invalid transformation")
                    if type(d["review"]) is not bool or any(
                        d[v] is not None and type(d[v]) is not bool for v in ("exhaustive", "disjoint")
                    ):
                        raise InvalidMutation("invalid transformation flags")
                    if (k == "partition" and (len(inputs) != 1 or len(outputs) < 2)
                            or k == "specialization" and len(inputs) != 1
                            or k == "fusion" and (len(inputs) < 2 or len(outputs) != 1)
                            or k == "factorization" and len(outputs) < 2):
                        raise InvalidMutation("invalid transformation cardinality")
                    for side, refs in (("inputs", inputs), ("outputs", outputs)):
                        seen = set()
                        for ref in refs:
                            participant = pinned(ref, prior=side == "inputs")
                            if participant.kind not in CONCEPTS or participant.id in seen:
                                raise InvalidMutation("participants must be distinct ontology identities")
                            seen.add(participant.id)
                    if any(ref in outputs for ref in inputs):
                        raise InvalidMutation("identical input and output revision")
                    if d["rationale"] is not None:
                        sel = Selection(*d["rationale"])
                        target = pinned([sel.target, sel.revision])
                        if target.kind == "fragment":
                            length = len(target.data["text"]["content"])
                        elif target.kind == "composition":
                            length = sum(p[3]-p[2] for p in target.data["text"]["pieces"])
                        else:
                            raise InvalidMutation("rationale must target text")
                        if sel.intervals[-1][1] > length:
                            raise InvalidMutation("rationale outside text revision")
                elif kind == "migration_decision":
                    shape(d, "transformation subject axis field concept subject_revision disposition rationale")
                    if old is not None:
                        if old.data["ontology"] != d or self._commands[oid].operation not in ("withdraw", "restore"):
                            raise InvalidMutation("review decisions are immutable except withdrawal/restoration")
                    else:
                        expect(d["transformation"], "transformation")
                        subject = lookup(d["subject"])
                        if subject.number != d["subject_revision"] or d["subject"] in after:
                            raise InvalidMutation("review must pin an unchanged current subject")
                        if d["disposition"] not in ("retain", "not-applicable") or (
                            type(d["rationale"]) is not str or not d["rationale"].strip()
                        ):
                            raise InvalidMutation("review requires disposition and rationale")
                        prefix = (d["subject"], d["transformation"], d["axis"], d["field"], d["concept"])
                        if not any(row[:5] == prefix for row in self.record.lookup(
                                "migration_for_subject", (d["subject"],))):
                            raise InvalidMutation("no current matching obligation to review")
                else:
                    raise InvalidMutation("ontology payload not allowed on this kind")
            elif old and "ontology" in old.data:
                raise InvalidMutation("cannot erase a definition; revise or withdraw it")

            # Transition rules are event constraints, not retroactive
            # findings. Apply the candidate type's contract to a changed
            # standing on an existing live object, including reclassification.
            if old and not old.data["withdrawn"] and not data["withdrawn"]:
                previous, current = old.data["standing"], data["standing"]
                if previous != current and data["type_id"]:
                    spec = expect(data["type_id"], "type").data.get("ontology")
                    if spec and spec["transitions"] is not None and [previous, current] not in spec["transitions"]:
                        raise ContractViolation("standing transition not permitted by candidate type")

    def commit(self, *, strict=False, validate=None, recorded_at=None):
        def policy(record):
            if strict and record.findings():
                raise ContractViolation(f"candidate has {len(record.findings())} contract findings")
            if validate is not None:
                validate(record)
        return super().commit(validate=policy, recorded_at=recorded_at)
