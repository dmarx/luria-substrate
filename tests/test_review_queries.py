"""Executable review-queue contracts (#57; DP-013).

An annotation is an addressable result, not a string. Compare its tracked
review facts with the existing read-time assessment and a direct revision
scan; do not use the production query evaluator as an oracle.
"""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate import (RealizationRecord, Placement, Selection, Segment,
                             InvalidMutation, BlockedView, StaleHead, IncompatiblePlan)
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.justification import inspect as inspect_justification
from luria_substrate.migration import migrate

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


def tx(r, reason="review fixture"):
    return r.transaction(actor="reviewer", reason=reason)


def query(t, typ, pred, *, only_gaps=False):
    # The annotation payload convention is selected by the author, not
    # hardcoded in the engine. Both branches are evaluated even when one
    # alone would select the result.
    anchor = ["anchor-state", "current"]
    pins = ["pin-state", "reasons", "relation", "current"]
    where = ["not", ["and", anchor, pins]] if only_gaps else [
        "or", anchor, ["not", anchor], pins]
    q = t.define_expression_query(version=4, kind="annotation", types=["t"],
        parameters={"t":"type","relation":"predicate"}, where=where, order="code")
    return q, t.bind(q, {"t":typ,"relation":pred})


def expected(r, typ, pred):
    """Direct scan of revisions and relation assertions, no derived indexes."""
    objects = {oid:r.revision(oid) for oid,_ in r.facts("identity")}
    rows = []
    for oid, v in objects.items():
        d = v.data
        if v.kind != "annotation" or d["type_id"] != typ or d["withdrawn"]:
            continue
        review = r.annotation_review(oid)
        pins = d["text"]["value"].get("reasons")
        edge_ids = {s.data["relation"][2] for s in objects.values()
                    if s.kind == "relation" and not s.data["withdrawn"]
                    and s.data["relation"][:2] == [oid,pred]}
        statuses = []
        if not pins or {p[0] for p in pins} != edge_ids:
            state = "blocked"
        else:
            for target, number in pins:
                now = objects[target]
                old = r.revision(target,number)
                if old.commit > v.commit or old.data["withdrawn"] or old.data["successors"]:
                    statuses.append("blocked")
                else:
                    statuses.append("blocked" if now.data["withdrawn"] or now.data["successors"]
                                    else "current" if now.number == number else "stale")
            state = ("retired" if d["successors"] else "blocked" if "blocked" in statuses
                     else "stale" if "stale" in statuses else "current")
        rows.append((d["code"] or "", oid, review, state))
    return sorted(rows)


