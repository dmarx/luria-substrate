"""Generic reflective publication over native ontology concepts.

Descriptions are ordinary authored field values, not structural contract
defaults. A selected field identifies their semantics. Read-time selection
does not introduce an index, duplicate text body or new ontology authority.
"""
from .ontology import CONCEPTS

# Realization definitions use the same ordinary descriptive fields, but
# remain distinct from ontology concepts and structural contracts.
DESCRIBABLE_KINDS = CONCEPTS | {"query", "query_binding", "view"}
from .native import InvalidMutation
from .journal import JournalError


def validate_scope(record, spec):
    kinds = spec["kinds"]
    if (type(kinds) is not list or not kinds or
            any(type(k) is not str or k not in DESCRIBABLE_KINDS for k in kinds) or
            len(set(kinds)) != len(kinds)):
        raise JournalError("ontology scope requires distinct concept kinds")
    if type(spec["include_withdrawn"]) is not bool:
        raise JournalError("ontology scope requires explicit lifecycle selection")
    try:
        field = record.get(spec["description_field"])
    except (InvalidMutation, ValueError) as exc:
        raise JournalError("invalid description field identity") from exc
    d = field.data.get("ontology") if field else None
    if (field is None or field.kind != "field" or field.data["withdrawn"] or
            field.data["successors"] or not d or d["value_type"] != "string" or d["many"]):
        raise JournalError("description field must be a live scalar string field")


def ontology_selection(record, spec):
    """Exact selected revision data, plus referenced contract label inputs."""
    validate_scope(record, spec)
    field = spec["description_field"]
    inputs = {}

    def include(oid):
        v = record.revision(oid)
        inputs[oid] = {"id": oid, "revision": v.number, "commit": v.commit,
                       "kind": v.kind, "payload": v.data}
        return v

    def label(oid):
        if oid is None:
            return "Unrestricted"
        v = include(oid)
        return f"{v.data['code'] or oid}@{v.number}"

    def labels(ids):
        return "Unrestricted" if ids is None else ", ".join(label(x) for x in ids) or "None"

    include(field)
    sections = []
    lines = ["# " + spec["purpose"], "",
             "Current authored descriptions and structural contracts at the selected record state. "
             "Missing descriptions are shown explicitly; this is not a claim of semantic completeness.", ""]
    for kind in spec["kinds"]:
        members = []
        lines += ["## " + kind.capitalize() + " definitions", ""]
        candidates = [record.revision(oid) for oid, k in record.facts("identity") if k == kind]
        for v in sorted(candidates, key=lambda v: (v.data["code"] or "", v.id)):
            if v.data["withdrawn"] and not spec["include_withdrawn"]:
                continue
            include(v.id)
            d = v.data
            desc = d["properties"].get(field)
            desc_status = ("missing" if field not in d["properties"] else
                           "authored" if type(desc) is str and desc.strip() else "invalid")
            state = "withdrawn" if d["withdrawn"] else "superseded" if d["successors"] else "live"
            contract = d.get("ontology")
            members.append({"id": v.id, "revision": v.number, "code": d["code"],
                            "kind": kind, "standing": state, "description": desc,
                            "description_status": desc_status, "contract": contract,
                            **({"realization": d["realization"]} if kind in {"query", "query_binding", "view"} else {})})
            lines += [f"### {d['code'] or v.id}", "",
                      f"Identity: {v.id} · revision {v.number} · transaction {v.commit} · {state}", "",
                      desc if desc_status == "authored" else f"Description: [{desc_status}]", ""]
            if d["successors"]:
                lines += ["Successors: " + labels(d["successors"])]
            if contract is None:
                lines += ["Realization definition is separate from descriptive metadata." if kind in {"query", "query_binding", "view"} else "Structural contract: not explicitly defined.", ""]
                continue
            if kind == "type":
                lines += ["- Declared fields: " + labels(contract["fields"]),
                          "- Required fields: " + labels(contract["required"]),
                          "- Field contract: " + ("closed" if contract["closed"] else "open"),
                          "- Standing vocabulary: " + label(contract["standing_vocabulary"]),
                          "- Standing required: " + str(contract["require_standing"]).lower(),
                          "- Standing transitions: " + ("Unrestricted" if contract["transitions"] is None else
                           "; ".join(("No standing" if a is None else label(a)) + " → " + ("No standing" if b is None else label(b)) for a,b in contract["transitions"]) or "None")]
            elif kind == "field":
                lines += ["- Value type: " + contract["value_type"],
                          "- Cardinality: " + ("list" if contract["many"] else "scalar"),
                          "- Vocabulary: " + label(contract["vocabulary"]),
                          "- Reference target kind: " + (contract["target_kind"] or "Unrestricted")]
            elif kind == "predicate":
                lines += ["- Source types: " + labels(contract["source_types"]),
                          "- Target types: " + labels(contract["target_types"])]
            elif kind == "vocabulary":
                lines += ["- Members: " + labels(contract["members"])]
            lines += [""]
        if not members:
            lines += ["No matching definitions.", ""]
        sections.append({"title": kind.capitalize() + " definitions", "kind": kind, "members": members})
    return "\n".join(lines).rstrip() + "\n", sections, [inputs[k] for k in sorted(inputs)]
