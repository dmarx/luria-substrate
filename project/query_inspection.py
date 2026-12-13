"""Read-only inspection of live native query interfaces (#134).

No new evaluation, inferred schema for blocked answers, or explanation of
semantic warrant. Inspect the same maintained answer a consumer sees,
alongside exact authored definition and binding revisions.
"""
from hashlib import sha256
import json

from luria_substrate import InvalidMutation
from luria_substrate.native import canonical, _id
from luria_substrate.query_expression import candidate_types, is_expression


def _pin(rev):
    return {"id":rev.id,"kind":rev.kind,"revision":rev.number,"commit":rev.commit,
            "withdrawn":rev.data["withdrawn"],"code":rev.data["code"],
            "properties":rev.data["properties"]}


def _parameters(spec):
    if is_expression(spec):
        return spec["parameters"]
    return {"type":"type",**({"standing":"term"} if spec["standing"] else {}),
            **({"value":"json"} if spec["field"] is not None else {})}


def inspect_binding(record, binding, *, max_bindings=128):
    """Inspect declared binding edges and observed live answer interfaces.

    Traverse the *authored current* dependency graph, including blocked
    nodes. Each binding is described once. Repeated edges retain distinct
    parameter names. A truncated graph is not a complete dependency
    statement. No read of private kernel partitions or query execution.
    """
    _id(binding)
    if type(max_bindings) is not int or not 1<=max_bindings<=4096:
        raise ValueError("max_bindings must be an integer in 1..4096")
    with record.snapshot() as head:
        root=record.get(binding)
        if root is None or root.kind!="query_binding":
            raise InvalidMutation("expected query binding")
        nodes={};edges=[];pending=[binding];queued={binding};omitted=set()
        while pending:
            oid=pending.pop(0)
            if len(nodes)>=max_bindings:
                omitted.add(oid)
                continue
            rev=record.get(oid)
            if rev is None or rev.kind!="query_binding":
                nodes[oid]={"binding":None,"status":"unavailable"}
                continue
            data=rev.data["realization"]
            query=record.get(data["query"])
            spec=query.data["realization"] if query is not None and query.kind=="query" else None
            node={"binding":_pin(rev),"query":_pin(query) if spec is not None else None,
                  "definition":spec,"bound_parameters":data["params"],"declared_parameters":None,
                  "parameter_mismatch":None,"status":"unavailable","result_interface":None,
                  "static_candidate_types":None}
            nodes[oid]=node
            if spec is not None:
                kinds=_parameters(spec)
                node["declared_parameters"]=kinds
                node["parameter_mismatch"]={"missing":sorted(kinds.keys()-data["params"].keys()),
                    "extra":sorted(data["params"].keys()-kinds.keys())}
                for name,kind in sorted(kinds.items()):
                    if kind!="query_binding" or name not in data["params"]:
                        continue
                    target=data["params"][name]
                    try:
                        _id(target)
                    except (ValueError,InvalidMutation,TypeError):
                        edges.append({"from":oid,"parameter":name,"to":None,
                                      "invalid_value":target})
                        continue
                    edges.append({"from":oid,"parameter":name,"to":target})
                    if target not in queued:
                        pending.append(target);queued.add(target)
            rows=record.lookup("query_result_of",(oid,))
            if not rows:
                continue
            _,status,raw=next(iter(rows))
            result=json.loads(raw)
            node["status"]=status
            if status!="ok":
                node["diagnostic"]=result.get("error")
                continue
            # Actual maintained result, not a schema guessed from samples.
            kind=result.get("result_kind","material")
            node["result_interface"]={
                "kind":kind,"columns":result.get("columns"),
                "row_count":len(result["rows"] if "rows" in result else result["members"]),
                "query_revision":result["query_revision"],
                "binding_revision":result["binding_revision"],
                "digest":sha256(canonical(result).encode("ascii")).hexdigest(),
                "inputs":result.get("inputs")}
            if spec is not None:
                try:
                    node["static_candidate_types"]=sorted(candidate_types(spec,data["params"]))
                except InvalidMutation:
                    # Unknown means no static scope claim, not empty scope.
                    pass
        # Iterative graph walk; report back edges as cycle witnesses, not
        # a complete enumeration of all elementary cycles. Omitted nodes
        # cannot justify a claim that the entire graph is acyclic.
        adjacency={oid:[] for oid in nodes}
        for edge in edges:
            if edge["to"] in nodes:
                adjacency[edge["from"]].append(edge["to"])
        colors={};cycles=[]
        for start in sorted(nodes):
            if start in colors:
                continue
            active=[start];positions={start:0};colors[start]="active"
            stack=[iter(sorted(set(adjacency[start])))]
            while stack:
                target=next(stack[-1],None)
                if target is None:
                    finished=active.pop();positions.pop(finished);stack.pop()
                    colors[finished]="done"
                    continue
                if colors.get(target)=="active":
                    cycles.append(active[positions[target]:]+[target])
                elif target not in colors:
                    positions[target]=len(active);active.append(target)
                    colors[target]="active";stack.append(iter(sorted(set(adjacency[target]))))
        return {"head":head,"root":binding,"nodes":nodes,"edges":edges,
                "cycle_witnesses":cycles,"truncated":bool(omitted),
                "omitted":sorted(omitted)}


def consumers(record, binding):
    """Direct authored consumers of a binding, including withdrawn ones.

    Scan definitions under one snapshot. Not a maintained reverse index,
    not a proof that all physical reads or semantic reliance are listed.
    """
    _id(binding)
    with record.snapshot() as head:
        out=[]
        for oid,kind in sorted(record.facts("identity")):
            if kind!="query_binding":
                continue
            rev=record.get(oid)
            data=rev.data["realization"]
            query=record.get(data["query"])
            if query is None or query.kind!="query":
                continue
            spec=query.data["realization"]
            for name,kind in sorted(_parameters(spec).items()):
                if kind=="query_binding" and data["params"].get(name)==binding:
                    out.append({"binding":_pin(rev),"query":_pin(query),"parameter":name})
        return {"head":head,"target":binding,"consumers":out}
