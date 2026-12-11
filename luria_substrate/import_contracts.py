"""Field and standing translation for the bounded native import."""
from dataclasses import asdict
import json
from urllib.parse import quote

from .source_cache import pack, unpack


def describe(scheme, declaration):
    from luria.contract import for_scheme

    contract = for_scheme(scheme)
    return {
        "fields": {field.name: asdict(field) for field in contract.fields},
        "standing_roles": {name: getattr(scheme, name) for name in
                           ("active", "retires_on", "successor", "also_citable")},
        "unsupported": sorted(set(declaration) & {
            "transitions", "standing_transitions", "field_groups", "tag_groups",
        }),
    }


def _key(*parts):
    return "/".join(quote(part, safe="") for part in parts)


def _encoded_default(kind, spec, terms):
    """Encode a declared default like an interpreted value, or None if it cannot be."""
    default = spec["default"]
    if default is None:
        return None
    values = list(default) if isinstance(default, (list, tuple)) else [default]
    if not values or any(not _fits(kind, value, terms) for value in values):
        return None
    encoded = [_encode(kind, value, terms) for value in values]
    return encoded if spec["many"] else encoded[0]


def stage_contract(tx, ident, scheme, contract, docs, metadata_field, standing_terms, *,
                   default_field, coverage_field):
    """Create definition objects and return per-document interpreted properties.

    Every scheme field carries contract-coverage: ``declared`` for fields the
    compiled scheme contract names, ``undeclared`` for frontmatter keys seen in
    the sample but absent from that contract. A representable declared default
    is stored on the field definition, never copied onto documents.
    """
    fields = {}
    required = []
    projected = {doc.code: {} for doc in docs}
    gaps = []
    vocabularies = {}
    unsupported = []
    for name, spec in sorted(contract["fields"].items()):
        values = set(spec["values"])
        vocabulary = None
        terms = {}
        if spec["vocabulary"] is not None:
            if name == "status":
                terms = standing_terms
            else:
                terms = {word: tx.create("term", object_id=ident("field-term", scheme, name, word),
                             code="@legacy/field-term/" + _key(scheme, name, word))
                         for word in sorted(values)}
            vocabulary = tx.vocabulary([terms[word] for word in sorted(values)],
                object_id=ident("vocabulary", scheme, name),
                code="@legacy/vocabulary/" + _key(scheme, name))
            vocabularies[name] = vocabulary

        kind = "json"
        if spec["vocabulary"] is not None:
            kind = "term" if spec["closed"] else "string"
        elif spec["type"] == "integer":
            kind = "integer"
        properties = {metadata_field: pack(spec), coverage_field: "declared"}
        default = _encoded_default(kind, spec, terms)
        if default is not None:
            properties[default_field] = default
        field = tx.define_field(kind, many=spec["many"],
            vocabulary=vocabulary if kind == "term" else None,
            object_id=ident("scheme-field", scheme, name),
            code="@legacy/scheme-field/" + _key(scheme, name),
            properties=properties)
        fields[name] = field
        if spec["required"]:
            required.append(field)
        for key in ("minimum", "maximum"):
            if spec[key] is not None:
                unsupported.append([name, key])
        if spec["default"] is not None and default is None:
            unsupported.append([name, "default"])
        for doc in docs:
            if name not in doc.interpreted:
                continue
            raw = doc.standing if name == "status" and doc.standing else doc.interpreted[name]
            items = raw if spec["many"] and isinstance(raw, list) else [raw]
            if spec["many"]:
                items = [value for value in items if value not in (None, "")]
            if any(not _fits(kind, value, terms) for value in items):
                gaps.append([doc.code, name, "value retained in interpreted metadata"])
                continue
            encoded = [_encode(kind, value, terms) for value in items]
            projected[doc.code][field] = encoded if spec["many"] else encoded[0]

    undeclared = {}
    for name in sorted({key for doc in docs for key in doc.interpreted} - contract["fields"].keys()):
        undeclared[name] = tx.define_field("json", object_id=ident("scheme-field", scheme, name),
            code="@legacy/scheme-field/" + _key(scheme, name),
            properties={coverage_field: "undeclared"})
        for doc in docs:
            if name in doc.interpreted:
                projected[doc.code][undeclared[name]] = pack(doc.interpreted[name])

    report = {
        "undeclared_fields": undeclared,
        "fields": {name: {**spec, "identity": fields[name],
                          "native_vocabulary": vocabularies.get(name)}
                   for name, spec in contract["fields"].items()},
        "standing_roles": contract["standing_roles"],
        "standing_vocabulary": (vocabularies.get("status")
                                if contract["fields"].get("status", {}).get("closed") else None),
        "allowed_transitions": None,
        "unsupported": contract["unsupported"] + unsupported,
        "projection_gaps": gaps,
    }
    return {**fields, **undeclared}, required, projected, report


