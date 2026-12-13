"""Project experiment: deterministic typed ordering of native identity rows.

Selection, scalar key projection, full order and top-k have separate
maintenance boundaries. The rank configuration is explicit and versioned
in the physical plan, not a native authored definition yet.
"""
from dataclasses import dataclass, asdict
import json

from luria_substrate import BlockedView
from luria_substrate.kernel import AccessPath, Collection, Domain, Operator
from luria_substrate.native import _id, canonical
from luria_substrate.review_facts import current, ref


@dataclass(frozen=True)
class SortKey:
    # Source is either an authored field identity or the reserved code
    # selector. Keys compare only within their declared scalar domain.
    source: str
    kind: str
    fallback: int | float | str
    order: tuple[str, ...] = ()
    descending: bool = False

    def __post_init__(self):
        if self.source != "code":
            _id(self.source)
        if type(self.descending) is not bool or type(self.order) is not tuple:
            raise ValueError("invalid key configuration")
        if self.kind in ("number", "number-or-bool"):
            if type(self.fallback) not in (int, float) or self.order:
                raise ValueError("numeric key requires numeric fallback")
        elif self.kind == "text":
            if type(self.fallback) is not str or self.order:
                raise ValueError("text key requires string fallback")
        elif self.kind == "enum":
            if (not self.order or not all(type(v) is str for v in self.order)
                    or len(set(self.order)) != len(self.order)
                    or type(self.fallback) is not int or self.fallback < 0):
                raise ValueError("enum key requires distinct labels and fallback ordinal")
        else:
            raise ValueError("unsupported key domain")
        canonical(self.fallback)

    def data(self):
        return {**asdict(self), "order": list(self.order)}


@dataclass(frozen=True)
class Scope:
    binding: str
    column: str
    type_id: str
    limit: int

    def __post_init__(self):
        _id(self.binding)
        _id(self.type_id)
        if (type(self.column) is not str or not self.column.isidentifier()
                or type(self.limit) is not int or self.limit < 0):
            raise ValueError("invalid rank scope")


def ranking_plan(scopes, keys):
    if (type(scopes) is not tuple or not scopes or
            not all(isinstance(s, Scope) for s in scopes)
            or len({s.binding for s in scopes}) != len(scopes)
            or type(keys) is not tuple or not keys
            or not all(isinstance(k, SortKey) for k in keys)):
        raise ValueError("nonempty explicit rank scopes and keys required")
    specs = {s.binding: s for s in scopes}
    version = canonical(["ranked-bindings-v1", [asdict(s) for s in scopes],
                         [k.data() for k in keys]])
    collections, paths, operators = [], [], []

    def add(name, arity, reads, fn, domain=None, **indexes):
        collections.append(Collection(name, arity))
        paths.extend(AccessPath(p, name, cols) for p, cols in indexes.items())
        operators.append(Operator(name, name, reads, fn, domain, version))

    def inputs(key, reader):
        return {(s.binding,) for s in scopes}

    add("rk_input", 1, (), inputs, rk_inputs=())
    domain = Domain("rk_inputs", (), (0,))

    def source(key, reader):
        binding, = key
        s = specs[binding]
        def blocked(message):
            return {(binding, "blocked", message)}
        fields = {k.source for k in keys if k.source != "code"}
        unavailable = [f for f in sorted(fields)
                       if (f, "field") not in reader.lookup("ontology_live_of", (f,))]
        if unavailable:
            return blocked("unavailable sort field: " + unavailable[0])
        rows = reader.lookup("query_result_of", key)
        if not rows:
            return blocked("missing rank input")
        _, status, raw = next(iter(rows))
        result = json.loads(raw)
        if status != "ok":
            return blocked(result["error"])
        if result.get("result_kind") != "rows":
            return blocked("expected structured rows")
        cols = result["columns"]
        names = [c["name"] for c in cols]
        if (len(set(names)) != len(names) or s.column not in names
                or cols[names.index(s.column)] !=
                   {"name": s.column, "kind": "identity", "type": s.type_id}):
            return blocked("incompatible rank column")
        i = names.index(s.column)
        manifest = {k: result[k] for k in ("query", "query_revision",
                                           "binding_revision", "columns")}
        return {(binding,"ok",""), (binding,"manifest",canonical(manifest))} | {
            (binding,"member",row[i]["id"]) for row in result["rows"]}

    add("rk_source", 3, ("query_result_of","ontology_live_of"), source, domain,
        rk_source_of=(0,))

    def members(key, reader):
        return {(b,oid) for b,kind,oid in reader.lookup("rk_source_of",key)
                if kind=="member"}

    add("rk_member", 2, ("rk_source_of",), members, domain,
        rk_all_members=())

    def scalar(k, data):
        value = data.get("code") if k.source=="code" else data["properties"].get(k.source)
        if k.kind in ("number","number-or-bool"):
            valid = type(value) in (int,float) or (k.kind=="number-or-bool" and type(value) is bool)
            return (int(value) if type(value) is bool else value) if valid else k.fallback
        if k.kind=="text":
            return value if type(value) is str else k.fallback
        return k.order.index(value) if type(value) is str and value in k.order else k.fallback

    def project(key, reader):
        binding,oid=key
        value=current(reader,oid)
        return {(binding,oid,canonical([scalar(k,value["data"]) for k in keys]))}

    add("rk_key", 3, ("current_of",), project, Domain("rk_all_members",(),(0,1)),
        rk_keys_of=(0,))

    def ordered(key, reader):
        binding, = key
        rows = [(oid,json.loads(raw),raw) for _,oid,raw in reader.lookup("rk_keys_of",key)]
        # Stable lexicographic sort; identity is the final total tie-break,
        # independent of physical row order or Python hash iteration.
        rows.sort(key=lambda row:row[0])
        for i in reversed(range(len(keys))):
            rows.sort(key=lambda row:row[1][i],reverse=keys[i].descending)
        return {(binding,i,oid,raw) for i,(oid,_,raw) in enumerate(rows)}

    add("rk_order", 4, ("rk_keys_of",), ordered, domain, rk_order_of=(0,))

    def top(key, reader):
        return {row for row in reader.lookup("rk_order_of",key)
                if row[1] < specs[key[0]].limit}

    add("rk_top", 4, ("rk_order_of",), top, domain, rk_top_of=(0,))
    return dict(collections=collections,paths=paths,operators=operators)


def ranked_result(record, scope, *, top=False):
    """Snapshot-scoped typed key rows with exact selected identity revisions."""
    with record.snapshot() as head:
        source=record.lookup("rk_source_of",(scope.binding,))
        if (scope.binding,"ok","") not in source:
            errors=[raw for _,kind,raw in source if kind=="blocked"]
            raise BlockedView(errors[0] if errors else "unknown rank scope")
        manifest,=[json.loads(raw) for _,kind,raw in source if kind=="manifest"]
        rows=sorted(record.lookup("rk_top_of" if top else "rk_order_of",(scope.binding,)))
        result=[]
        for _,i,oid,raw in rows:
            revision=record.revision(oid)
            result.append({"position":i,"identity":{"id":oid,"kind":revision.kind,
                "revision":revision.number,"commit":revision.commit},"keys":json.loads(raw)})
        return {"head":head,"source":manifest,"scope":scope.binding,
                "total":len(record.lookup("rk_order_of",(scope.binding,))),
                "rows":result}
