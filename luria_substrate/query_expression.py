"""Versioned finite, typed native text predicate expressions.

Version 3 adds one-hop asserted-edge predicates; version 4 adds explicit
non-text identity results and annotation review predicates. Version 5 adds
relationship-derived type domains for text queries. Older shapes
and their text-result manifests remain unchanged.

The declared candidate universe is a union of live structural type
partitions. Negation is complement within that universe, never a claim
about truth or a search over every identity. All schema dependencies are
checked before candidate evaluation, including empty and short-circuited
branches. Computational reads are not semantic support assertions.
"""
import json

from .native import InvalidMutation, canonical, _id
from .review_facts import current, ref, anchor_fact, pin_fact
from .reachability import reachable
from . import relational_query, composition_query

IDENTITY_KINDS = frozenset(("annotation", "entity"))
ANCHOR_STATES = ("current", "stale-mappable", "stale-unmapped", "blocked", "retired")
PIN_STATES = ("current", "stale", "blocked", "retired")

EXPRESSION_FIELDS = frozenset(("version", "kind", "types", "parameters", "where", "order"))
PARAMETER_KINDS = frozenset(("type", "term", "json"))
RELATIONAL_PARAMETERS = PARAMETER_KINDS | {"predicate", "identity"}


def is_expression(spec):
    return "version" in spec


def identity_result(spec):
    return spec.get("version") == 4


def validate_expression(spec, expect, *, material):
    if composition_query.is_composition(spec):
        return composition_query.validate(spec, expect)
    if relational_query.row_result(spec):
        return relational_query.validate(spec, expect)
    if (set(spec) != EXPRESSION_FIELDS
            or type(spec["version"]) is not int or spec["version"] not in (2, 3, 4, 5)
            or spec["kind"] is not None and (type(spec["kind"]) is not str or spec["kind"] not in (IDENTITY_KINDS if identity_result(spec) else material))
            or identity_result(spec) and spec["kind"] is None
            or spec["order"] not in ("id", "code")):
        raise InvalidMutation("invalid expression query definition")
    parameters = spec["parameters"]
    if (type(parameters) is not dict or any(type(k) is not str or not k.isidentifier()
            or type(v) is not str or v not in (RELATIONAL_PARAMETERS if spec["version"] >= 3 else PARAMETER_KINDS) for k,v in parameters.items())):
        raise InvalidMutation("invalid expression parameter declarations")
    used = set()
    fields = set()

    def parameter(name, kind):
        if type(name) is not str or parameters.get(name) != kind:
            raise InvalidMutation("unknown or wrongly typed expression parameter")
        used.add(name)

    types = spec["types"]
    if type(types) is not list or not types:
        raise InvalidMutation("expression requires a nonempty candidate domain specification")
    seen = set()
    for selector in types:
        if type(selector) is str:
            parameter(selector, "type")
        elif (spec["version"] == 5 and type(selector) is list and len(selector) == 5
                and selector[0] == "reachable" and selector[3] in ("incoming", "outgoing")
                and selector[4] in ("direct", "transitive")):
            parameter(selector[1], "type")
            parameter(selector[2], "predicate")
        else:
            raise InvalidMutation("invalid candidate type selector")
        key = canonical(selector)
        if key in seen:
            raise InvalidMutation("duplicate candidate type selector")
        seen.add(key)

    # Explicit stack: no arbitrary numeric expression-depth ceiling, no
    # recursive Python evaluation of Boolean nodes.
    todo = [(spec["where"], False)]
    while todo:
        node, endpoint = todo.pop()
        if type(node) is not list or not node or type(node[0]) is not str:
            raise InvalidMutation("invalid expression node")
        op = node[0]
        if op in ("and", "or") and len(node) >= 3:
            todo.extend((child, endpoint) for child in node[1:])
        elif op == "not" and len(node) == 2:
            todo.append((node[1], endpoint))
        elif spec["version"] == 5 and op == "all" and len(node) == 1:
            pass
        elif op in ("type", "standing") and len(node) == 2:
            parameter(node[1], "type" if op == "type" else "term")
        elif spec["version"] >= 3 and op in ("outgoing", "incoming") and len(node) == 3 and not endpoint:
            parameter(node[1], "predicate")
            todo.append((node[2], True))
        elif spec["version"] >= 3 and op == "identity" and len(node) == 2:
            parameter(node[1], "identity")
        elif spec["version"] >= 3 and op == "lifecycle" and len(node) == 2 and node[1] in ("live", "withdrawn", "superseded"):
            pass
        elif identity_result(spec) and spec["kind"] == "annotation" and not endpoint and op == "anchor-state" and len(node) == 2 and node[1] in ANCHOR_STATES:
            pass
        elif identity_result(spec) and spec["kind"] == "annotation" and not endpoint and op == "pin-state" and len(node) == 4 and type(node[1]) is str and node[1] and node[3] in PIN_STATES:
            parameter(node[2], "predicate")
        elif op in ("present", "absent", "eq") and len(node) == (3 if op == "eq" else 2):
            field = _id(node[1])
            expect(field, "field")
            fields.add(field)
            if op == "eq":
                parameter(node[2], "json")
        else:
            raise InvalidMutation("unsupported expression operator or arity")
    if used != parameters.keys():
        raise InvalidMutation("unused expression parameter declaration")
    return fields


