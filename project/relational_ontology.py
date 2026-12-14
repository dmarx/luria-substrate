"""On-demand reflective ontology over the normalized relational experiment.

Read one coherent SQL statement of current authored definitions and values.
No native ontology evaluator, maintained findings, dependency graph or cache.
Only trusted replay data is supported; this is not a general authoring validator.
"""
from collections import defaultdict
from dataclasses import dataclass
import json

from project.relational_record import encode, ReplayError


PROJECTIONS = (
    "ontology_definition", "ontology_live", "vocabulary_member",
    "ontology_assignment", "contract_finding", "transformation_participant",
    "migration_source", "migration_decision", "migration_obligation",
)


@dataclass(frozen=True)
class Subject:
    id: str
    kind: str
    number: int
    type_id: str | None
    standing: str | None
    withdrawn: bool
    properties: dict
    definition: dict | None
    relation: tuple | None


def read_subjects(record):
    # A single statement, with no separate head/definition lookups. Within a
    # writer transaction this observes the candidate; otherwise one SQL snapshot.
    result = {}
    for row in record.db.execute("""
        SELECT id,kind,number,type_id,standing,withdrawn,source,predicate,target,rest
        FROM current_revision
    """):
        rest = json.loads(row["rest"])
        result[row["id"]] = Subject(
            row["id"], row["kind"], row["number"], row["type_id"],
            row["standing"], bool(row["withdrawn"]), rest["properties"],
            rest.get("ontology"),
            (row["source"], row["predicate"], row["target"])
            if row["kind"] == "relation" else None,
        )
    return result


def value_matches(value, kind):
    # bool is not an integer or number in the native authored value contract.
    return kind == "json" or type(value) in {
        "string": (str,), "integer": (int,), "number": (int, float),
        "boolean": (bool,), "reference": (str,), "term": (str,),
    }.get(kind, ())


