"""Versioned finite composition of native row-query bindings.

The expression is a typed relational tree. Each binding evaluates its
dependency graph against one tracked Reader, never reading the query
operator's own output. This is the semantic baseline, not a shared
physical compilation or recursive relation-definition engine.
"""
from hashlib import sha256
import json

from .native import InvalidMutation, canonical, _id
from .review_facts import current, ref
from .reachability import reachable

MAX_EXPRESSION_DEPTH = 32
MAX_EXPRESSION_NODES = 256
MAX_BINDING_DEPTH = 32
MAX_BINDINGS = 128

_MISSING = object()
_SCALARS = {"integer", "number", "text"}


def _scalar_marker(value):
    return None if value == ["integer"] else tuple(value)


def _identity(typ):
    return type(typ) is str


def _column(name,typ):
    return ({"name":name,"kind":"identity","type":typ} if _identity(typ) else
            {"name":name,"kind":"integer" if typ is None else typ[0]})


def _typed(value,kind):
    if kind == "integer":
        return value if type(value) is int else _MISSING
    if kind == "number-or-bool" and type(value) is bool:
        return int(value)
    if kind in ("number", "number-or-bool"):
        return value if type(value) in (int,float) else _MISSING
    return value if kind == "text" and type(value) is str else _MISSING


def is_composition(spec):
    return spec.get("version") in (9, 10, 11)


def validate(spec, expect):
    fields, _ = contract(spec, expect)
    return fields


