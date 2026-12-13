"""Versioned finite connected relational matches over native asserted edges.

Logical semantics are distinct sets of projected identity tuples, with current
revision references on projected columns. A caller can retain an intermediate
witness by projecting its variable. No implicit proof or standing inference.
"""
from .native import InvalidMutation, canonical, _id
from .review_facts import current, ref

FIELDS = frozenset(("version", "variables", "parameters", "edges", "filters", "project"))
KINDS = frozenset(("type", "predicate", "term", "json"))


def row_result(spec):
    return spec.get("version") in (6, 7)


def validate(spec, expect):
    """Validate syntax, connectedness and explicit parameter use."""
    version = spec.get("version")
    if (type(version) is not int or version not in (6, 7)
            or set(spec) != (FIELDS | {"absent"} if version == 7 else FIELDS)):
        raise InvalidMutation("invalid relational query definition")
    variables, params = spec["variables"], spec["parameters"]
    if (type(variables) is not dict or not variables or
            any(type(k) is not str or not k.isidentifier() for k in variables) or
            type(params) is not dict or any(type(k) is not str or not k.isidentifier()
                or type(v) is not str or v not in KINDS for k, v in params.items())):
        raise InvalidMutation("invalid relational variable or parameter declarations")
    used, fields = set(), set()

    def parameter(name, kind):
        if type(name) is not str or params.get(name) != kind:
            raise InvalidMutation("unknown or wrongly typed relational parameter")
        used.add(name)

    def variable(name):
        if type(name) is not str or name not in variables:
            raise InvalidMutation("unknown relational variable")

    for value in variables.values():
        parameter(value, "type")
    edges = spec["edges"]
    if type(edges) is not list:
        raise InvalidMutation("edges must be an ordered list")
    adjacent = {v: set() for v in variables}
    for edge in edges:
        if type(edge) is not list or len(edge) != 3:
            raise InvalidMutation("invalid relational edge")
        source, predicate, target = edge
        variable(source)
        variable(target)
        parameter(predicate, "predicate")
        adjacent[source].add(target)
        adjacent[target].add(source)
    # A connected pattern permits a bounded keyed walk; reject implicit
    # Cartesian products in this increment.
    seen, pending = set(), [min(variables)]
    while pending:
        node = pending.pop()
        if node not in seen:
            seen.add(node)
            pending.extend(adjacent[node] - seen)
    if seen != variables.keys():
        raise InvalidMutation("relational pattern must be connected")
    filters = spec["filters"]
    if type(filters) is not list:
        raise InvalidMutation("filters must be an ordered list")
    def validate_filter(f):
        if type(f) is not list or not f:
            raise InvalidMutation("invalid relational filter")
        if f[0] in ("standing", "not-standing") and len(f) == 2:
            parameter(f[1], "term")
        elif f[0] == "eq" and len(f) == 3:
            field = _id(f[1])
            expect(field, "field")
            fields.add(field)
            parameter(f[2], "json")
        else:
            raise InvalidMutation("unsupported relational filter")

    for f in filters:
        if type(f) is not list or len(f) not in (3, 4):
            raise InvalidMutation("invalid relational filter")
        variable(f[0])
        validate_filter(f[1:])
    # Each anti-join ranges over one explicitly typed, adjacent witness.
    # All outer variables are bound by the positive conjunction first.
    # This is not arbitrary nested negation or recursion through negation.
    if version == 7:
        if type(spec["absent"]) is not list or not spec["absent"]:
            raise InvalidMutation("absence must be a nonempty list")
        for absence in spec["absent"]:
            if type(absence) is not dict or set(absence) != {
                    "anchor", "predicate", "direction", "type", "filters"}:
                raise InvalidMutation("invalid bounded absence clause")
            variable(absence["anchor"])
            parameter(absence["predicate"], "predicate")
            parameter(absence["type"], "type")
            if absence["direction"] not in ("incoming", "outgoing"):
                raise InvalidMutation("invalid absence direction")
            if type(absence["filters"]) is not list:
                raise InvalidMutation("absence filters must be an ordered list")
            for f in absence["filters"]:
                validate_filter(f)
    projection = spec["project"]
    if type(projection) is not list or not projection:
        raise InvalidMutation("relational projection must be nonempty")
    for name in projection:
        variable(name)
    if len(set(projection)) != len(projection):
        raise InvalidMutation("duplicate projected column")
    if used != params.keys():
        raise InvalidMutation("unused relational parameter declaration")
    return fields