def validate_binding(spec, params, expect):
    """Validate shape and kinds independently of live availability."""
    kinds = spec["parameters"] if is_expression(spec) else {
        "type": "type", **({"standing": "term"} if spec["standing"] else {}),
        **({"value": "json"} if spec["field"] is not None else {})}
    if type(params) is not dict or params.keys() != kinds.keys():
        raise InvalidMutation("query binding parameter mismatch")
    for name, kind in kinds.items():
        if kind == "json":
            canonical(params[name])
        else:
            expect(_id(params[name]), kind)


def declared_row_columns(spec, params, expect, *, material):
    """Resolve a row interface without reading members or live availability.

    Structural identity kinds are checked, not standing. The caller's
    expect function must consult identity, not require a live object.
    This is the declared interface, not a successful-result guarantee.
    """
    if not relational_query.row_result(spec):
        raise InvalidMutation("expected structured row query")
    if composition_query.is_composition(spec):
        _, schema = composition_query.contract(spec, expect)
        validate_binding(spec, params, expect)
        return composition_query.output_columns(schema, params)
    validate_expression(spec, expect, material=material)
    validate_binding(spec, params, expect)
    return relational_query.output_columns(spec, params)


def candidate_types(spec, params):
    """Conservative upper bound on selectable structural types.

    Do not infer safety from current result membership or Boolean clauses.
    Scope validators must reject unknown candidate domains, including
    incompatible revised bindings.
    """
    # A future selector may treat a type as a traversal seed. Opt in to
    # bounded scope separately from authoring support for each new version.
    if (set(spec) == EXPRESSION_FIELDS and type(spec["version"]) is int
            and spec["version"] in (2, 3, 4) and type(spec["types"]) is list
            and spec["types"] and type(spec["parameters"]) is dict
            and all(type(n) is str and spec["parameters"].get(n) == "type"
                    for n in spec["types"])):
        names = spec["types"]
    elif set(spec) == {"kind", "standing", "field", "order"}:
        names = ["type"]
    else:
        raise InvalidMutation("unknown query candidate type domain")
    try:
        return frozenset(_id(params[name]) for name in names)
    except (KeyError, TypeError, InvalidMutation) as exc:
        raise InvalidMutation("unknown query candidate type domain") from exc


def binding_types(record, binding):
    data = record.get(binding).data["realization"]
    spec = record.get(data["query"]).data["realization"]
    if identity_result(spec):
        raise InvalidMutation("identity query cannot supply text material")
    if relational_query.row_result(spec):
        raise InvalidMutation("row query cannot supply text material")
    return candidate_types(spec, data["params"])


def _reachable_types(reader, root, predicate, direction, mode):
    """Proper reachability through available structural types only.

    Keep access through the partition's Reader, including empty adjacency
    and unavailable endpoints. The traversal algorithm knows nothing about
    native query syntax or the physical store.
    """
    def neighbors(node):
        key = (predicate, node) if direction == "incoming" else (node, predicate)
        for edge in sorted(reader.lookup(direction, key)):
            other = edge[0] if direction == "incoming" else edge[2]
            if (other, "type") in reader.lookup("ontology_live_of", (other,)):
                yield other

    return reachable(root, neighbors, transitive=mode == "transitive")


def _domain_types(spec, params, reader):
    if spec["version"] != 5:
        return candidate_types(spec, params)
    result = set()
    for selector in spec["types"]:
        if type(selector) is str:
            result.add(params[selector])
        else:
            _, root, predicate, direction, mode = selector
            result.update(_reachable_types(reader, params[root], params[predicate], direction, mode))
    return result