def contract(spec, expect):
    """Validate once and retain the symbolic output schema."""
    if (set(spec) != {"version", "parameters", "expression"}
            or type(spec["version"]) is not int or spec["version"] not in (9, 10, 11)):
        raise InvalidMutation("invalid composition definition")
    version = spec["version"]
    params = spec["parameters"]
    if (type(params) is not dict or not params
            or any(type(k) is not str or not k.isidentifier()
                   or type(v) is not str or v not in (("type", "query_binding", "json") if version==11 else ("type", "query_binding"))
                   for k,v in params.items())):
        raise InvalidMutation("invalid composition parameters")
    used, fields = set(), set()
    nodes = 0

    def parameter(name, kind):
        if type(name) is not str or params.get(name) != kind:
            raise InvalidMutation("unknown or wrongly typed composition parameter")
        used.add(name)

    def name(value):
        return type(value) is str and value.isidentifier()

    def scalar(value):
        return (type(value) is list and len(value)==1 and type(value[0]) is str
                and value[0] in (_SCALARS if version==11 else {"integer"}))

    def pairs(values, *, input_columns=False):
        def valid(p):
            return (type(p) is list and len(p) == 2 and name(p[0])
                    and (name(p[1]) or (version >= 10 and input_columns and scalar(p[1]))))
        if (type(values) is not list or not values
                or not all(valid(p) for p in values)
                or len({p[0] for p in values}) != len(values)):
            raise InvalidMutation("expected distinct named composition columns")
        return values

    def value_expression(node, source, depth):
        nonlocal nodes
        nodes += 1
        if depth > MAX_EXPRESSION_DEPTH or nodes > MAX_EXPRESSION_NODES:
            raise InvalidMutation("composition expression limit exceeded")
        if type(node) is not list or not node or type(node[0]) is not str:
            raise InvalidMutation("invalid scalar expression")
        op=node[0]
        if op=="param" and len(node)==2:
            parameter(node[1],"json")
        elif op=="column" and len(node)==2 and name(node[1]) and node[1] in source and not _identity(source[node[1]]):
            pass
        elif op in ("field","code") and len(node)==(3 if op=="field" else 2):
            if not name(node[1]) or node[1] not in source or not _identity(source[node[1]]):
                raise InvalidMutation("material value requires identity column")
            if op=="field":
                field=_id(node[2])
                expect(field,"field")
                fields.add(field)
        elif op=="at" and len(node)==3 and type(node[2]) is int and node[2]>=0:
            value_expression(node[1],source,depth+1)
        elif op=="as" and len(node)==3 and node[1] in ("integer","number","number-or-bool","text"):
            value_expression(node[2],source,depth+1)
        elif op=="fallback" and len(node)>=3:
            for child in node[1:]:
                value_expression(child,source,depth+1)
        elif op=="ordinal" and len(node)==3 and type(node[2]) is list and node[2] and all(type(v) is str for v in node[2]) and len(set(node[2]))==len(node[2]):
            value_expression(node[1],source,depth+1)
        else:
            raise InvalidMutation("unsupported scalar operator or arity")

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
                if not scalar(typ):
                    parameter(typ, "type")
            # Scalar markers are distinct from all type parameter names.
            return tuple((col,_scalar_marker(typ) if scalar(typ) else typ) for col,typ in cols)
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
            if len(cols) != 2 or not _identity(cols[0][1]) or cols[0][1] != cols[1][1]:
                raise InvalidMutation("reach requires two columns of the same declared type")
            return cols
        if version >= 10 and op == "group-count" and len(node) == 5:
            universe = schema(node[1],depth+1)
            members = dict(schema(node[2],depth+1))
            names, count = node[3:]
            if (type(names) is not list or len(names)!=2 or not all(name(n) for n in names)
                    or names[0]==names[1] or not name(count)):
                raise InvalidMutation("invalid count column declaration")
            group,member = names
            if (len(universe)!=1 or universe[0][0]!=group or not _identity(universe[0][1])
                    or group not in members or members[group]!=universe[0][1]
                    or member not in members or not _identity(members[member]) or count==group):
                raise InvalidMutation("group-count requires explicit typed identity group and member columns")
            return universe+((count,None),)
        if version==11 and op=="extend" and len(node)==3:
            source=schema(node[1],depth+1)
            additions=node[2]
            if type(additions) is not list or not additions:
                raise InvalidMutation("extend requires scalar columns")
            names=set(dict(source))
            extra=[]
            for entry in additions:
                if (type(entry) is not list or len(entry)!=3 or not name(entry[0])
                        or entry[0] in names or not scalar(entry[1])):
                    raise InvalidMutation("invalid or duplicate extended column")
                col,typ,expr=entry
                value_expression(expr,dict(source),depth+1)
                names.add(col)
                extra.append((col,_scalar_marker(typ)))
            return source+tuple(extra)
        if version==11 and op=="order" and len(node)==3:
            # Ordering is a result boundary, not an implicit ordering of
            # intermediate set relations. Only root or direct child of take.
            if depth!=1 and not (depth==2 and spec["expression"][0]=="take"):
                raise InvalidMutation("order must be at result boundary")
            source=schema(node[1],depth+1)
            keys=pairs(node[2])
            if any(col not in dict(source) or direction not in ("asc","desc") for col,direction in keys):
                raise InvalidMutation("invalid order key or direction")
            return source
        if version==11 and op=="take" and len(node)==3 and depth==1:
            child=node[1]
            if type(child) is not list or not child or child[0]!="order":
                raise InvalidMutation("take requires explicit order")
            limit=node[2]
            if type(limit) is not list or len(limit)!=2 or limit[0]!="param":
                raise InvalidMutation("take requires JSON limit parameter")
            parameter(limit[1],"json")
            return schema(child,depth+1)
        raise InvalidMutation("unsupported composition operator or arity")

    output = schema(spec["expression"],1)
    if used != params.keys():
        raise InvalidMutation("unused composition parameter")
    return fields, output


def output_columns(schema, params):
    """Resolve validated symbolic columns against typed binding parameters."""
    return [_column(name,params[typ] if _identity(typ) else typ)
            for name,typ in schema]