class ReviewQueryTests(unittest.TestCase):
    def compare(self, r, typ, pred, all_binding, gaps):
        oracle = expected(r,typ,pred)
        result = r.query_result(all_binding)
        self.assertEqual(result["result_kind"],"identities")
        self.assertEqual(result["members"],[oid for _,oid,_,_ in oracle])
        self.assertEqual(list(r.identity_results(all_binding)),result["rows"])
        for row, (_,oid,review,state) in zip(result["rows"],oracle):
            rev = r.revision(oid)
            self.assertEqual((row["id"],row["kind"],row["revision"],row["commit"]),
                             (oid,"annotation",rev.number,rev.commit))
            anchor = row["review"]["anchor"]
            self.assertEqual(anchor["anchor"],review.anchor.data())
            self.assertEqual(anchor["status"],review.status)
            self.assertEqual(anchor["candidate"],review.candidate.data() if review.candidate else None)
            self.assertEqual(anchor["target"]["revision"],review.target_revision)
            self.assertEqual(row["review"]["pins"][0]["status"],state)
        self.assertEqual(r.query_result(gaps)["members"],
                         [oid for _,oid,review,state in oracle
                          if review.status!="current" or state!="current"])

    def test_independent_anchor_and_premise_lifecycle(self):
        for storage in ("json","compact","interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/"record.db"
                with RealizationRecord(path,storage=storage) as r:
                    t=tx(r)
                    typ=t.create("type"); pred=t.create("predicate")
                    layer=t.create("term")
                    f=t.fragment("α😀abcd")
                    body=t.composition([Placement.slice(f,0,2),Placement.slice(f,2,6)])
                    premise=t.create(code="PREMISE")
                    replacement=t.create()
                    a=t.annotate(Selection(body,1,((0,2),(4,6))),layer,
                                 {"reasons":[[premise,1]]},type_id=typ,code="A")
                    edge=t.relate(a,pred,premise)
                    _, all_binding=query(t,typ,pred)
                    _, gaps=query(t,typ,pred,only_gaps=True)
                    t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    self.assertEqual(r.identity_results(gaps),())
                    original=r.revision(a,1).data["text"]
                    # A premise revision with unchanged text/rationale
                    # produces a stale pin, not a stale anchor.
                    t=tx(r); t.revise(premise,code="RENAMED"); stats=t.commit().operators
                    self.compare(r,typ,pred,all_binding,gaps)
                    row,=r.identity_results(gaps)
                    self.assertEqual(row["review"]["anchor"]["status"],"current")
                    self.assertEqual(row["review"]["pins"][0]["status"],"stale")
                    self.assertEqual(stats["query_result"].evaluated,2)
                    print("REVIEW_LOCALITY",storage,"premise edit",stats["query_result"].evaluated)
                    # Insert between placements: exact candidate becomes
                    # discontinuous but neither anchor nor pins are accepted.
                    t=tx(r); t.replace_range(body,2,2,"X"); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    assessment=r.annotation_review(a)
                    self.assertEqual(assessment.status,"stale-mappable")
                    pending=tx(r); pending.review_annotation(assessment)
                    t=tx(r); t.create(); stats=t.commit().operators
                    self.assertEqual(stats["query_result"].evaluated,0)
                    with self.assertRaises(StaleHead): pending.commit()
                    t=tx(r); t.review_annotation(r.annotation_review(a)); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    self.assertEqual(r.identity_results(gaps)[0]["review"]["pins"][0]["status"],"stale")
                    # Explicit premise review is distinct from accepting
                    # the candidate anchor. Preserve the original pins.
                    payload=r.revision(a).data["text"]
                    t=tx(r); t.revise_annotation(a,Selection(*payload["selection"]),layer,
                           {"reasons":[[premise,r.revision(premise).number]]}); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    self.assertEqual(r.identity_results(gaps),())
                    self.assertEqual(r.revision(a,1).data["text"],original)
                    # Same text but new attributed material cannot be
                    # inferred to retain the old placement correspondence.
                    t=tx(r); new=t.fragment(r.realize(body).text,authors=["new source"])
                    t.revise_composition(body,[Placement.slice(new,0,7)]); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    self.assertEqual(r.annotation_review(a).status,"stale-unmapped")
                    t=tx(r); t.withdraw(layer); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    t=tx(r); t.restore(layer); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    # Retiring a premise blocks its pin even while the
                    # original assertion and historical revision survive.
                    t=tx(r); t.supersede(premise,[replacement]); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    t=tx(r); t.restore(premise); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    # A counterfeit pin/edge mismatch must be visible,
                    # not interpreted as a current empty set of reasons.
                    t=tx(r); t.withdraw(edge); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    self.assertEqual(r.identity_results(gaps)[0]["review"]["pins"][0]["error"],
                                     "asserted edges differ from revision pins")
                    t=tx(r); t.restore(edge); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    t=tx(r); t.withdraw(pred); t.commit()
                    with self.assertRaises(BlockedView): r.identity_results(gaps)
                    t=tx(r); t.restore(pred); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    # Withdrawal excludes the annotation from the live
                    # domain; the pinned historical text remains readable.
                    t=tx(r); t.withdraw(a); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    self.assertEqual(r.annotation_review(a).status,"retired")
                    t=tx(r); t.restore(a); t.commit()
                    self.compare(r,typ,pred,all_binding,gaps)
                    before=r.query_result(gaps)
                    h=r.head
                    t=tx(r); t.withdraw(a)
                    def reject(candidate):
                        self.assertEqual(candidate.identity_results(gaps),())
                        raise RuntimeError("veto")
                    with self.assertRaisesRegex(RuntimeError,"veto"): t.commit(validate=reject)
                    self.assertEqual(r.head,h)
                    self.assertEqual(r.query_result(gaps),before)
                with RealizationRecord(path,storage=storage) as r:
                    self.compare(r,typ,pred,all_binding,gaps)
                    self.assertEqual(r.query_result(gaps),before)

    def test_identity_boundary_even_on_empty_result(self):
        with RealizationRecord() as r:
            t=tx(r); typ=t.create("type")
            q=t.define_expression_query(version=4,kind="entity",types=["t"],
                     parameters={"t":"type"},where=["type","t"])
            b=t.bind(q,{"t":typ}); t.commit()
            self.assertEqual(r.identity_results(b),())
            t=tx(r); t.view([Segment.query(b)])
            with self.assertRaisesRegex(InvalidMutation,"identity query cannot supply text material"): t.commit()
            t=tx(r); entity=t.create(type_id=typ,code="E"); t.commit()
            row,=r.identity_results(b)
            self.assertEqual((row["id"],row["kind"],row["revision"]),(entity,"entity",1))
            t=tx(r); legacy=t.define_query(); binding=t.bind(legacy,{"type":typ})
            view=t.view([Segment.query(binding)]); t.commit()
            with self.assertRaisesRegex(InvalidMutation,"expected identity-result"): r.identity_results(binding)
            t=tx(r); t.revise_expression_query(legacy,version=4,kind="entity",
                types=["type"],parameters={"type":"type"},where=["type","type"]); t.commit()
            self.assertEqual(r.preview(view).status,"blocked")
            self.assertEqual(r.identity_results(binding)[0]["id"],entity)

    def test_prior_plan_preserves_v3_capture(self):
        from luria_substrate import realization
        prior=tuple(replace(op,version="3",reads=tuple(p for p in op.reads if p!="revision_of"))
                    if op.name=="query_result" else op for op in realization.OPERATORS)
        with tempfile.TemporaryDirectory() as tmp:
            source,target=Path(tmp)/"old",Path(tmp)/"new"
            # Emulate the exact preceding operator signature with the
            # unchanged v3 path, not a claim to have run old binaries.
            with patch.object(realization,"OPERATORS",prior),RealizationRecord(source) as r:
                t=tx(r); typ=t.create("type"); pred=t.create("predicate")
                f=t.fragment("text",type_id=typ); premise=t.create(); t.relate(f,pred,premise)
                q=t.define_expression_query(version=3,types=["t"],parameters={"t":"type","p":"predicate"},
                    where=["outgoing","p",["lifecycle","live"]])
                b=t.bind(q,{"t":typ,"p":pred}); v=t.view([Segment.query(b)]); t.commit()
                t=tx(r); cap=t.capture(v); t.commit()
                frozen=r.capture_manifest(cap); result=r.query_result(b)
            with self.assertRaises(IncompatiblePlan): RealizationRecord(source)
            report=migrate(source,target,expected_head=2)
            self.assertEqual(report.source_plan,"realization-v3")
            with RealizationRecord(target) as r:
                self.assertEqual(r.query_result(b),result)
                self.assertEqual(r.capture_manifest(cap),frozen)
                self.assertEqual(r.freshness(cap),"fresh")

    def test_project_justification_fact_agrees_with_local_policy(self):
        # The project chooses its own pin-key and predicate. The generic
        # operator does not import the project justification validator.
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"record"; shutil.copytree(ROOT,root)
            with Journal(root,validate=check) as j:
                r=j.record
                a=resolve(r,"JUST-STYLE-SELECTION")
                t=tx(r)
                q=t.define_expression_query(version=4,kind="annotation",types=["t"],
                    parameters={"t":"type","p":"predicate"},
                    where=["or",["anchor-state","current"],["not",["anchor-state","current"]],
                           ["pin-state","premises","p","current"]])
                b=t.bind(q,{"t":resolve(r,"JUSTIFICATION-ANNOTATION"),"p":resolve(r,"justified-by")})
                j.append(t)
                row=next(x for x in r.identity_results(b) if x["id"]==a)
                old=inspect_justification(r,a)
                self.assertEqual(row["review"]["anchor"]["status"],old["anchor_status"])
                self.assertEqual(row["review"]["pins"][0]["status"],old["status"])
                t=tx(r); dep=resolve(r,"ADR-006")
                t.revise(dep,properties={**r.get(dep).data["properties"],
                    resolve(r,"promotion-condition"):"fixture"}); j.append(t)
                row=next(x for x in r.identity_results(b) if x["id"]==a)
                self.assertEqual(row["review"]["anchor"]["status"],"current")
                self.assertEqual(row["review"]["pins"][0]["status"],"stale")
                self.assertEqual(inspect_justification(r,a)["status"],"stale")
