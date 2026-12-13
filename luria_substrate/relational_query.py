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
    return spec.get("version") in (6, 7, 8, 9, 10, 11)


def validate(spec, expect):
    """Validate syntax, connectedness and explicit parameter use."""
    version = spec.get("version")
    if (type(version) is not int or version not in (6, 7, 8)
            or set(spec) != (FIELDS | {"absent"} if version >= 7 else FIELDS)):
        raise InvalidMutation("invalid relational query definition")
    variables, params = spec["variables"], spec["parameters"]
    if (type(variables) is not dict or not variables or
            any(type(k) is not str or not k.isidentifier() for k in variables) or
            type(params) is not dict or any(type(k) is not str or not k.isidentifier()
                or type(v) is not str or v not in (KINDS | {"vocabulary"} if version == 8 else KINDS)
                for k, v in params.items())):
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
    def value_expression(node):
        """Validate scalar/list-valued expression, not a Boolean or set."""
        while True:
            if type(node) is not list or not node or type(node[0]) is not str:
                raise InvalidMutation("invalid relational value expression")
            op = node[0]
            if op == "at" and len(node) == 3 and type(node[2]) is int and node[2] >= 0:
                node = node[1]
                continue
            if op == "field" and len(node) == 2:
                field = _id(node[1])
                expect(field, "field")
                fields.add(field)
                return
            if op == "param" and len(node) == 2 and type(node[1]) is str:
                kind = params.get(node[1])
                if kind in ("json", "term"):
                    parameter(node[1], kind)
                    return
            raise InvalidMutation("unsupported relational value expression")

    def validate_predicate(expression):
        # Same Boolean node shapes as native text predicates. Walk every
        # branch, including those that cannot affect today's match.
        todo = [expression]
        while todo:
            node = todo.pop()
            if type(node) is not list or not node or type(node[0]) is not str:
                raise InvalidMutation("invalid relational predicate node")
            op = node[0]
            if op in ("and", "or") and len(node) >= 3:
                todo.extend(node[1:])
            elif op == "not" and len(node) == 2:
                todo.append(node[1])
            elif op == "standing" and len(node) == 2:
                parameter(node[1], "term")
            elif version == 8 and op in ("eq", "in", "present") and len(node) == (2 if op == "present" else 3):
                value_expression(node[1])
                if op != "present":
                    collection = node[2]
                    if (op == "in" and type(collection) is list and len(collection) == 2
                            and collection[0] == "vocabulary"):
                        parameter(collection[1], "vocabulary")
                    else:
                        value_expression(collection)
            elif version < 8 and op in ("present", "eq") and len(node) == (3 if op == "eq" else 2):
                field = _id(node[1])
                expect(field, "field")
                fields.add(field)
                if op == "eq":
                    parameter(node[2], "json")
            else:
                raise InvalidMutation("unsupported relational predicate operator or arity")

    for f in filters:
        if type(f) is not list or not f:
            raise InvalidMutation("invalid relational filter")
        variable(f[0])
        if version == 6:
            # Preserve the exact legacy authoring shape. New operators are
            # never retroactively assigned meaning in a v6 definition.
            if not ((len(f) == 3 and f[1] in ("standing", "not-standing"))
                    or (len(f) == 4 and f[1] == "eq")):
                raise InvalidMutation("unsupported v6 relational filter")
            validate_predicate(_legacy_predicate(f[1:]))
        else:
            if len(f) != 2:
                raise InvalidMutation("relational filter requires variable and predicate expression")
            validate_predicate(f[1])
    # Each anti-join ranges over one explicitly typed, adjacent witness.
    # All outer variables are bound by the positive conjunction first.
    # This is not arbitrary nested negation or recursion through negation.
    if version >= 7:
        if type(spec["absent"]) is not list:
            raise InvalidMutation("absence must be a list")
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
                validate_predicate(f)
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


def output_columns(spec, params):
    """Resolve the projection of an already validated relational definition."""
    return [{"name":name,"kind":"identity","type":params[spec["variables"][name]]}
            for name in spec["project"]]


