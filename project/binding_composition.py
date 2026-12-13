"""Project pilot: compose typed, addressable native row bindings.

The fixed plan consumes live binding results; no record-authored code,
recursive query-result operator, or generic saved composition syntax.
Preserve source revision references independently of identity adjacency.
"""
from dataclasses import asdict, dataclass
import json

from luria_substrate.kernel import AccessPath, Collection, Domain, Operator
from luria_substrate.native import _id, canonical
from luria_substrate.reachability import reachable


@dataclass(frozen=True)
class Source:
    binding: str
    left: str
    right: str

    def __post_init__(self):
        _id(self.binding)
        if (not all(type(name) is str and name.isidentifier()
                    for name in (self.left, self.right))
                or self.left == self.right):
            raise ValueError("two distinct named endpoint columns required")


@dataclass(frozen=True)
class Composition:
    root_type: str
    sources: tuple[Source, ...]

    def __post_init__(self):
        _id(self.root_type)
        if (type(self.sources) is not tuple or not self.sources
                or not all(isinstance(s, Source) for s in self.sources)
                or len({s.binding for s in self.sources}) != len(self.sources)):
            raise ValueError("nonempty distinct source bindings required")


def binding_plan(spec):
    """Return an acyclic extension over native query_result_of.

    Each source is validated against its expected named identity-column
    contract before extracting any rows, even for an empty result.
    """
    version = canonical(["binding-composition-v1", spec.root_type,
                         [asdict(source) for source in spec.sources]])
    sources = {s.binding: s for s in spec.sources}
    collections, paths, operators = [], [], []

    def add(name, arity, reads, fn, domain=None, **indexes):
        collections.append(Collection(name, arity))
        paths.extend(AccessPath(path, name, cols) for path, cols in indexes.items())
        operators.append(Operator(name, name, reads, fn, domain, version))

    def inputs(key, reader):
        return {(binding,) for binding in sources}

    add("bc_input", 1, (), inputs, bc_inputs=())
    domain = Domain("bc_inputs", (), (0,))

    def source_rows(key, reader):
        binding, = key
        spec_source = sources[binding]
        def blocked(reason):
            return {(binding, "status", "blocked"),
                    (binding, "diagnostic", reason)}
        rows = reader.lookup("query_result_of", key)
        if not rows:
            return blocked("unknown binding")
        _, status, payload = next(iter(rows))
        result = json.loads(payload)
        if status != "ok":
            return blocked(result["error"])
        if result.get("result_kind") != "rows":
            return blocked("expected structured identity rows")
        columns = result["columns"]
        positions = {col["name"]: i for i, col in enumerate(columns)}
        if len(positions) != len(columns):
            return blocked("duplicate output column names")
        endpoints = (spec_source.left, spec_source.right)
        for name in endpoints:
            if name not in positions:
                return blocked("missing endpoint column: " + name)
            col = columns[positions[name]]
            if col["kind"] != "identity" or col["type"] != spec.root_type:
                return blocked("incompatible endpoint column: " + name)
        manifest = {k: result[k] for k in ("query", "query_revision",
                                           "binding_revision", "columns")}
        out = {(binding, "status", "ok"),
               (binding, "manifest", canonical(manifest))}
        for row in result["rows"]:
            pair = [row[positions[name]]["id"] for name in endpoints]
            # The original row preserves the revision references of each
            # selected witness column, even if the projected pair survives.
            out.add((binding, "witness", canonical({"pair":pair, "row":row})))
        return out

    add("bc_source", 3, ("query_result_of",), source_rows, domain, bc_source_of=(0,))

    def ready(key, reader):
        checks = [(binding, "status", "ok") in reader.lookup("bc_source_of", (binding,))
                  for binding in sources]
        live = (spec.root_type,"type") in reader.lookup("ontology_live_of", (spec.root_type,))
        return {("ok" if live and all(checks) else "blocked",)}

    add("bc_status", 1, ("bc_source_of","ontology_live_of"), ready, bc_state=())

    def pairs(key, reader):
        if ("ok",) not in reader.lookup("bc_state"):
            return set()
        # Each binding contributes its own pair set. The kernel publishes
        # their distinct union; loss of one source is not loss of a pair.
        return {tuple(json.loads(raw)["pair"])
                for _, kind, raw in reader.lookup("bc_source_of", key)
                if kind == "witness"}

    add("bc_pair", 2, ("bc_state","bc_source_of"), pairs, domain, bc_adjacent=(0,))

    def closure(key, reader):
        root, = key
        if ("ok",) not in reader.lookup("bc_state"):
            return set()
        def adjacent(node):
            return {target for _,target in reader.lookup("bc_adjacent",(node,))}
        return {(root,node) for node in reachable(root,adjacent)}

    add("bc_reach", 2, ("bc_state","bc_adjacent"), closure,
        Domain("type_members",(spec.root_type,),(1,)), bc_reach_of=(0,))
    return dict(collections=collections, paths=paths, operators=operators)
