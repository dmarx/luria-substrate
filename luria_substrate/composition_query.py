"""Version 9 finite composition of native row-query bindings.

The expression is a typed relational tree. Each binding evaluates its
dependency graph against one tracked Reader, never reading the query
operator's own output. This is the semantic baseline, not a shared
physical compilation or recursive relation-definition engine.
"""
from hashlib import sha256

from .native import InvalidMutation, canonical
from .reachability import reachable

MAX_EXPRESSION_DEPTH = 32
MAX_EXPRESSION_NODES = 256
MAX_BINDING_DEPTH = 32
MAX_BINDINGS = 128


def is_composition(spec):
    return spec.get("version") == 9


def validate(spec, expect):
    if (set(spec) != {"version", "parameters", "expression"}
            or type(spec["version"]) is not int or spec["version"] != 9):
        raise InvalidMutation("invalid composition definition")
    params = spec["parameters"]
    if (type(params) is not dict or not params
            or any(type(k) is not str or not k.isidentifier()
                   or type(v) is not str or v not in ("type", "query_binding")
                   for k,v in params.items())):
        raise InvalidMutation("invalid composition parameters")
    used = set()
    nodes = 0

    def parameter(name, kind):
        if type(name) is not str or params.get(name) != kind:
            raise InvalidMutation("unknown or wrongly typed composition parameter")
        used.add(name)

    def pairs(values):
        if (type(values) is not list or not values
                or any(type(p) is not list or len(p) != 2
                       or any(type(n) is not str or not n.isidentifier() for n in p)
                       for p in values)
                or len({p[0] for p in values}) != len(values)):
            raise InvalidMutation("expected distinct named composition columns")
        return values

    def schema(node, depth):
        nonlocal nodes
        nodes += 1
        if depth > MAX_EXPRESSION_DEPTH or nodes > MAX_EXPRESSION_NODES:
            raise InvalidMutation("composition expression limit exceeded")
        if type(node) is not list or not node or type(node[0]) is not str:
            raise InvalidMutation("invalid composition node")
        op = node[0]
        if op == "input" and len(node) == 3:
            parameter(node[1], "query_binding")
            cols = pairs(node[2])
            for _, typ in cols:
                parameter(typ, "type")
            return tuple(tuple(p) for p in cols)
        if op == "project" and len(node) == 3:
            source = dict(schema(node[1],depth+1))
            cols = pairs(node[2])
            if any(old not in source for _,old in cols):
                raise InvalidMutation("unknown composition projection column")
            return tuple((name, source[old]) for name,old in cols)
        if op == "union" and len(node) >= 3:
            children = [schema(child,depth+1) for child in node[1:]]
            if any(c != children[0] for c in children[1:]):
                raise InvalidMutation("union requires identical named typed schemas")
            return children[0]
        if op == "reach" and len(node) == 2:
            cols = schema(node[1],depth+1)
            if len(cols) != 2 or cols[0][1] != cols[1][1]:
                raise InvalidMutation("reach requires two columns of the same declared type")
            return cols
        raise InvalidMutation("unsupported composition operator or arity")

    schema(spec["expression"],1)
    if used != params.keys():
        raise InvalidMutation("unused composition parameter")
    return set()


def evaluate(spec, params, load, blocked):
    """Return identity rows and revision/digest pins for direct inputs.

    Full witness rows remain independently addressable at their source
    bindings. The digest pins the complete input answer, including nested
    input manifests; it is not a path proof or a standalone capture.
    """
    if load is None:
        raise InvalidMutation("composition requires a tracked binding evaluator")
    inputs = {}
    refs = {}

    def visit(node):
        op = node[0]
        if op == "input":
            name,declared = node[1:]
            binding = params[name]
            result = load(binding)
            if result.get("result_kind") != "rows":
                raise blocked(f"composition input {name} is not structured rows")
            columns = result["columns"]
            by_name = {c["name"]:i for i,c in enumerate(columns)}
            if len(by_name) != len(columns):
                raise blocked(f"duplicate columns in composition input {name}")
            schema = tuple((col,params[typ]) for col,typ in declared)
            for col,typ in schema:
                if col not in by_name or columns[by_name[col]] != {
                        "name":col, "kind":"identity", "type":typ}:
                    raise blocked(f"incompatible composition input {name} column {col}")
            inputs[name] = {"binding":binding,
                **{k:result[k] for k in ("query","query_revision","binding_revision")},
                "result_digest":sha256(canonical(result).encode("ascii")).hexdigest()}
            output = set()
            for row in result["rows"]:
                selected = [row[by_name[col]] for col,_ in schema]
                for value in selected:
                    oid = value["id"]
                    if oid in refs and refs[oid] != value:
                        raise blocked("conflicting current identity references")
                    refs[oid] = value
                output.add(tuple(v["id"] for v in selected))
            return schema, output
        if op == "project":
            schema,rows = visit(node[1])
            positions = {col:i for i,(col,_) in enumerate(schema)}
            columns = [(new,positions[old]) for new,old in node[2]]
            return (tuple((new,schema[i][1]) for new,i in columns),
                    {tuple(row[i] for _,i in columns) for row in rows})
        if op == "union":
            children = [visit(c) for c in node[1:]]
            return children[0][0], set().union(*(rows for _,rows in children))
        if op == "reach":
            schema,rows = visit(node[1])
            adj = {}
            for source,target in rows:
                adj.setdefault(source,set()).add(target)
            return schema, {(root,node) for root in adj
                            for node in reachable(root, lambda x: adj.get(x,()))}
        raise InvalidMutation("unsupported composition operator")

    schema,rows = visit(spec["expression"])
    return {"result_kind":"rows",
            "columns":[{"name":name,"kind":"identity","type":typ} for name,typ in schema],
            "rows":[[refs[oid] for oid in row] for row in sorted(rows)],
            "inputs":inputs}