def _legacy_predicate(node):
    """Interpret only the already-versioned v6 spelling."""
    if node[0] == "not-standing":
        return ["not", ["standing", node[1]]]
    return node


_MISSING = object()


def _value(node, data, params):
    """Read authored JSON or a parameter; positions are never filtered."""
    positions = []
    while node[0] == "at":
        positions.append(node[2])
        node = node[1]
    value = (data["properties"].get(node[1], _MISSING) if node[0] == "field"
             else params[node[1]])
    for i in reversed(positions):
        value = value[i] if type(value) is list and i < len(value) else _MISSING
    return value


def _matches(expression, data, params, version, vocabulary):
    """Iterative Boolean evaluation on an already eligible live identity."""
    values = []
    todo = [(expression, False)]
    while todo:
        node, ready = todo.pop()
        op = node[0]
        if op in ("and", "or", "not"):
            if not ready:
                todo.append((node, True))
                todo.extend((child, False) for child in reversed(node[1:]))
            else:
                count = len(node) - 1
                children = values[-count:]
                del values[-count:]
                values.append(all(children) if op == "and" else
                              any(children) if op == "or" else not children[0])
        elif op == "standing":
            values.append(data["standing"] == params[node[1]])
        elif version == 8 and op in ("present", "eq", "in"):
            left = _value(node[1], data, params)
            if op == "present":
                values.append(left is not _MISSING)
            elif op == "in" and node[2][0] == "vocabulary":
                # A vocabulary is an unordered set of eligible live term
                # identities, not a list that supports positional access.
                values.append(type(left) is str and left in vocabulary(params[node[2][1]]))
            else:
                right = _value(node[2], data, params)
                if op == "in":
                    values.append(left is not _MISSING and type(right) is list and
                                  any(canonical(left) == canonical(x) for x in right))
                else:
                    values.append(left is not _MISSING and right is not _MISSING and
                                  canonical(left) == canonical(right))
        elif op == "present":
            values.append(node[1] in data["properties"])
        elif op == "eq":
            values.append(node[1] in data["properties"] and
                          canonical(data["properties"][node[1]]) == canonical(params[node[2]]))
        else:
            raise InvalidMutation("unsupported relational predicate")
    return values[0]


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
        filters[f[0]].append(_legacy_predicate(f[1:]) if spec["version"] == 6 else f[1])
    # Cache only within this evaluation/Reader; each binding subscribes
    # independently, including empty adjacency and unavailable endpoints.
    objects = {}

    def obj(oid):
        if oid not in objects:
            objects[oid] = current(reader, oid)
        return objects[oid]

    vocabularies = {}

    def vocabulary(oid):
        # Definition and live-term reads belong to this binding's Reader.
        # A vocabulary input is already checked for live availability by
        # evaluate_expression, even if the candidate domain is empty.
        if oid not in vocabularies:
            definition = obj(oid)["data"]["ontology"]
            vocabularies[oid] = {term for term in definition["members"]
                                 if (term, "term") in reader.lookup("ontology_live_of", (term,))}
        return vocabularies[oid]

    def eligible_type(oid, typ, tests):
        value = obj(oid)
        if value is None:
            return False
        data = value["data"]
        if data["withdrawn"] or data["type_id"] != typ:
            return False
        # Type/lifecycle eligibility is outside the Boolean expression;
        # negation never makes a withdrawn or wrong-type object eligible.
        return all([_matches(f, data, params, spec["version"], vocabulary) for f in tests])

    def eligible(name, oid):
        return eligible_type(oid, params[variables[name]], filters[name])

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
    if spec["version"] >= 7:
        pending = [bound for bound in pending
                   if all([absent(clause, bound) for clause in spec["absent"]])]
    columns = spec["project"]
    rows = sorted({tuple(b[name] for name in columns) for b in pending})
    return {"result_kind": "rows",
            "columns": output_columns(spec, params),
            "rows": [[ref(obj(oid)) for oid in row] for row in rows]}
