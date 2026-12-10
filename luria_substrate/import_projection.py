"""Maintained held rows over the bounded legacy import's native assertions."""
import json

from .kernel import AccessPath, Collection, Domain, Operator
from .realization import RealizationRecord


def _spec(reader, predicate):
    fields = reader.lookup("code_of", ("@legacy/field/legacy-predicate",))
    if not fields:
        return None
    _, field = next(iter(fields))
    rows = reader.lookup("property_of", (predicate, field))
    if not rows:
        return None
    _, _, value = next(iter(rows))
    return json.loads(value)


def _converses(key, reader):
    spec = _spec(reader, key[0])
    if not spec:
        return set()
    return {(spec["scheme"], field, target, spec["field"], key[0])
            for field in spec["converses"] for target in spec["targets"]}


def _code(reader, oid):
    rows = reader.lookup("import_code_for", (oid,))
    return next(iter(rows))[0] if rows else None


def _admits(reader, predicate, source_type, target_type):
    rows = reader.lookup("definition_of", (predicate,))
    if not rows:
        return False
    _, _, encoded = next(iter(rows))
    spec = json.loads(encoded)
    return all(spec[side] is None or typ in spec[side]
               for side, typ in (("source_types", source_type), ("target_types", target_type)))


def _held(key, reader):
    rows = reader.lookup("relation_of", key)
    if not rows:
        return set()
    source, predicate, target, _ = next(iter(rows))
    if not reader.lookup("ontology_live_of", (predicate,)):
        return set()
    spec = _spec(reader, predicate)
    if not spec:
        return set()
    source_types = reader.lookup("classification_of", (source,))
    target_types = reader.lookup("classification_of", (target,))
    if not source_types or not target_types:
        return set()
    source_type, _ = next(iter(source_types))
    target_type, _ = next(iter(target_types))
    source_scheme, target_scheme = _code(reader, source_type), _code(reader, target_type)
    source_code, target_code = _code(reader, source), _code(reader, target)
    if (source_scheme != spec["scheme"] or target_scheme not in spec["targets"]
            or source_code is None or target_code is None
            or not _admits(reader, predicate, source_type, target_type)):
        return set()
    result = {(source_scheme, spec["field"], source_code, target_code)}
    for _, _, _, field, converse in reader.lookup(
            "import_converse_for", (target_scheme, spec["field"], source_scheme)):
        if (reader.lookup("ontology_live_of", (converse,))
                and _admits(reader, converse, target_type, source_type)):
            result.add((target_scheme, field, target_code, source_code))
    return result


class ImportRecord(RealizationRecord):
    """Realization plan with per-assertion legacy held contributions."""

    def __init__(self, path=":memory:", *, storage="json", collections=(), paths=(), operators=()):
        super().__init__(path, storage=storage, collections=(
            Collection("import_converse", 5),
            Collection("import_held", 4),
        ) + tuple(collections), paths=(
            AccessPath("import_code_for", "public_code", (1,)),
            AccessPath("import_converse_for", "import_converse", (0, 1, 2)),
        ) + tuple(paths), operators=(
            Operator("import_converse", "import_converse", ("property_of", "code_of"),
                     _converses, Domain("ontology_kind", ("predicate",), (0,))),
            Operator("import_held", "import_held",
                     ("relation_of", "ontology_live_of", "property_of", "code_of",
                      "classification_of", "import_code_for", "definition_of",
                      "import_converse_for"),
                     _held, Domain("ontology_kind", ("relation",), (0,))),
        ) + tuple(operators))
