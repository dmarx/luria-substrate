"""#121. Check the opt-in plans against current payloads, not their read indexes."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from luria_substrate import InvalidMutation, Placement, RealizationRecord, Segment
from luria_substrate.kernel import FORMATS, IncompatiblePlan
from luria_substrate.query_expression import candidate_types
from project.delegation_probe import oracle, scan
from project.reachability_pilot import transaction, uid
from project.sqlite_pilot import PLANS, Review, read_views, review_plan, union_plan


class PilotTests(unittest.TestCase):
    def test_unknown_domain_fails_closed(self):
        """A future selector can have a seed type and still expand beyond it.

        Exercise the shared publication guard directly. Today's transaction
        validator already refuses to author these hypothetical definitions.
        """
        params = {"type": uid(1)}
        legacy = dict(kind=None, standing=False, field=None, order="id")
        exact = dict(version=2, kind="composition", parameters={"type": "type"},
                     types=["type"], where=["type", "type"], order="id")
        for spec in (legacy, exact):
            self.assertEqual(candidate_types(spec, params), {uid(1)})
        for spec in (exact | {"version": 5}, exact | {"types": []},
                     exact | {"expand": "closure"}, {"sql": "SELECT 1 WHERE 0"}):
            with self.subTest(spec=spec), self.assertRaises(InvalidMutation):
                candidate_types(spec, params)

    def test_review(self):
        for storage in FORMATS:
            for mode in PLANS:
                with self.subTest(storage=storage, mode=mode), TemporaryDirectory() as tmp:
                    self.exercise(Path(tmp) / "record.db", storage, mode)

    def exercise(self, path, storage, mode):
        spec = Review(uid(1), uid(2), uid(3))
        def open_db():
            return RealizationRecord(path, storage=storage, **review_plan(spec, mode))

        def compare(record):
            live, edges = scan(record)
            roots = {x for x, _, _, _, raw in record.facts("current")
                     if x in live and json.loads(raw)["type_id"] == spec.root_type}
            available = {spec.root_type, spec.depends, spec.evidence} <= live.keys()
            state = "ok" if available else "blocked"
            self.assertEqual(record.facts("pilot_status"), {(x, state) for x in roots})
            expected = []
            witnesses = {}
            for root in sorted(roots):
                rows = oracle(live, edges, **spec.params(root)) if available else set()
                expected.append((root, state, sorted(rows)))
                for x, rev in rows:
                    witnesses.setdefault((x, rev), set()).add(root)
            self.assertEqual(read_views(record, roots), expected)
            self.assertEqual(record.facts("pilot_gap"),
                             {(r, x, rev) for r, _, rows in expected for x, rev in rows})
            counts = {(x, rev, len(rs), json.dumps(sorted(rs), separators=(",", ":")))
                      for (x, rev), rs in witnesses.items()}
            self.assertEqual(record.facts("pilot_count"), counts)

        def apply(tx):
            result = tx.commit()
            compare(record)
            return result.operators

        with open_db() as record:
            tx = transaction(record, "two roots, shared premise, diamond and cycle")
            typ = tx.define_type(object_id=spec.root_type)
            d = tx.define_predicate(object_id=spec.depends)
            e = tx.define_predicate(object_id=spec.evidence)
            r, s = (tx.create(type_id=typ) for _ in range(2))
            a, b, c, outside = (tx.create() for _ in range(4))
            # Lexical order fixes the first successful witness in the SQL plan.
            first, later = [tx.create(object_id=uid(i)) for i in (4, 5)]
            for x, y in ((r, a), (r, b), (a, c), (b, c), (s, c), (c, r)):
                tx.relate(x, d, y)
            apply(tx)
            before = record.head

            def veto(candidate):
                compare(candidate)
                raise ValueError("veto")

            tx = transaction(record, "reject first evidence and new topology together")
            tx.relate(c, e, first)
            tx.relate(s, d, outside)
            with self.assertRaisesRegex(ValueError, "veto"):
                tx.commit(validate=veto)
            self.assertEqual(record.head, before)
            compare(record)

        with open_db() as record:
            compare(record)
            tx = transaction(record, "unrelated evidence after rollback")
            tx.relate(outside, e, first)
            stats = apply(tx)
            if mode != "bulk":
                self.assertEqual(stats["pilot_gap"].evaluated, 0)
            tx = transaction(record, "empty read survives reopen")
            support = tx.relate(c, e, first)
            stats = apply(tx)
            if mode in ("split", "split_python"):
                self.assertEqual(stats["pilot_reach"].evaluated, 0)
                self.assertEqual(stats["pilot_gap"].evaluated, 1)
            tx = transaction(record, "duplicate assertion has no new logical edge")
            duplicate = tx.relate(c, e, first)
            apply(tx)
            tx = transaction(record, "one support remains")
            tx.withdraw(duplicate)
            apply(tx)
            tx = transaction(record, "second witness")
            tx.relate(c, e, later)
            apply(tx)
            # Same answer, different read set. The next withdrawal must still wake it.
            before = record.facts("pilot_gap")
            tx = transaction(record, "replace read dependency while answer stays equal")
            tx.withdraw(support)
            apply(tx)
            self.assertEqual(record.facts("pilot_gap"), before)
            tx = transaction(record, "remaining witness unavailable")
            tx.withdraw(later)
            apply(tx)
            self.assertNotEqual(record.facts("pilot_gap"), before)
            tx = transaction(record, "revision-only change")
            tx.revise(c, code="C")
            apply(tx)
            tx = transaction(record, "witness returns")
            tx.restore(later)
            apply(tx)
            for obj in [c, s, d, e, typ]:
                for action in ("withdraw", "restore"):
                    tx = transaction(record, action)
                    getattr(tx, action)(obj)
                    apply(tx)

        # A different predicate binding cannot inherit these persisted results.
        with self.assertRaises(IncompatiblePlan):
            RealizationRecord(path, storage=storage, **review_plan(Review(typ, e, d), mode))

    def test_compiled_union(self):
        for storage in FORMATS:
            with self.subTest(storage=storage), RealizationRecord(storage=storage, **union_plan()) as r:
                tx = transaction(r, "exact v2 composition union, reverse code order")
                a, b = tx.define_type(), tx.define_type()
                args = dict(types=["a", "b"], parameters={"a": "type", "b": "type"},
                            where=["or", ["type", "a"], ["type", "b"]],
                            order="code", kind="composition")
                q = tx.define_expression_query(**args)
                binding = tx.bind(q, dict(a=a, b=b))
                view = tx.view([Segment.query(binding)])
                f = tx.fragment("Z")
                z = tx.composition([Placement.slice(f, 0, 1)], code="Z", type_id=a)
                tx.commit()

                def verify(expected):
                    (row,) = r.facts("pilot_union")
                    self.assertEqual(row[:2], (binding, "ok"))
                    self.assertEqual(json.loads(row[2]), r.query_result(binding))
                    self.assertEqual(json.loads(row[2])["members"], expected)

                verify([z])
                tx = transaction(r, "first member in empty type")
                capture = tx.capture(view)
                text = tx.fragment("A", type_id=b)
                x = tx.composition([Placement.slice(text, 0, 1)], code="A", type_id=b)
                tx.commit()
                verify([x, z])
                frozen = r.capture_manifest(capture)
                tx = transaction(r, "duplicate type parameters")
                tx.revise_binding(binding, q, dict(a=b, b=b))
                tx.commit()
                verify([x])
                tx = transaction(r, "unsupported filter cannot silently widen selection")
                tx.revise_expression_query(q, **(args | {"where": ["and", *args["where"][1:]]}))
                tx.commit()
                self.assertEqual(next(iter(r.facts("pilot_union")))[1], "blocked")
                tx = transaction(r, "compatible revision")
                tx.revise_expression_query(q, **args)
                tx.commit()
                verify([x])
                self.assertEqual(r.capture_manifest(capture), frozen)
                self.assertEqual(r.realize(capture).text, "Z")