def _fits(kind, value, terms):
    if kind == "term":
        return isinstance(value, str) and value in terms
    if kind == "integer":
        return type(value) is int
    if kind == "string":
        return isinstance(value, str)
    return True


def _encode(kind, value, terms):
    if kind == "term":
        return terms[value]
    if kind == "json":
        return pack(value)
    return value


def normalized_rows(code, meta):
    """Reconstruct the upstream positional value export from native metadata."""
    for field, value in meta.items():
        items = value if isinstance(value, (list, tuple)) else [value]
        for position, item in enumerate(items):
            if item is None:
                continue
            cell = (json.dumps(item, default=str, ensure_ascii=False)
                    if isinstance(item, (dict, list, tuple)) else str(item))
            yield code, field, position, cell


def native_normalized_rows(record, codes, metadata_field):
    return {row for code in codes
            for row in normalized_rows(code, unpack(
                record.get(record.resolve(code)).data["properties"][metadata_field]))}


def conditional_readings(record, code, fields, spec_field, metadata_field):
    """Evaluate imported conditions against the preserved interpretation."""
    data = record.get(record.resolve(code)).data
    metadata = unpack(data["properties"][metadata_field])
    standing = record.get(data["standing"]).data["code"].split("/", 3)[-1] if data["standing"] else ""
    specs = {name: unpack(record.get(oid).data["properties"][spec_field])
             for name, oid in fields.items()}

    def matches(condition):
        return condition_matches(condition, metadata, standing, specs)

    return [[code, name, spec["required"] or matches(spec["required_when"]),
             matches(spec["forbidden_when"])] for name, spec in specs.items()
            if spec["required_when"] or spec["forbidden_when"]]


def condition_matches(condition, metadata, standing, specs):
    if condition is None:
        return False
    name = condition["on"]
    if name == "status":
        values = [standing]
    else:
        raw = metadata.get(name)
        spec = specs.get(name)
        if spec and (spec["vocabulary"] is not None or spec["type"]):
            values = field_values(spec, raw)
            if values == []:
                values = spec["default"] or []
        else:
            values = [] if raw in (None, "") else raw if isinstance(raw, list) else [raw]
    return any(str(value) in condition["values"] for value in values or ())


def field_values(spec, raw):
    if isinstance(raw, list):
        return [value for value in raw if value not in (None, "")] if spec["many"] else None
    return [] if raw in (None, "") else [raw]


def effective_value(record, code, name):
    """(state, value) of one scheme field on an imported document.

    ``interpreted``: the document carries a native value. ``projection-gap``:
    the interpreted metadata holds a nonblank value the native field could
    not represent. ``declared-default``: unset (absent, null or blank) and the
    field declares a representable default. ``absent``: unset with no default.
    """
    data = record.get(record.resolve(code)).data
    field = record.resolve("@legacy/scheme-field/" + _key(record.get(data["type_id"]).data["code"], name))
    if field is None:
        raise KeyError(name)
    definition = record.get(field).data
    decode = unpack if definition["ontology"]["value_type"] == "json" else (lambda value: value)
    if field in data["properties"]:
        return "interpreted", decode(data["properties"][field])
    raw = unpack(data["properties"][record.resolve("@legacy/field/interpreted-meta")]).get(name)
    if raw not in (None, "", []):
        return "projection-gap", raw
    default = definition["properties"].get(record.resolve("@legacy/field/declared-default"))
    return ("declared-default", decode(default)) if default is not None else ("absent", None)
