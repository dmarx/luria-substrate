"""Versioned finite composition of native row-query bindings.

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
    return spec.get("version") in (9, 10)


def validate(spec, expect):
    if (set(spec) != {"version", "parameters", "expression"}
            or type(spec["version"]) is not int or spec["version"] not in (9, 10)):
        raise InvalidMutation("invalid composition definition")
    version = spec["version"]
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

    def name(value):
        return type(value) is str and value.isidentifier()

    def pairs(values, *, input_columns=False):
        def valid(p):
            return (type(p) is list and len(p) == 2 and name(p[0])
                    and (name(p[1]) or (version == 10 and input_columns
                                         and p[1] == ["integer"])))
        if (type(values) is not list or not values
                or not all(valid(p) for p in values)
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
            cols = pairs(node[2], input_columns=True)
            for _, typ in cols:
                if typ != ["integer"]:
                    parameter(typ, "type")
            # None is the integer schema marker, distinct from every type
            # parameter name, even a parameter named "integer".
            return tuple((col,None if typ==["integer"] else typ) for col,typ in cols)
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
            if len(cols) != 2 or cols[0][1] is None or cols[0][1] != cols[1][1]:
                raise InvalidMutation("reach requires two columns of the same declared type")
            return cols
        if version == 10 and op == "group-count" and len(node) == 5:
            universe = schema(node[1],depth+1)
            members = dict(schema(node[2],depth+1))
            names, count = node[3:]
            if (type(names) is not list or len(names)!=2 or not all(name(n) for n in names)
                    or names[0]==names[1] or not name(count)):
                raise InvalidMutation("invalid count column declaration")
            group,member = names
            if (len(universe)!=1 or universe[0][0]!=group or universe[0][1] is None
                    or group not in members or members[group]!=universe[0][1]
                    or member not in members or members[member] is None or count==group):
                raise InvalidMutation("group-count requires explicit typed identity group and member columns")
            return universe+((count,None),)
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
    aggregates = []

    def visit(node, path=()):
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
            schema = tuple((col,None if typ==["integer"] else params[typ]) for col,typ in declared)
            for col,typ in schema:
                expected = ({"name":col,"kind":"integer"} if typ is None else
                            {"name":col,"kind":"identity","type":typ})
                if col not in by_name or columns[by_name[col]] != expected:
                    raise blocked(f"incompatible composition input {name} column {col}")
            inputs[name] = {"binding":binding,
                **{k:result[k] for k in ("query","query_revision","binding_revision")},
                "result_digest":sha256(canonical(result).encode("ascii")).hexdigest()}
            output = set()
            for row in result["rows"]:
                selected = [row[by_name[col]] for col,_ in schema]
                values = []
                for (_,typ),value in zip(schema,selected,strict=True):
                    if typ is None:
                        if type(value) is not int:
                            raise blocked("invalid integer input cell")
                        values.append(value)
                    else:
                        oid = value["id"]
                        if oid in refs and refs[oid] != value:
                            raise blocked("conflicting current identity references")
                        refs[oid] = value
                        values.append(oid)
                output.add(tuple(values))
            return schema, output
        if op == "project":
            schema,rows = visit(node[1],path+(1,))
            positions = {col:i for i,(col,_) in enumerate(schema)}
            columns = [(new,positions[old]) for new,old in node[2]]
            return (tuple((new,schema[i][1]) for new,i in columns),
                    {tuple(row[i] for _,i in columns) for row in rows})
        if op == "union":
            children = [visit(c,path+(i,)) for i,c in enumerate(node[1:],1)]
            return children[0][0], set().union(*(rows for _,rows in children))
        if op == "reach":
            schema,rows = visit(node[1],path+(1,))
            adj = {}
            for source,target in rows:
                adj.setdefault(source,set()).add(target)
            return schema, {(root,node) for root in adj
                            for node in reachable(root, lambda x: adj.get(x,()))}
        if op == "group-count":
            universe,groups = visit(node[1],path+(1,))
            schema,rows = visit(node[2],path+(2,))
            names,count = node[3:]
            positions = {col:i for i,(col,_) in enumerate(schema)}
            g,m = (positions[n] for n in names)
            members = {group:set() for group, in groups}
            for row in rows:
                if row[g] in members:
                    members[row[g]].add(row[m])
            # Retain contributing distinct identities at this exact
            # expression occurrence, independently of subsequent projection.
            aggregates.append({"path":list(path),"operation":"group-count",
                "groups":[{"group":refs[group],"members":[refs[member] for member in sorted(ids)]}
                          for group,ids in sorted(members.items())]})
            return universe+((count,None),), {(group,len(ids)) for group,ids in members.items()}
        raise InvalidMutation("unsupported composition operator")

    schema,rows = visit(spec["expression"])
    result = {"result_kind":"rows",
              "columns":[{"name":name,"kind":"integer"} if typ is None else
                         {"name":name,"kind":"identity","type":typ} for name,typ in schema],
              "rows":[[value if typ is None else refs[value]
                       for (_,typ),value in zip(schema,row,strict=True)] for row in sorted(rows)],
              "inputs":inputs}
    if spec["version"] == 10:
        result["aggregates"] = sorted(aggregates,key=lambda a:a["path"])
    return result