def evaluate(spec, params, load, blocked, *, reader=None):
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
    objects = {}

    def decoded(value,typ):
        # Number and text use canonical JSON internally: distinct 1 and
        # 1.0 stay distinct rows, with numeric comparison at order boundary.
        return json.loads(value) if type(typ) is tuple else value

    def encoded(value,typ):
        return canonical(value) if type(typ) is tuple else value

    def value_expression(node, row, columns):
        op=node[0]
        if op=="param":
            return params[node[1]]
        if op=="column":
            i,typ=columns[node[1]]
            return decoded(row[i],typ)
        if op in ("field","code"):
            i,_=columns[node[1]]
            oid=row[i]
            if oid not in objects:
                obj=current(reader,oid)
                if obj is None or obj["data"]["withdrawn"] or ref(obj)!=refs[oid]:
                    raise blocked("unavailable projected identity "+oid)
                objects[oid]=obj["data"]
            data=objects[oid]
            return data["properties"].get(node[2],_MISSING) if op=="field" else (data["code"] if data["code"] is not None else _MISSING)
        if op=="at":
            v=value_expression(node[1],row,columns)
            return v[node[2]] if type(v) is list and node[2]<len(v) else _MISSING
        if op=="as":
            return _typed(value_expression(node[2],row,columns),node[1])
        if op=="fallback":
            # Evaluate all operands against the tracked reader.
            values=[value_expression(child,row,columns) for child in node[1:]]
            return next((v for v in values if v is not _MISSING),_MISSING)
        if op=="ordinal":
            v=value_expression(node[1],row,columns)
            return node[2].index(v) if type(v) is str and v in node[2] else _MISSING
        raise InvalidMutation("unsupported scalar expression")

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
            schema = tuple((col,_scalar_marker(typ) if type(typ) is list else params[typ]) for col,typ in declared)
            for col,typ in schema:
                expected = _column(col,typ)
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
                    if not _identity(typ):
                        if _typed(value,"integer" if typ is None else typ[0]) is _MISSING:
                            raise blocked("invalid scalar input cell")
                        values.append(encoded(value,typ))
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
        if op=="extend":
            schema,rows=visit(node[1],path+(1,))
            columns={col:(i,typ) for i,(col,typ) in enumerate(schema)}
            extra=[(col,_scalar_marker(typ),expr) for col,typ,expr in node[2]]
            output=set()
            for row in sorted(rows):
                cells=[]
                for col,typ,expr in extra:
                    value=_typed(value_expression(expr,row,columns),"integer" if typ is None else typ[0])
                    if value is _MISSING:
                        raise blocked("missing or incompatible scalar projection: "+col)
                    cells.append(encoded(value,typ))
                output.add(row+tuple(cells))
            return schema+tuple((col,typ) for col,typ,_ in extra),output
        if op=="order":
            schema,rows=visit(node[1],path+(1,))
            columns={col:(i,typ) for i,(col,typ) in enumerate(schema)}
            ordered=sorted(rows)
            # Canonical full tuple is the final deterministic tie-break.
            for col,direction in reversed(node[2]):
                i,typ=columns[col]
                ordered.sort(key=lambda row:decoded(row[i],typ),reverse=direction=="desc")
            return schema,ordered
        if op=="take":
            limit=params[node[2][1]]
            if type(limit) is not int or limit<0:
                raise blocked("take limit must be a nonnegative integer")
            schema,rows=visit(node[1],path+(1,))
            return schema,rows[:limit]
        raise InvalidMutation("unsupported composition operator")

    schema,rows = visit(spec["expression"])
    ordered = rows if type(rows) is list else sorted(rows)
    result = {"result_kind":"rows",
              "columns":[_column(name,typ) for name,typ in schema],
              "rows":[[refs[value] if _identity(typ) else decoded(value,typ)
                       for (_,typ),value in zip(schema,row,strict=True)] for row in ordered],
              "inputs":inputs}
    if spec["version"] >= 10:
        result["aggregates"] = sorted(aggregates,key=lambda a:a["path"])
    return result