def evaluate(record):
    """Return all nine ontology projections as ordinary sets, freshly computed."""
    objects = read_subjects(record)
    out = {name: set() for name in PROJECTIONS}
    live = {oid for oid, obj in objects.items() if not obj.withdrawn}
    definitions = {oid: obj.definition for oid,obj in objects.items()
                   if obj.definition is not None}
    out["ontology_live"] = {(oid,objects[oid].kind) for oid in live}
    out["ontology_definition"] = {(oid,objects[oid].kind,encode(spec))
                                  for oid,spec in definitions.items()}
    vocabularies = {oid: set(spec["members"]) for oid,spec in definitions.items()
                    if objects[oid].kind == "vocabulary"}
    out["vocabulary_member"] = {(oid,term) for oid,members in vocabularies.items()
                                for term in members}
    assignments = out["ontology_assignment"]
    findings = out["contract_finding"]

    for oid in live:
        obj = objects[oid]
        def finding(rule, context, detail):
            findings.add((rule, oid, context, detail))
        def vocabulary(vocab, term, context):
            if vocab not in live:
                finding("retired-vocabulary", context, vocab)
            if term not in vocabularies.get(vocab, ()):
                finding("outside-vocabulary", context, term)

        typ = obj.type_id
        contract = definitions.get(typ)
        fields = obj.properties
        if typ is not None:
            assignments.add((oid,"type","",typ))
            if typ not in live:
                finding("retired-type",typ,typ)
            if contract is not None:
                for field in set(contract["required"]) - fields.keys():
                    finding("required-field",typ,field)
                if contract["closed"]:
                    for field in fields.keys() - set(contract["fields"]):
                        finding("undeclared-field",typ,field)

        term = obj.standing
        if term is not None:
            assignments.add((oid,"standing","",term))
            if term not in live:
                finding("retired-standing",term,term)
            if contract and contract["standing_vocabulary"]:
                vocabulary(contract["standing_vocabulary"],term,"standing")
        elif contract and contract["require_standing"]:
            finding("required-standing",typ,"")

        for field,value in fields.items():
            spec = definitions.get(field)
            if field not in live:
                finding("retired-field",field,field)
            if spec is None:
                continue
            many = spec["many"]
            kind = spec["value_type"]
            # Even malformed list cardinality retains the original scalar
            # term assignment when it is a string.
            values = value if many and isinstance(value,list) else [value]
            if kind == "term":
                assignments.update((oid,"term",field,item) for item in values
                                   if type(item) is str)
            if many and type(value) is not list:
                finding("expected-list",field,"")
                continue
            for i,item in enumerate(values):
                if not value_matches(item,kind):
                    finding("invalid-value-type",field,str(i))
                    continue
                if kind not in ("reference","term"):
                    continue
                referred = objects.get(item)
                if referred is None:
                    finding("unresolved-value",field,item)
                    continue
                if item not in live:
                    finding("retired-value",field,item)
                if ((kind == "term" and referred.kind != "term") or
                    (spec["target_kind"] and referred.kind != spec["target_kind"])):
                    finding("wrong-value-kind",field,item)
                if spec["vocabulary"]:
                    vocabulary(spec["vocabulary"],item,field)

        if obj.relation is not None:
            source,predicate,target = obj.relation
            if predicate not in live:
                finding("retired-predicate",predicate,predicate)
            spec = definitions.get(predicate)
            if spec is not None:
                for side,endpoint in (("source",source),("target",target)):
                    allowed = spec[side+"_types"]
                    assigned = objects[endpoint].type_id if endpoint in live else None
                    if allowed is not None and assigned not in allowed:
                        finding("inadmissible-"+side,predicate,endpoint)
                    if endpoint not in live:
                        finding("retired-"+side,predicate,endpoint)

    sources = defaultdict(list)
    decisions = set()
    for oid,spec in definitions.items():
        kind = objects[oid].kind
        if kind == "transformation":
            for side in ("inputs","outputs"):
                out["transformation_participant"].update(
                    (concept,oid,side,number) for concept,number in spec[side])
            if spec["review"]:
                for concept,_ in spec["inputs"]:
                    k = objects[concept].kind
                    if k not in ("type","term"):
                        continue
                    candidates = encode([ref for ref in spec["outputs"]
                                         if ref[0] != concept and objects[ref[0]].kind == k])
                    sources[concept].append((oid,candidates))
                    out["migration_source"].add((concept,oid,candidates))
        elif kind == "migration_decision" and oid in live:
            key = (spec["transformation"],spec["subject"],spec["axis"],
                   spec["field"],spec["concept"],spec["subject_revision"])
            decisions.add(key)
            out["migration_decision"].add((*key,oid))

    for subject,axis,field,concept in assignments:
        for transformation,candidates in sources[concept]:
            if (transformation,subject,axis,field,concept,
                objects[subject].number) not in decisions:
                out["migration_obligation"].add(
                    (subject,transformation,axis,field,concept,candidates))
    return {name:frozenset(rows) for name,rows in out.items()}


class OntologyVeto(ReplayError):
    """The optional bounded candidate ontology policy rejected a write."""


def candidate_policy(record, *, strict=False):
    """Check event transitions and optionally reject current findings.

    Only called under the enclosing replay write transaction. This implements
    two specified native ontology policies, not shape/reference/capture or
    migration-decision authoring validation.
    """
    subjects = read_subjects(record)
    for row in record.db.execute("""
        SELECT e.id,previous.standing,previous.withdrawn
        FROM event e JOIN revision previous
          ON previous.id=e.id AND previous.number=e.before_no
        WHERE e.commit_no=?
    """,(record.head,)):
        obj = subjects[row["id"]]
        if row["withdrawn"] or obj.withdrawn or row["standing"] == obj.standing:
            continue
        typ = subjects.get(obj.type_id)
        spec = typ.definition if typ else None
        if spec and spec["transitions"] is not None and [
            row["standing"],obj.standing
        ] not in spec["transitions"]:
            raise OntologyVeto("standing transition not permitted by candidate type")
    if strict:
        findings = evaluate(record)["contract_finding"]
        if findings:
            raise OntologyVeto(f"candidate has {len(findings)} contract findings")