def evaluate(spec, params, reader):
    """Evaluate a connected conjunction using only the caller's tracked Reader.

    Start at a deterministic type partition; extend via keyed incoming or
    outgoing edges. All live matched nodes have the declared exact type.
    Supersession alone does not exclude a node. Edges are distinct asserted
    triples, not relation-assertion instances; different intermediate node
    identities can be retained as distinct witnesses in the projection.
    """
    variables = spec["variables"]
    edges = spec["edges"]
    filters = {name: [] for name in variables}
    for f in spec["filters"]:
        filters[f[0]].append(f)
    # Cache only within this evaluation/Reader; each binding subscribes
    # independently, including empty adjacency and unavailable endpoints.
    objects = {}

    def obj(oid):
        if oid not in objects:
            objects[oid] = current(reader, oid)
        return objects[oid]

    def eligible_type(oid, typ, tests):
        value = obj(oid)
        if value is None:
            return False
        data = value["data"]
        if data["withdrawn"] or data["type_id"] != typ:
            return False
        for f in tests:
            if f[0] == "standing" and data["standing"] != params[f[1]]:
                return False
            if f[0] == "not-standing" and data["standing"] == params[f[1]]:
                return False
            if f[0] == "eq" and (f[1] not in data["properties"] or
                    canonical(data["properties"][f[1]]) != canonical(params[f[2]])):
                return False
        return True

    def eligible(name, oid):
        return eligible_type(oid, params[variables[name]], [f[1:] for f in filters[name]])

    def absent(clause, bound):
        anchor = bound[clause["anchor"]]
        pred = params[clause["predicate"]]
        if clause["direction"] == "outgoing":
            candidates = {t for _, _, t in reader.lookup("outgoing", (anchor, pred))}
        else:
            candidates = {s for s, _, _ in reader.lookup("incoming", (pred, anchor))}
        # Read the complete matching adjacency and every potential witness's
        # current revision (even when one already suffices). Empty matches
        # remain dependencies; no cached answer shared across bindings.
        matched = [eligible_type(x, params[clause["type"]], clause["filters"])
                   for x in sorted(candidates)]
        return not any(matched)

    def edge_targets(source, predicate, target, bound):
        if source in bound:
            return reader.lookup("outgoing", (bound[source], predicate))
        return reader.lookup("incoming", (predicate, bound[target]))

    # Dict keys are canonicalized by native JSON. Choose lexicographic seed
    # and the first connected edge in declared order, never physical IDs.
    seed = min(variables)
    pending = [{seed: oid} for _, oid in sorted(reader.lookup("type_members", (params[variables[seed]],)))
               if eligible(seed, oid)]
    bound_names = {seed}
    todo = list(edges)
    while todo:
        index = next(i for i, (s, _, t) in enumerate(todo)
                     if s in bound_names or t in bound_names)
        s, pred, t = todo.pop(index)
        predicate = params[pred]
        expanded = []
        for bound in pending:
            for src, _, dst in sorted(edge_targets(s, predicate, t, bound)):
                if s == t and src != dst:
                    continue
                if (s in bound and bound[s] != src) or (t in bound and bound[t] != dst):
                    continue
                if (s not in bound and not eligible(s, src)) or (t not in bound and not eligible(t, dst)):
                    continue
                expanded.append({**bound, s: src, t: dst})
        pending = expanded
        bound_names.update((s, t))
    if spec["version"] == 7:
        pending = [bound for bound in pending
                   if all([absent(clause, bound) for clause in spec["absent"]])]
    columns = spec["project"]
    rows = sorted({tuple(b[name] for name in columns) for b in pending})
    return {"result_kind": "rows",
            "columns": [{"name": name, "kind": "identity", "type": params[variables[name]]}
                        for name in columns],
            "rows": [[ref(obj(oid)) for oid in row] for row in rows]}
