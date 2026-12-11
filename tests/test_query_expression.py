"""Executable examples of the version 2 native predicate contract (#55).

The independent scan tests membership, ordering and realized provenance;
the mutation sequence tests whether maintained results stay correct as
their inputs change. See docs/incremental-realization.md and DP-009/DP-010.
"""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate import (RealizationRecord, Segment, Placement, InvalidMutation,
                             BlockedView, IncompatiblePlan)
from luria_substrate.migration import migrate
from luria_substrate.journal import Journal, JournalError
from luria_substrate.project_record import check, resolve

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


def tx(r, reason="fixture"):
    return r.transaction(actor="test", reason=reason)


# Source fragments are immutable. A mutable composition is the object
# whose classification, standing and properties change in these fixtures.
def composition(t, text, **kwargs):
    f = t.fragment(text)
    return t.composition([Placement.slice(f, 0, len(text))], **kwargs)


def oracle(r, binding):
    """Read only native identity/current revisions; no query/index helpers."""
    b = r.revision(binding)
    q = r.revision(b.data["realization"]["query"])
    spec = q.data["realization"]
    params = b.data["realization"]["params"]
    domain = {params[name] for name in spec["types"]}
    # Python equality aliases False and 0. Canonical JSON comparison
    # distinguishes those values from each other and from explicit null.
    def same(a,b):
        return json.dumps(a,sort_keys=True,separators=(",",":")) == json.dumps(b,sort_keys=True,separators=(",",":"))
    def match(node,d):
        op, *args = node
        if op == "and":
            return all(match(a,d) for a in args)
        if op == "or":
            return any(match(a,d) for a in args)
        if op == "not":
            return not match(args[0],d)
        if op == "type":
            return d["type_id"] == params[args[0]]
        if op == "standing":
            return d["standing"] == params[args[0]]
        prop = d["properties"]
        if op == "present":
            return args[0] in prop
        if op == "absent":
            return args[0] not in prop
        if op == "eq":
            return args[0] in prop and same(prop[args[0]],params[args[1]])
        raise AssertionError(op)
    rows=[]
    for oid,kind in r.facts("identity"):
        if kind not in ("composition","fragment") or spec["kind"] not in (None,kind):
            continue
        v=r.revision(oid)
        d=v.data
        if not d["withdrawn"] and d["type_id"] in domain and match(spec["where"],d):
            rows.append(((d["code"] or "") if spec["order"]=="code" else "",oid))
    return [oid for _,oid in sorted(rows)]


