"""Version 2 finite, typed native text predicate expressions.

The declared candidate universe is a union of live structural type
partitions. Negation is complement within that universe, never a claim
about truth or a search over every identity. All schema dependencies are
checked before candidate evaluation, including empty and short-circuited
branches. Computational reads are not semantic support assertions.
"""
from .native import InvalidMutation, canonical, _id

PARAMETER_KINDS = frozenset(("type", "term", "json"))


def is_expression(spec):
    return "version" in spec


def validate_expression(spec, expect, *, material):
    if (set(spec) != {"version", "kind", "types", "parameters", "where", "order"}
            or type(spec["version"]) is not int or spec["version"] != 2
            or spec["kind"] is not None and (type(spec["kind"]) is not str or spec["kind"] not in material)
            or spec["order"] not in ("id", "code")):
        raise InvalidMutation("invalid expression query definition")
    parameters = spec["parameters"]
    if (type(parameters) is not dict or any(type(k) is not str or not k.isidentifier()
            or type(v) is not str or v not in PARAMETER_KINDS for k,v in parameters.items())):
        raise InvalidMutation("invalid expression parameter declarations")
    used = set()
    fields = set()

    def parameter(name, kind):
        if type(name) is not str or parameters.get(name) != kind:
            raise InvalidMutation("unknown or wrongly typed expression parameter")
        used.add(name)

    types = spec["types"]
    if type(types) is not list or not types or any(type(p) is not str for p in types) or len(set(types)) != len(types):
        raise InvalidMutation("expression requires distinct candidate type parameters")
    for name in types:
        parameter(name, "type")

    # Explicit stack: no arbitrary numeric expression-depth ceiling, no
    # recursive Python evaluation of Boolean nodes.
    todo = [spec["where"]]
    while todo:
        node = todo.pop()
        if type(node) is not list or not node or type(node[0]) is not str:
            raise InvalidMutation("invalid expression node")
        op = node[0]
        if op in ("and", "or") and len(node) >= 3:
            todo.extend(node[1:])
        elif op == "not" and len(node) == 2:
            todo.append(node[1])
        elif op in ("type", "standing") and len(node) == 2:
            parameter(node[1], "type" if op == "type" else "term")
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


def candidate_types(spec, params):
    """Conservative upper bound on selectable structural types.

    Do not infer safety from current result membership or Boolean clauses.
    Scope validators must reject unknown candidate domains, including
    incompatible revised bindings.
    """
    names = spec["types"] if is_expression(spec) else ["type"]
    try:
        return frozenset(_id(params[name]) for name in names)
    except (KeyError, TypeError, InvalidMutation) as exc:
        raise InvalidMutation("unknown query candidate type domain") from exc


def binding_types(record, binding):
    data = record.get(binding).data["realization"]
    spec = record.get(data["query"]).data["realization"]
    return candidate_types(spec, data["params"])


def evaluate_expression(spec, params, reader, material, blocked):
    """Evaluate every branch against tracked reads, with no hidden callbacks."""
    def expect(oid, kind):
        if (oid, kind) not in reader.lookup("identity_of", (oid,)):
            raise InvalidMutation("query parameter has wrong identity kind")

    def live(oid, kind):
        if (oid, kind) not in reader.lookup("ontology_live_of", (oid,)):
            raise blocked(f"unavailable {kind} input {oid}")

    fields = validate_expression(spec, expect, material=material)
    validate_binding(spec, params, expect)
    for name, kind in sorted(spec["parameters"].items()):
        if kind != "json":
            live(params[name], kind)
    for field in sorted(fields):
        live(field, "field")
    candidates = {}
    for typ in sorted(candidate_types(spec, params)):
        for _, member in reader.lookup("type_members", (typ,)):
            candidates[member] = typ

    def matches(member, typ):
        # Iterative postorder; all children evaluated, not Python short
        # circuit. Empty property reads are dependencies as well.
        stack = [(spec["where"], False)]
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
            elif op == "type":
                values.append(typ == params[node[1]])
            elif op == "standing":
                values.append((params[node[1]], member) in reader.lookup("standing_of", (member,)))
            else:
                rows = reader.lookup("property_of", (member, node[1]))
                values.append(bool(rows) if op == "present" else not rows if op == "absent"
                              else (member, node[1], canonical(params[node[2]])) in rows)
        return values[0]

    result = []
    for member, typ in sorted(candidates.items()):
        (_, kind), = reader.lookup("identity_of", (member,))
        if kind not in material or spec["kind"] is not None and kind != spec["kind"]:
            continue
        if matches(member, typ):
            codes = reader.lookup("realization_code_of", (member,)) if spec["order"] == "code" else ()
            result.append((next(iter(codes))[0] if codes else "", member))
    return [member for _,member in sorted(result)]
