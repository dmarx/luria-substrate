"""Report findings from addressable native row bindings, not enforcement.

Fixed project adapter: a binding is the named rule occurrence. Its ordered
identity columns specify the match key; revision-specific rows and the
definition/binding revision are separate evidence.
"""
from dataclasses import asdict, dataclass
import json

from luria_substrate import InvalidMutation, BlockedView
from luria_substrate.kernel import AccessPath, Collection, Domain, Operator
from luria_substrate.native import _id, canonical


@dataclass(frozen=True)
class Rule:
    binding: str
    columns: tuple[tuple[str, str], ...]

    def __post_init__(self):
        _id(self.binding)
        if (not self.columns or len({n for n,_ in self.columns})!=len(self.columns)
                or any(type(n) is not str or not n.isidentifier() for n,_ in self.columns)):
            raise ValueError("explicit named identity match columns required")
        for _,typ in self.columns:
            _id(typ)

    def data(self):
        return {"binding":self.binding,"columns":[list(c) for c in self.columns]}


def finding_plan(rules):
    if not rules or len({r.binding for r in rules})!=len(rules):
        raise ValueError("distinct rule binding identities required")
    specs={r.binding:r for r in rules}
    version=canonical(["relational-findings-v1",[r.data() for r in rules]])
    collections,paths,operators=[],[],[]

    def add(name,arity,reads,fn,domain=None,**indexes):
        collections.append(Collection(name,arity))
        paths.extend(AccessPath(p,name,cols) for p,cols in indexes.items())
        operators.append(Operator(name,name,reads,fn,domain,version))

    def inputs(key,reader):
        return {(oid,) for oid in specs}

    add("rf_input",1,(),inputs,rf_inputs=())
    domain=Domain("rf_inputs",(),(0,))

    def findings(key,reader):
        binding,=key
        def blocked(reason):
            return {(binding,"blocked",reason)}
        rows=reader.lookup("query_result_of",key)
        if not rows:
            return blocked("missing rule binding")
        _,status,raw=next(iter(rows))
        result=json.loads(raw)
        if status!="ok":
            return blocked(result["error"])
        if result.get("result_kind")!="rows":
            return blocked("expected structured match rows")
        columns=result["columns"]
        wanted=specs[binding].columns
        actual={c["name"]:c for c in columns}
        if (len(actual)!=len(columns) or set(actual)!={n for n,_ in wanted}
                or any(actual[n]!={"name":n,"kind":"identity","type":typ} for n,typ in wanted)):
            return blocked("incompatible rule match interface")
        positions={c["name"]:i for i,c in enumerate(columns)}
        manifest={k:result[k] for k in ("query","query_revision","binding_revision","columns")}
        output={(binding,"ok",""),(binding,"manifest",canonical(manifest))}
        for row in result["rows"]:
            ordered=[row[positions[n]] for n,_ in wanted]
            output.add((binding,"match",canonical(ordered)))
        return output

    add("rf_result",3,("query_result_of",),findings,domain,rf_result_of=(0,))

    def keys(key,reader):
        return {(key[0],canonical([v["id"] for v in json.loads(raw)]))
                for _,kind,raw in reader.lookup("rf_result_of",key) if kind=="match"}

    add("rf_match",2,("rf_result_of",),keys,domain,rf_matches_of=(0,))
    return dict(collections=collections,paths=paths,operators=operators)


def findings(record):
    """Coherent raw matches, source pins and explicit blocked rules."""
    with record.snapshot() as head:
        matches=[]; manifests={}; blocked={}
        for binding,kind,raw in sorted(record.facts("rf_result")):
            if kind=="manifest":
                manifests[binding]=json.loads(raw)
            elif kind=="blocked":
                blocked[binding]=raw
            elif kind=="match":
                row=json.loads(raw)
                matches.append({"rule":binding,"key":[v["id"] for v in row],"row":row})
        return {"head":head,"matches":matches,"manifests":manifests,"blocked":blocked}


def dispositions(result, *, fail_on=(), acknowledgements=()):
    """Explicit consumer-local policy, not a native acknowledgement record.

    Acknowledgements are (rule binding, first subject) pairs. They affect
    all matches anchored at that subject but never erase raw matches.
    Blocked selected rules fail closed; stale acknowledgements are surfaced.
    """
    fail_on=set(fail_on); acknowledged=set(acknowledgements)
    used=set(); rows=[]
    for match in result["matches"]:
        anchor=(match["rule"],match["key"][0])
        if anchor in acknowledged:
            used.add(anchor); state="acknowledged"
        else:
            state="reject" if match["rule"] in fail_on else "report"
        rows.append({"rule":match["rule"],"key":match["key"],"disposition":state})
    return {"rows":rows,"blocked":sorted(fail_on & result["blocked"].keys()),
            "stale":sorted(acknowledged-used)}


def veto(record, *, fail_on, acknowledgements=()):
    result=dispositions(findings(record),fail_on=fail_on,acknowledgements=acknowledgements)
    if result["blocked"] or any(r["disposition"]=="reject" for r in result["rows"]):
        raise InvalidMutation("candidate rejected by explicit relational finding policy")