def evaluate_expression(spec, params, reader, material, blocked, *, load_binding=None):
    """Evaluate every branch against tracked reads, with no hidden callbacks."""
    def expect(oid, kind):
        rows = reader.lookup("identity_of", (oid,))
        if not rows or (kind != "identity" and (oid, kind) not in rows):
            raise InvalidMutation("query parameter has wrong identity kind")

    def live(oid, kind):
        if (oid, kind) not in reader.lookup("ontology_live_of", (oid,)):
            raise blocked(f"unavailable {kind} input {oid}")

    fields = validate_expression(spec, expect, material=material)
    validate_binding(spec, params, expect)
    for name, kind in sorted(spec["parameters"].items()):
        if kind not in ("json", "identity", "query_binding"):
            live(params[name], kind)
    for field in sorted(fields):
        live(field, "field")
    if composition_query.is_composition(spec):
        return composition_query.evaluate(spec, params, load_binding, blocked, reader=reader)
    if relational_query.row_result(spec):
        return relational_query.evaluate(spec, params, reader)
    domain = _domain_types(spec, params, reader)
    candidates = {}
    for typ in sorted(domain):
        for _, member in reader.lookup("type_members", (typ,)):
            candidates[member] = typ

    def matches(member, typ, expression, endpoint=None, facts=None, obj=None):
        # Iterative postorder; all children evaluated, not Python short
        # circuit. Empty property reads are dependencies as well.
        stack = [(expression, False)]
        values = []
        while stack:
            node, ready = stack.pop()
            op = node[0]
            if op in ("and", "or", "not"):
                if not ready:
                    stack.append((node, True))
                    stack.extend((child, False) for child in reversed(node[1:]))
                else:
                    n = len(node)-1
                    children = values[-n:]
                    del values[-n:]
                    values.append(all(children) if op == "and" else any(children) if op == "or" else not children[0])
            elif op == "all":
                values.append(True)
            elif op == "anchor-state":
                if "anchor" not in facts:
                    facts["anchor"] = anchor_fact(reader, obj)
                values.append(facts["anchor"]["status"] == node[1])
            elif op == "pin-state":
                predicate = params[node[2]]
                key = (node[1], predicate)
                if key not in facts["pins"]:
                    facts["pins"][key] = pin_fact(reader, obj, node[1], predicate)
                values.append(facts["pins"][key]["status"] == node[3])
            elif op == "type":
                values.append(typ == params[node[1]])
            elif op == "standing":
                values.append(endpoint["standing"] == params[node[1]] if endpoint is not None else
                              (params[node[1]], member) in reader.lookup("standing_of", (member,)))
            elif op == "identity":
                values.append(member == params[node[1]])
            elif op == "lifecycle":
                # Root candidates are already live; endpoint reads retain
                # withdrawn and superseded revisions.
                lifecycle_data = endpoint if endpoint is not None else obj["data"] if obj is not None else None
                state = ("superseded" if lifecycle_data["successors"] else "withdrawn" if lifecycle_data["withdrawn"] else "live") if lifecycle_data is not None else "live"
                values.append(state == node[1])
            elif op in ("outgoing", "incoming"):
                predicate = params[node[1]]
                edges = reader.lookup(op, (member, predicate) if op == "outgoing" else (predicate, member))
                witnesses = []
                for edge in sorted(edges):
                    target = edge[2] if op == "outgoing" else edge[0]
                    _, _, _, _, raw = next(iter(reader.lookup("current_of", (target,))))
                    data = json.loads(raw)
                    witnesses.append(matches(target, data["type_id"], node[2], data))
                values.append(any(witnesses))
            else:
                rows = ({(member, node[1], canonical(endpoint["properties"][node[1]]))}
                        if node[1] in endpoint["properties"] else set()) if endpoint is not None else reader.lookup("property_of", (member, node[1]))
                values.append(bool(rows) if op == "present" else not rows if op == "absent"
                              else (member, node[1], canonical(params[node[2]])) in rows)
        return values[0]

    result = []
    rows = {}
    nontext = identity_result(spec)
    for member, typ in sorted(candidates.items()):
        (_, kind), = reader.lookup("identity_of", (member,))
        if kind not in (IDENTITY_KINDS if nontext else material) or spec["kind"] is not None and kind != spec["kind"]:
            continue
        obj = current(reader, member) if nontext else None
        facts = {"pins": {}} if nontext else None
        if matches(member, typ, spec["where"], facts=facts, obj=obj):
            if nontext:
                facts["pins"] = [facts["pins"][k] for k in sorted(facts["pins"])]
                rows[member] = {**ref(obj), "review": facts}
            codes = reader.lookup("realization_code_of", (member,)) if spec["order"] == "code" else ()
            result.append((next(iter(codes))[0] if codes else "", member))
    members = [member for _,member in sorted(result)]
    if nontext:
        return {"result_kind": "identities", "members": members, "rows": [rows[m] for m in members]}
    if spec["version"] == 5:
        # Expose exact domain membership, including empty type partitions.
        # Not a witness/path proof or an assertion of semantic reliance.
        return {"members": members, "candidate_types": sorted(domain)}
    return members
