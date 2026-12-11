"""Executable examples of the one-hop query contract (issue #56).

See docs/incremental-realization.md for syntax and DP-013 for the design
objective. These fixtures distinguish missing recorded support from a
judgment that a decision is unwarranted. They verify selection, not truth.
"""
import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from luria_substrate import RealizationRecord, Placement, Segment, InvalidMutation, BlockedView, IncompatiblePlan
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.migration import migrate

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


def transaction(r):
    return r.transaction(actor="test", reason="relational fixture")


def material(t, text, **kwargs):
    f = t.fragment(text)
    return t.composition([Placement.slice(f, 0, len(text))], **kwargs)


def oracle(r, b):
    """Recompute membership from authoritative revisions, not query indexes.

    Keep this intentionally simple and independent of query_expression.py:
    sharing the production evaluator or its edge projection would hide
    precisely the invalidation and projection defects we want to detect.
    """
    objects = {oid: r.revision(oid) for oid, _ in r.facts("identity")}
    binding = objects[b].data["realization"]
    q = objects[binding["query"]].data["realization"]
    params = binding["params"]
    # Distinct asserted triples, not a count of relation objects. An edge
    # survives withdrawal of one assertion if another still supports it.
    edges = {tuple(v.data["relation"]) for v in objects.values()
             if v.kind == "relation" and not v.data["withdrawn"] and v.data["relation"]}
    # Endpoint tests read the endpoint revision even when it is retired.
    # The live candidate restriction applies to the result, not every endpoint.
    def match(oid, node):
        d = objects[oid].data
        op, *args = node
        if op == "and": return all(match(oid, n) for n in args)
        if op == "or": return any(match(oid, n) for n in args)
        if op == "not": return not match(oid, args[0])
        if op == "identity": return oid == params[args[0]]
        if op == "type": return d["type_id"] == params[args[0]]
        if op == "standing": return d["standing"] == params[args[0]]
        if op == "lifecycle":
            return args[0] == ("superseded" if d["successors"] else "withdrawn" if d["withdrawn"] else "live")
        if op == "present": return args[0] in d["properties"]
        if op == "absent": return args[0] not in d["properties"]
        if op == "eq":
            return args[0] in d["properties"] and json.dumps(d["properties"][args[0]], sort_keys=True) == json.dumps(params[args[1]], sort_keys=True)
        if op == "outgoing":
            return any(s == oid and p == params[args[0]] and match(t, args[1]) for s,p,t in edges)
        if op == "incoming":
            return any(t == oid and p == params[args[0]] and match(s, args[1]) for s,p,t in edges)
        raise AssertionError(op)
    candidates = {params[x] for x in q["types"]}
    return [oid for _,oid in sorted(((v.data["code"] or "") if q["order"] == "code" else "", oid)
              for oid,v in objects.items() if v.kind in ("fragment","composition")
              and q["kind"] in (None,v.kind) and not v.data["withdrawn"]
              and v.data["type_id"] in candidates and match(oid,q["where"]))]