class ExpressionTests(unittest.TestCase):
    def assert_oracle(self,r,binding,view):
        expected=oracle(r,binding)
        result=r.query_result(binding)
        self.assertEqual(result["members"],expected)
        preview=r.preview(view)
        self.assertEqual(preview.manifest["queries"][binding],result)
        # Reconstruct text directly from revisions to keep the oracle
        # independent of realize() and the maintained view evaluator.
        # The original composition-only API failure in this fixture was
        # the affordance signal recorded in OBS-030 (#63).
        def material(oid):
            rev = r.revision(oid)
            if rev.kind == "fragment":
                return rev.data["text"]["content"]
            return "".join(r.revision(f, 1).data["text"]["content"][a:b]
                           for _, f, a, b in rev.data["text"]["pieces"])
        self.assertEqual(preview.text,"".join(material(x) for x in expected))
        # Check each reported source interval against its immutable text,
        # not merely the final concatenation or the number of slices.
        for s in preview.manifest["sources"]:
            self.assertEqual(preview.text[s["output_start"]:s["output_end"]],
                             r.revision(s["fragment"],1).data["text"]["content"][s["start"]:s["end"]])
        return expected

    def test_mutation_oracle_and_locality_across_storage(self):
        """Negative reads and candidate partitions survive a mutation trace."""
        for storage in ("json","compact","interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/"r.db"
                with RealizationRecord(path,storage=storage) as r:
                    t=tx(r)
                    a=t.create("type")
                    b=t.create("type")
                    c=t.create("type")
                    active=t.create("term")
                    inactive=t.create("term")
                    field=t.create("field")
                    irrelevant=t.create("field")
                    # Select active A objects missing the field OR active B
                    # objects having a field different from the requested null.
                    shape=dict(types=["a","b"],parameters={"a":"type","b":"type","active":"term","wanted":"json"},
                        where=["and",["standing","active"],["or",
                            ["and",["type","a"],["absent",field]],
                            ["and",["type","b"],["present",field],["not",["eq",field,"wanted"]]]]],
                        kind="composition",order="code")
                    q=t.define_expression_query(**shape)
                    args={"a":a,"b":b,"active":active,"wanted":None}
                    bind=t.bind(q,args)
                    view=t.view([Segment.query(bind)])
                    # A second binding of the same definition uses a disjoint
                    # candidate domain. Its existence makes the locality
                    # assertion discriminate against recomputing all bindings.
                    isolated=t.bind(q,{**args,"a":c,"b":c})
                    other=t.view([Segment.query(isolated)])
                    t.commit()
                    self.assertEqual(self.assert_oracle(r,bind,view),[])
                    self.assertEqual(self.assert_oracle(r,isolated,other),[])
                    t=tx(r)
                    # Empty candidate partitions must be invalidated on the
                    # first insertion. Missing/null/false/zero/empty are
                    # deliberately different, not interchangeable falsy values.
                    missing=composition(t, "missing",type_id=a,standing=active,code="M")
                    null=composition(t, "null",type_id=b,standing=active,properties={field:None},code="N")
                    false=composition(t, "false",type_id=b,standing=active,properties={field:False},code="F")
                    zero=composition(t, "zero",type_id=b,standing=active,properties={field:0},code="Z")
                    empty=composition(t, "empty",type_id=b,standing=active,properties={field:[]})
                    empty2=composition(t, "empty object",type_id=b,standing=active,properties={field:{}})
                    outside=composition(t, "outside",type_id=c,standing=inactive)
                    untyped=composition(t, "untyped")
                    stats=t.commit().operators
                    self.assertEqual(set(self.assert_oracle(r,bind,view)),{missing,false,zero,empty,empty2})
                    self.assertEqual(self.assert_oracle(r,isolated,other),[])
                    t=tx(r)
                    capture=t.capture(view)
                    t.commit()
                    frozen=r.capture_manifest(capture)
                    frozen_text=r.realize(capture).text
                    t=tx(r)
                    # An absent-to-present property edit invalidates only
                    # the binding which read that empty key, and its view.
                    t.revise(missing,properties={field:None})
                    stats=t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,1)
                    self.assertEqual(stats["view_result"].evaluated,1)
                    self.assertNotIn(missing,self.assert_oracle(r,bind,view))
                    t=tx(r)
                    # Mutate the membership, standing, classification, sort
                    # key and lifecycle together; compare ordered results
                    # against a complete revision scan after the batch.
                    t.revise(null,properties={field:False})
                    t.revise(false,standing=inactive)
                    t.revise(zero,type_id=c)
                    t.revise(empty,code="A")
                    t.withdraw(empty2)
                    t.commit()
                    self.assertEqual(set(self.assert_oracle(r,bind,view)),{null,empty})
                    self.assertIn(zero,self.assert_oracle(r,isolated,other))
                    t=tx(r)
                    t.restore(empty2)
                    t.revise(missing,properties={})
                    t.commit()
                    self.assertEqual(set(self.assert_oracle(r,bind,view)),{missing,null,empty,empty2})
                    t=tx(r)
                    # No candidate classification or subscribed property
                    # changes here. Zero work is a fixture-level locality
                    # claim, not a general performance benchmark.
                    t.create(properties={irrelevant:True})
                    stats=t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    self.assertEqual(stats["view_result"].evaluated,0)
                    print("EXPRESSION_LOCALITY",storage,"negative property edit 1 binding/1 view; unrelated 0/0")
                    # The current selection changed, but the historical
                    # capture remains readable with exactly its old manifest.
                    self.assertEqual(r.freshness(capture),"stale")
                    self.assertEqual(r.capture_manifest(capture),frozen)
                    self.assertEqual(r.realize(capture).text,frozen_text)
                with RealizationRecord(path,storage=storage) as r:
                    self.assert_oracle(r,bind,view)
                    self.assert_oracle(r,isolated,other)
                    self.assertEqual(r.capture_manifest(capture),frozen)

    # Negated equality and explicit absence differ; blocked is not empty.
    def test_missing_null_exact_equality_and_blocked_inputs(self):
        with RealizationRecord() as r:
            t=tx(r)
            typ=t.create("type")
            field=t.create("field")
            other=t.create("field")
            spec=dict(types=["type"],parameters={"type":"type","value":"json"},
                      where=["not",["eq",field,"value"]])
            q=t.define_expression_query(**spec)
            b=t.bind(q,{"type":typ,"value":None})
            v=t.view([Segment.query(b)])
            t.commit()
            t=tx(r)
            missing=composition(t, "M",type_id=typ)
            null=composition(t, "N",type_id=typ,properties={field:None})
            false=composition(t, "F",type_id=typ,properties={field:False})
            zero=composition(t, "Z",type_id=typ,properties={field:0})
            t.commit()
            self.assertEqual(set(self.assert_oracle(r,b,v)),{missing,false,zero})
            t=tx(r)
            # False and numeric zero are different JSON values; missing
            # properties still satisfy the negated equality.
            t.revise_binding(b,q,{"type":typ,"value":False})
            t.commit()
            self.assertEqual(set(self.assert_oracle(r,b,v)),{missing,null,zero})
            # A field in a logically irrelevant branch is still a schema input.
            t=tx(r)
            t.revise_expression_query(q,types=["type"],parameters={"type":"type"},
                       where=["or",["type","type"],["absent",other]])
            t.commit()
            self.assertEqual(r.preview(v).status,"blocked")
            t=tx(r)
            t.revise_binding(b,q,{"type":typ})
            t.commit()
            self.assertEqual(set(self.assert_oracle(r,b,v)),{missing,null,false,zero})
            t=tx(r)
            # Even though the type branch matches everything, withdrawing
            # an input used by the other branch makes the whole binding
            # unavailable. No short-circuit concealment of invalid schema.
            t.withdraw(other)
            t.commit()
            self.assertEqual(r.preview(v).status,"blocked")
            with self.assertRaises(BlockedView):
                r.query_result(b)
            t=tx(r)
            t.restore(other)
            t.commit()
            self.assert_oracle(r,b,v)
            t=tx(r)
            # Repeat with an empty candidate universe. An unavailable field
            # must still block, even when no candidate would read its value.
            for oid in (missing,null,false,zero):
                t.withdraw(oid)
            t.commit()
            self.assertEqual(self.assert_oracle(r,b,v),[])
            t=tx(r)
            t.withdraw(other)
            t.commit()
            self.assertEqual(r.preview(v).status,"blocked")

    def test_invalid_and_revised_binding_rollback(self):
        with RealizationRecord() as r:
            t=tx(r)
            typ=t.create("type")
            term=t.create("term")
            field=t.create("field")
            q=t.define_expression_query(types=["p"],parameters={"p":"type","v":"json"},where=["eq",field,"v"])
            b=t.bind(q,{"p":typ,"v":None})
            view=t.view([Segment.query(b)])
            t.commit()
            h=r.head
            # Missing, wrongly typed and surplus parameters are all invalid;
            # a malformed definition must not leave a new revision behind.
            for params in ({},{"p":term,"v":None},{"p":typ,"v":None,"extra":True}):
                t=tx(r)
                t.bind(q,params)
                with self.assertRaises(InvalidMutation):
                    t.commit()
                self.assertEqual(r.head,h)
            for node in (["and",["type","p"]],["unknown"],["eq",term,"v"],["eq",field,"nope"],["not",["type","p"],["type","p"]]):
                t=tx(r)
                t.revise_expression_query(q,types=["p"],parameters={"p":"type","v":"json"},where=node)
                with self.assertRaises(InvalidMutation):
                    t.commit()
                self.assertEqual(r.head,h)
            # Same names, changed kinds: no silently reused JSON as standing.
            t=tx(r)
            t.revise_expression_query(q,types=["p"],parameters={"p":"type","v":"term"},where=["standing","v"])
            t.commit()
            self.assertEqual(r.preview(view).status,"blocked")
            t=tx(r)
            t.revise_binding(b,q,{"p":typ,"v":term})
            t.commit()
            self.assert_oracle(r,b,view)
            t=tx(r)
            t.fragment("candidate",type_id=typ,standing=term)
            # Exercise rollback after maintained evaluation, not only an
            # early input-validation failure. The callback sees new text.
            def reject(candidate):
                self.assertEqual(candidate.preview(view).text,"candidate")
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):
                t.commit(validate=reject)
            self.assertEqual(self.assert_oracle(r,b,view),[])

    def test_prior_plan_copy_upgrade_preserves_legacy_capture(self):
        # Construct the exact prior built-in signature using unchanged
        # legacy semantics. This tests copy migration, not an old executable.
        from luria_substrate import realization
        previous=tuple(replace(op,version="1",reads=tuple(p for p in op.reads if p not in ("incoming","outgoing","revision_of"))) if op.name=="query_result" else op for op in realization.OPERATORS)
        with tempfile.TemporaryDirectory() as tmp:
            source,target=Path(tmp)/"old.db",Path(tmp)/"new.db"
            with patch.object(realization,"OPERATORS",previous),RealizationRecord(source) as r:
                t=tx(r)
                typ=t.create("type")
                f=t.fragment("legacy",type_id=typ)
                q=t.define_query()
                b=t.bind(q,{"type":typ})
                v=t.view([Segment.query(b)])
                t.commit()
                t=tx(r)
                cap=t.capture(v)
                t.commit()
                old=r.capture_manifest(cap)
                result=r.query_result(b)
                base=r._store.base_at(r.head)
            # In-place opening must refuse the changed plan. Verify the
            # original file and authoritative history survive copy migration.
            original=hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaises(IncompatiblePlan):
                RealizationRecord(source)
            report=migrate(source,target,expected_head=2)
            self.assertEqual(report.source_plan,"realization-v1")
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),original)
            with RealizationRecord(target) as r:
                self.assertEqual(r._store.base_at(r.head),base)
                self.assertEqual(r.capture_manifest(cap),old)
                self.assertEqual(r.query_result(b),result)
                self.assertEqual(r.freshness(cap),"fresh")
                t=tx(r)
                # Same member and text, different query definition revision:
                # provenance changes and the original capture is now stale.
                t.revise_expression_query(q,types=["type"],parameters={"type":"type"},where=["type","type"])
                t.commit()
                self.assert_oracle(r,b,v)
                self.assertEqual(r.freshness(cap),"stale")
                self.assertEqual(r.capture_manifest(cap),old)

    # Publication scope is a conservative domain contract, not a filter
    # over today’s result set (and not a confidentiality boundary).
    def test_project_scope_rejects_widened_universe_even_if_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)/"record"
            shutil.copytree(ROOT,directory)
            with Journal(directory,validate=check) as j:
                r=j.record
                profile=resolve(r,"PUB-INTERCHANGE")
                ev=r.get(profile).data["properties"][resolve(r,"publication-definition")]["evidence_view"]
                obs,question,dec,doc=(resolve(r,c) for c in ("OBSERVATION","QUESTION","DECISION","DOCUMENTATION"))
                t=tx(r)
                q=t.define_expression_query(types=["a","b"],parameters={"a":"type","b":"type"},
                          where=["type","a"],kind="composition")
                b=t.bind(q,{"a":obs,"b":question})
                t.revise_view(ev,[Segment.query(b)])
                j.append(t)
                self.assertTrue(r.query_result(b)["members"])
                h=r.head
                t=tx(r)
                # The where clause still selects observations only. The
                # declared domain nevertheless permits decisions, so reject.
                t.revise_binding(b,q,{"a":obs,"b":dec})
                with self.assertRaisesRegex(JournalError,"observation/question"):
                    j.append(t)
                self.assertEqual(r.head,h)
                handoff=resolve(r,"DOC-HANDOFF")
                pub=r.get(handoff).data["properties"][resolve(r,"documentation-publication-view")]
                segs=[Segment(*s) for s in r.get(pub).data["realization"]["segments"]]
                t=tx(r)
                # Document composition uses a similar contract: reviewable
                # material cannot enter via an undeclared query dependency.
                t.revise_binding(b,q,{"a":obs,"b":doc})
                t.revise_view(pub,[*segs,Segment.query(b)])
                with self.assertRaisesRegex(JournalError,"reviewable artifacts"):
                    j.append(t)
                self.assertEqual(r.head,h)
