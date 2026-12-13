"""Scoped grouped distinct-count experiment over native structured bindings.

An explicit group universe is a relation too. Counts consume identity
projections, while source rows and manifests retain revision provenance.
This fixed DAG is not a new record-authored query syntax.
"""
from dataclasses import dataclass, asdict
import json

from luria_substrate import BlockedView
from luria_substrate.kernel import AccessPath, Collection, Domain, Operator
from luria_substrate.native import canonical, _id


def _column(name):
    if type(name) is not str or not name.isidentifier():
        raise ValueError("invalid column name")


@dataclass(frozen=True)
class Universe:
    binding: str
    column: str
    type_id: str

    def __post_init__(self):
        _id(self.binding)
        _id(self.type_id)
        _column(self.column)


@dataclass(frozen=True)
class Contributor:
    binding: str
    group: str
    member: str
    member_type: str

    def __post_init__(self):
        _id(self.binding)
        _id(self.member_type)
        _column(self.group)
        _column(self.member)
        if self.group == self.member:
            raise ValueError("distinct group and member columns required")


@dataclass(frozen=True)
class GroupCount:
    universe: Universe
    sources: tuple[Contributor, ...]

    def __post_init__(self):
        if not isinstance(self.universe, Universe):
            raise ValueError("explicit group universe required")
        if (type(self.sources) is not tuple or not self.sources
                or not all(isinstance(s, Contributor) for s in self.sources)):
            raise ValueError("nonempty contributor sources required")
        ids = [self.universe.binding] + [s.binding for s in self.sources]
        if len(set(ids)) != len(ids):
            raise ValueError("distinct input binding identities required")


def count_plan(spec):
    u = spec.universe
    sources = {s.binding: s for s in spec.sources}
    interfaces = {u.binding: {u.column: u.type_id}}
    interfaces.update({s.binding: {s.group: u.type_id, s.member: s.member_type}
                       for s in spec.sources})
    version = canonical(["group-count-v1", asdict(u), [asdict(s) for s in spec.sources]])
    collections, paths, operators = [], [], []

    def add(name, arity, reads, fn, domain=None, **indexes):
        collections.append(Collection(name, arity))
        paths.extend(AccessPath(p, name, cols) for p, cols in indexes.items())
        operators.append(Operator(name, name, reads, fn, domain, version))

    def inputs(key, reader):
        return {(i,) for i in interfaces}

    add("gc_input", 1, (), inputs, gc_inputs=())

    def normalize(key, reader):
        binding, = key
        def blocked(message):
            return {(binding,"blocked",message)}
        rows = reader.lookup("query_result_of", key)
        if not rows:
            return blocked("missing input binding")
        _, status, raw = next(iter(rows))
        result = json.loads(raw)
        if status != "ok":
            return blocked(result["error"])
        if result.get("result_kind") != "rows":
            return blocked("input is not structured rows")
        cols = result["columns"]
        by_name = {col["name"]: col for col in cols}
        if len(by_name) != len(cols):
            return blocked("duplicate input column")
        for name, typ in interfaces[binding].items():
            col = by_name.get(name)
            if col is None or col["kind"] != "identity" or col["type"] != typ:
                return blocked("incompatible identity column: " + name)
        positions = {col["name"]: i for i,col in enumerate(cols)}
        group_name = u.column if binding == u.binding else sources[binding].group
        member_name = None if binding == u.binding else sources[binding].member
        manifest = {k:result[k] for k in ("query","query_revision","binding_revision","columns")}
        output = {(binding,"ok",""), (binding,"manifest",canonical(manifest))}
        for row in result["rows"]:
            g = row[positions[group_name]]
            if member_name is None:
                output.add((binding,"group",canonical(g)))
            else:
                member = row[positions[member_name]]
                output.add((binding,"witness",canonical(
                    {"group":g["id"],"member":member["id"],"row":row})))
        return output

    domain = Domain("gc_inputs", (), (0,))
    add("gc_source", 3, ("query_result_of",), normalize, domain, gc_source_of=(0,))

    def status(key, reader):
        ready = [(b,"ok","") in reader.lookup("gc_source_of",(b,))
                 for b in interfaces]
        return {("ok" if all(ready) else "blocked",)}

    add("gc_status", 1, ("gc_source_of",), status, gc_state=())

    def group_refs(key, reader):
        if ("ok",) not in reader.lookup("gc_state"):
            return set()
        return {(json.loads(raw)["id"],raw)
                for _,kind,raw in reader.lookup("gc_source_of",(u.binding,))
                if kind=="group"}

    add("gc_group_ref", 2, ("gc_state","gc_source_of"), group_refs, gc_group_ref_of=(0,))

    def groups(key, reader):
        return {(oid,) for oid,_ in reader.lookup("gc_all_group_refs")}

    # The count partition domain changes only with identity membership,
    # not the current revision of a group or its source manifest.
    paths.append(AccessPath("gc_all_group_refs","gc_group_ref",()))
    add("gc_group", 1, ("gc_all_group_refs",), groups, gc_groups=())

    def members(key, reader):
        binding, = key
        if binding == u.binding or ("ok",) not in reader.lookup("gc_state"):
            return set()
        rows = [json.loads(raw) for _,kind,raw in reader.lookup("gc_source_of",key)
                if kind=="witness"]
        # Union of per-source contributions: same group/member pair
        # counts once regardless of witness or source multiplicity.
        return {(row["group"],row["member"]) for row in rows}

    add("gc_member", 2, ("gc_state","gc_source_of"), members, domain, gc_members_of=(0,))

    def count(key, reader):
        group, = key
        return {(group,len(reader.lookup("gc_members_of",key)))}

    add("gc_count", 2, ("gc_members_of",), count,
        Domain("gc_groups",(),(0,)), gc_count_of=(0,))
    return dict(collections=collections, paths=paths, operators=operators)


def grouped_result(record, spec):
    """Coherent live typed rows and separate, exact source contributions.

    Only selected group identities are included. Sources outside the group
    universe remain inspectable in the maintained source relation, but
    cannot create extra output groups. Count is distinct member identity,
    not distinct source row, assertion, revision, or semantic justification.
    """
    with record.snapshot() as head:
        if record.facts("gc_status") != {("ok",)}:
            errors = sorted((b,msg) for b,kind,msg in record.facts("gc_source")
                            if kind=="blocked")
            raise BlockedView("group count inputs unavailable: " + canonical([list(e) for e in errors]))
        manifests = {}
        evidence = {}
        for binding,kind,raw in sorted(record.facts("gc_source")):
            if kind=="manifest":
                manifests[binding] = json.loads(raw)
            elif kind=="witness":
                w = json.loads(raw)
                evidence.setdefault(w["group"],[]).append(
                    {"binding":binding,"member":w["member"],"row":w["row"]})
        rows, contributors = [], []
        for group,n in sorted(record.facts("gc_count")):
            (_, raw), = record.lookup("gc_group_ref_of",(group,))
            rows.append([json.loads(raw),n])
            contributors.append({"group":group,"witnesses":evidence.get(group,[])})
        return {"head":head,"result_kind":"rows",
                "columns":[{"name":"group","kind":"identity","type":spec.universe.type_id},
                           {"name":"count","kind":"integer"}],
                "rows":rows,"inputs":manifests,"contributors":contributors}
