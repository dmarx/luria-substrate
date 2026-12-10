"""Maintained findings for a scoped subset of imported Luria contracts."""
from __future__ import annotations

import json
import re

from .import_contracts import condition_matches, field_values
from .import_projection import ImportRecord, _code
from .kernel import AccessPath, Collection, Domain, Operator
from .native import InvalidMutation, canonical
from .source_cache import pack, unpack

SPEC_CODE = "@legacy/field/legacy-field-spec"
META_CODE = "@legacy/field/interpreted-meta"
FINDINGS = "import_governance_finding"


def _scoped(spec):
    return spec["type"] == "integer" or spec["required_when"] or spec["forbidden_when"]


def _property(reader, oid, code):
    rows = reader.lookup("code_of", (code,))
    if not rows:
        return None
    _, field = next(iter(rows))
    values = reader.lookup("property_of", (oid, field))
    return unpack(json.loads(next(iter(values))[2])) if values else None


def _contracts(key, reader):
    facts = reader.lookup("definition_of", key)
    if not facts:
        return set()
    _, _, definition = next(iter(facts))
    specs = {}
    for field in json.loads(definition)["fields"]:
        spec = _property(reader, field, SPEC_CODE)
        if spec is not None:
            specs[spec["name"]] = spec
    if not any(map(_scoped, specs.values())):
        return set()
    return {(key[0], canonical(pack(specs)))}


def _missing(spec, raw):
    if spec["type"] == "integer":
        return raw in (None, "") and spec["default"] is None
    if spec["vocabulary"] is not None or spec["reference"] is not None:
        return field_values(spec, raw) == [] and spec["default"] is None
    return not raw


def _integer_rule(spec, raw):
    if isinstance(raw, list):
        return "integer-shape"
    if raw in (None, ""):
        return None
    if type(raw) is not int:
        return "integer-type"
    low, high = spec["minimum"], spec["maximum"]
    if (low is not None and raw < low) or (high is not None and raw > high):
        return "integer-range"
    return None


def _findings(key, reader):
    (oid,) = key
    types = reader.lookup("classification_of", key)
    if not types:
        return set()
    typ, _ = next(iter(types))
    contracts = reader.lookup("import_governance_contract_for", (typ,))
    if not contracts:
        return set()
    specs = unpack(json.loads(next(iter(contracts))[1]))
    try:
        metadata = _property(reader, oid, META_CODE)
    except (TypeError, ValueError, KeyError):
        metadata = None
    if not isinstance(metadata, dict):
        return {(oid, "", "unknown-interpretation")}

    standing = ""
    rows = reader.lookup("standing_of", key)
    if rows:
        term, _ = next(iter(rows))
        term_code = _code(reader, term)
        prefix = f"@legacy/standing/{_code(reader, typ)}/"
        if (term_code and term_code.startswith(prefix)
                and reader.lookup("ontology_live_of", (term,))):
            standing = term_code[len(prefix):]
        else:
            standing = None
    elif str(metadata.get("status") or "").strip():
        standing = None

    findings = set()
    for name, spec in specs.items():
        if not _scoped(spec):
            continue
        required, forbidden = spec["required_when"], spec["forbidden_when"]
        if standing is None and any(rule and rule["on"] == "status" for rule in (required, forbidden)):
            findings.add((oid, name, "unknown-standing"))
            continue
        raw = metadata.get(name)
        if raw not in (None, "", []) and condition_matches(forbidden, metadata, standing, specs):
            findings.add((oid, name, "forbidden"))
            continue
        demanded = spec["required"] or condition_matches(required, metadata, standing, specs)
        integer = spec["type"] == "integer"
        if demanded and _missing(spec, raw):
            findings.add((oid, name, "required"))
        if integer and (rule := _integer_rule(spec, raw)):
            findings.add((oid, name, rule))
    return findings


class GovernanceRecord(ImportRecord):
    """Opt-in import plan with separately queryable legacy contract findings."""

    def __init__(self, path=":memory:", *, storage="json"):
        super().__init__(path, storage=storage, collections=(
            Collection("import_governance_contract", 2),
            Collection(FINDINGS, 3),
        ), paths=(
            AccessPath("import_governance_contract_for", "import_governance_contract", (0,)),
        ), operators=(
            Operator("import_governance_contract", "import_governance_contract",
                     ("definition_of", "code_of", "property_of"),
                     _contracts, Domain("ontology_kind", ("type",), (0,))),
            Operator("import_governance_finding", FINDINGS,
                     ("classification_of", "import_governance_contract_for",
                      "code_of", "property_of", "standing_of", "import_code_for", "ontology_live_of"),
                     _findings, Domain("ontology_kind", ("composition",), (0,))),
        ))

    def governance_findings(self):
        """Return complete (subject identity, field name, rule) rows."""
        return self.facts(FINDINGS)


def require_governance_clean(record):
    """Opt-in candidate veto for findings and unknown results."""
    findings = record.governance_findings()
    if findings:
        raise InvalidMutation(f"imported governance findings: {sorted(findings)}")


def governance_rows(record):
    """Canonical (public code, field, rule) rows for import parity reports."""
    return {(record.get(subject).data["code"] or subject, field, rule)
            for subject, field, rule in record.governance_findings()}


def upstream_findings(root, sample):
    """Normalize selected findings from the actual upstream lint evaluator."""
    from luria import contract, referents, statuses
    from luria.config import current, rooted

    rows = set()
    with rooted(root):
        cfg = current()
        known = {}
        resolve = referents.Lookup()
        for code, doc in sorted(sample.docs.items()):
            definition = contract.for_scheme(cfg.schemes[doc.scheme])
            metadata = statuses.normalised(doc.authored)
            messages = contract.violations(definition, code, metadata, known, resolve)
            for field in definition.fields:
                key = f"{code}: `{field.name}:`"
                for message in messages:
                    if field.required_when or (field.type == "integer" and field.required):
                        if message.startswith(f"{code}: no `{field.name}:` in frontmatter"):
                            rows.add((code, field.name, "required"))
                    if field.forbidden_when and message.startswith(f"{key} is written, but "):
                        rows.add((code, field.name, "forbidden"))
                    if field.type != "integer":
                        continue
                    if re.match(re.escape(key) + r" holds \d+ values, but .+ declares it one whole number ", message):
                        rows.add((code, field.name, "integer-shape"))
                    elif message.startswith(f"{code}: `{field.name}: "):
                        if "` is not a whole number — the " in message:
                            rows.add((code, field.name, "integer-type"))
                        elif "` is out of range — the " in message:
                            rows.add((code, field.name, "integer-range"))
    return rows