class RelationalTests(unittest.TestCase):
    # Ordered membership and its realized-view manifest must agree; a
    # count-only assertion would miss replacement or reordering errors.
    def compare(self, r, b, v):
        expected = oracle(r, b)
        self.assertEqual(r.query_result(b)["members"], expected)
        self.assertEqual(r.preview(v).manifest["queries"][b], r.query_result(b))
        return expected

    def test_negative_edges_endpoint_lifecycle_and_duplicates(self):
        """Follow an evidence gap through changes to its edge and endpoint."""
        # All storage layouts implement the same logical contract. Reopening
        # each file also tests persisted subscriptions and result state.
        for storage in ("json","compact","interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/"r.db"
                with RealizationRecord(path, storage=storage) as r:
                    t = transaction(r)
                    typ = t.create("type")
                    premise_type = t.create("type")
                    active = t.create("term")
                    proposed = t.create("term")
                    field = t.create("field")
                    pred = t.create("predicate")
                    # A and B are candidate decisions; P is a possible premise.
                    # S lets us distinguish supersession from simple withdrawal.
                    a = material(t,"A",type_id=typ,code="A")
                    b = material(t,"B",type_id=typ,code="B")
                    target = material(t,"P",type_id=premise_type,standing=active,properties={field:True},code="P")
                    successor = material(t,"S",type_id=premise_type,code="S")
                    # Query 1: decisions lacking a qualifying outgoing edge.
                    # The premise must satisfy *all* endpoint conditions.
                    q = t.define_expression_query(version=3,types=["t"],parameters={"t":"type","p":"predicate","active":"term","value":"json","pt":"type"},
                        where=["not",["outgoing","p",["and",["type","pt"],["standing","active"],["lifecycle","live"],["eq",field,"value"]]]],
                        order="code")
                    bind = t.bind(q,{"t":typ,"p":pred,"active":active,"pt":premise_type,"value":True})
                    v = t.view([Segment.query(bind)])
                    # Query 2: inverse lookup of premises asserted by A.
                    # This does not require that A or its premise be active.
                    iq = t.define_expression_query(version=3,types=["t"],parameters={"t":"type","p":"predicate","source":"identity"},
                        where=["incoming","p",["identity","source"]])
                    ib = t.bind(iq,{"t":premise_type,"p":pred,"source":a})
                    iv = t.view([Segment.query(ib)])
                    # Query 3: distinguish an explicitly superseded premise
                    # from an absent edge or a merely withdrawn premise.
                    sq = t.define_expression_query(version=3,types=["t"],parameters={"t":"type","p":"predicate"},
                        where=["outgoing","p",["lifecycle","superseded"]])
                    sb = t.bind(sq,{"t":typ,"p":pred})
                    sv = t.view([Segment.query(sb)])
                    t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(self.compare(r,ib,iv),[])
                    # First support removes A from the gap query and adds P
                    # to the inverse query. The initial empty key is a read.
                    t = transaction(r); edge = t.relate(a,pred,target); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    self.assertEqual(self.compare(r,ib,iv),[target])
                    # Adding redundant support and removing only one support
                    # leave the distinct edge set unchanged. Neither query
                    # recomputation nor a new selection digest is necessary.
                    before = r.preview(v).digest
                    t = transaction(r); dup = t.relate(a,pred,target); stats = t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    self.assertEqual(r.preview(v).digest,before)
                    t = transaction(r); t.withdraw(edge); stats = t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    self.assertEqual(r.preview(v).digest,before)
                    # Freeze the current selection before changing a premise.
                    # The edge itself remains intact; endpoint reads must
                    # nevertheless invalidate the negative query.
                    t = transaction(r); cap = t.capture(v); t.commit()
                    frozen = r.capture_manifest(cap)
                    t = transaction(r); t.revise(target,standing=proposed); stats = t.commit().operators
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(r.freshness(cap),"stale")
                    print("RELATIONAL_LOCALITY",storage,"endpoint edit",stats["query_result"].evaluated,"bindings")
                    # Change property and classification independently of
                    # the edge. An evaluator watching only adjacency would
                    # return obsolete results here.
                    t = transaction(r); t.revise(target,standing=active,properties={field:False}); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    t = transaction(r); t.revise(target,properties={field:True}); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    t = transaction(r); t.revise(target,type_id=typ); t.commit()
                    self.assertIn(a,self.compare(r,bind,v))
                    t = transaction(r); t.revise(target,type_id=premise_type); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    # Retiring an endpoint does not retract its assertions.
                    # The live-evidence query loses its witness; the separate
                    # supersession query matches only an actual successor.
                    t = transaction(r); t.withdraw(target); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(self.compare(r,sb,sv),[])
                    t = transaction(r); t.restore(target); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    t = transaction(r); t.supersede(target,[successor]); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(self.compare(r,sb,sv),[a])
                    t = transaction(r); t.restore(target); t.commit()
                    self.assertEqual(self.compare(r,sb,sv),[])
                    self.assertEqual(self.compare(r,bind,v),[b])
                    # Removing the last support does change adjacency, in
                    # both directions. Restoring the original assertion
                    # must be enough to recover both selections.
                    t = transaction(r); t.withdraw(dup); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[a,b])
                    self.assertEqual(self.compare(r,ib,iv),[])
                    t = transaction(r); t.restore(edge); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    # A missing predicate definition is unavailable input,
                    # not evidence that no qualifying edges exist.
                    t = transaction(r); t.withdraw(pred); t.commit()
                    for x in (bind,ib,sb):
                        with self.assertRaises(BlockedView): r.query_result(x)
                    t = transaction(r); t.restore(pred); t.commit()
                    self.assertEqual(self.compare(r,bind,v),[b])
                    # An untyped, unrelated identity affects none of the
                    # tracked candidate or adjacency keys in this fixture.
                    t = transaction(r); t.create(); stats = t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    # The validator sees the candidate result but rejects
                    # the transaction. Published membership, head and
                    # historical capture must survive the veto unchanged.
                    h = r.head
                    t = transaction(r); t.withdraw(edge)
                    def reject(candidate):
                        self.assertEqual(candidate.query_result(bind)["members"],[a,b])
                        raise RuntimeError("veto")
                    with self.assertRaisesRegex(RuntimeError,"veto"): t.commit(validate=reject)
                    self.assertEqual(r.head,h)
                    self.assertEqual(self.compare(r,bind,v),[b])
                    self.assertEqual(r.capture_manifest(cap),frozen)
                # Reopen against persisted state, not a fresh test database.
                with RealizationRecord(path,storage=storage) as r:
                    self.compare(r,bind,v); self.compare(r,ib,iv); self.compare(r,sb,sv)
                    self.assertEqual(r.capture_manifest(cap),frozen)

    def test_validation_version_and_revision(self):
        """Version changes may block old bindings; invalid new edits reject."""
        with RealizationRecord() as r:
            t = transaction(r); typ=t.create("type"); pred=t.create("predicate")
            q=t.define_expression_query(types=["t"],parameters={"t":"type"},where=["type","t"])
            b=t.bind(q,{"t":typ}); v=t.view([Segment.query(b)]); t.commit()
            # Changing the definition introduces a required predicate
            # parameter. Existing bindings cannot silently inherit a value.
            shape=dict(types=["t"],parameters={"t":"type","p":"predicate"},where=["outgoing","p",["lifecycle","live"]])
            t=transaction(r); t.revise_expression_query(q,version=3,**shape); t.commit()
            self.assertEqual(r.preview(v).status,"blocked")
            t=transaction(r); t.revise_binding(b,q,{"t":typ,"p":pred}); t.commit()
            self.assertEqual(self.compare(r,b,v),[])
            h=r.head
            # Reject a v3 operator in v2, recursive traversal, and an
            # unknown lifecycle state. Each rejected edit keeps the head.
            for version,node in [(2,shape["where"]),(3,["outgoing","p",["incoming","p",["lifecycle","live"]]]),(3,["outgoing","p",["lifecycle","unknown"]])]:
                t=transaction(r); t.revise_expression_query(q,version=version,**{**shape,"where":node})
                with self.assertRaises(InvalidMutation): t.commit()
                self.assertEqual(r.head,h)
            t=transaction(r); t.revise_binding(b,q,{"t":typ,"p":typ})
            with self.assertRaises(InvalidMutation): t.commit()
            self.assertEqual(r.head,h)

    def test_previous_expression_plan_migration(self):
        """Verify an explicit copy upgrade without changing the capture."""
        # Construct the prior manifest with the unchanged v2 evaluator path.
        # This is a signature/rebuild regression, not a test of an old binary.
        from luria_substrate import realization
        previous=tuple(replace(op,version="2",reads=tuple(p for p in op.reads if p not in ("incoming","outgoing","revision_of"))) if op.name=="query_result" else op for op in realization.OPERATORS)
        with tempfile.TemporaryDirectory() as tmp:
            source,target=Path(tmp)/"old",Path(tmp)/"new"
            with patch.object(realization,"OPERATORS",previous),RealizationRecord(source) as r:
                t=transaction(r); typ=t.create("type"); f=t.fragment("source",type_id=typ)
                q=t.define_expression_query(types=["t"],parameters={"t":"type"},where=["type","t"])
                b=t.bind(q,{"t":typ}); v=t.view([Segment.query(b)]); t.commit()
                t=transaction(r); cap=t.capture(v); t.commit()
                frozen=r.capture_manifest(cap); result=r.query_result(b)
            with self.assertRaises(IncompatiblePlan): RealizationRecord(source)
            report=migrate(source,target,expected_head=2)
            self.assertEqual(report.source_plan,"realization-v2")
            with RealizationRecord(target) as r:
                self.assertEqual(r.capture_manifest(cap),frozen)
                self.assertEqual(r.query_result(b),result)
                self.assertEqual(r.freshness(cap),"fresh")

    # Real native review candidates are not required to be nonempty: their
    # exact membership, including absence, must match independent evaluation.
    def test_project_queries(self):
        with Journal(ROOT,validate=check) as j:
            r=j.record
            for code in ("EVIDENCE-GAPS-BINDING","RETIRED-PREMISES-BINDING"):
                b=resolve(r,code)
                self.assertEqual(r.query_result(b)["members"],oracle(r,b))
                print("NATIVE_RELATIONAL_SELECTION",code,len(oracle(r,b)))
