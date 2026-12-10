import random
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from luria_substrate import (Record, InvalidMutation, StaleHead, IncompatiblePlan,
                             AccessPath, Collection, Domain, Operator)
from luria_substrate.graph import open_graph


def tx(record, reason="test"):
    return record.transaction(actor="tester", reason=reason)


class NativeTests(unittest.TestCase):
    def test_native_revisions_and_identity_survive_rename_and_reclassification(self):
        with Record() as record:
            t = tx(record, "initial ontology and claim")
            claim = t.create("type", code="CLAIM")
            theory = t.create("type", code="THEORY")
            active = t.create("term", code="active")
            title = t.create("field", code="title")
            e = t.create(code="CLAIM-001", type_id=claim, standing=active,
                         properties={title: {"text": "First", "tags": ["x", 3, True, None]}})
            t.commit()
            old = record.get(e)
            old.data["properties"][title]["text"] = "not a mutation"
            self.assertEqual(record.get(e).data["properties"][title]["text"], "First")
            t = tx(record, "move to theory")
            t.revise(e, code="THEORY-001", type_id=theory)
            result = t.commit()
            self.assertEqual(record.resolve("THEORY-001"), e)
            self.assertIsNone(record.resolve("CLAIM-001"))
            self.assertEqual(record.at(e, 1), old)
            self.assertIsNone(record.at(e, 0))
            self.assertEqual([r.number for r in record.history(e)], [1, 2])
            self.assertEqual(record.lookup("type_members", (claim,)), set())
            self.assertEqual(record.lookup("type_members", (theory,)), {(theory, e)})
            self.assertEqual(record.lookup("standing_members", (active,)), {(active, e)})
            self.assertEqual(result.operators["classification"].evaluated, 1)
            self.assertEqual(result.operators["standing"].inserted, 0)
            self.assertEqual(result.operators["standing"].retracted, 0)
            self.assertEqual(record.commit_info(2).reason, "move to theory")
            event, = record.commit_info(2).events
            self.assertEqual((event.object_id, event.operation, event.before, event.after),
                             (e, "revise", 1, 2))

    def test_relation_assertion_identity_redundant_support_and_withdrawal(self):
        with Record() as record:
            t = tx(record)
            a = t.create()
            b = t.create()
            p = t.create("predicate", code="supports")
            r1 = t.relate(a, p, b)
            r2 = t.relate(a, p, b)
            # Relations can themselves be the endpoints of assertions.
            annotation = t.relate(r1, p, r2)
            t.commit()
            self.assertEqual(record.lookup("outgoing", (a, p)), {(a, p, b)})
            self.assertIn((r1, p, r2, annotation), record.facts("asserted_relation"))
            t = tx(record)
            t.withdraw(r1)
            result = t.commit()
            self.assertEqual(result.operators["asserted_edge"].retracted, 0)
            self.assertNotIn((a, p, b, r1), record.facts("asserted_relation"))
            self.assertIn((a, p, b, r2), record.facts("asserted_relation"))
            # No implicit cascading epistemic changes on endpoint withdrawal.
            self.assertIn((r1, p, r2), record.facts("asserted_edge"))
            t = tx(record)
            t.withdraw(r2)
            t.commit()
            self.assertNotIn((a, p, b), record.facts("asserted_edge"))
            self.assertTrue(record.get(r1).data["withdrawn"])
            self.assertFalse(record.at(r1, 1).data["withdrawn"])
            t = tx(record)
            t.restore(r1)
            t.commit()
            self.assertIn((a, p, b), record.facts("asserted_edge"))

    def test_bifurcating_supersession_and_historical_standing(self):
        with Record() as record:
            t = tx(record)
            active = t.create("term", code="Active")
            old = t.create("type", code="OLD", standing=active)
            member = t.create(type_id=old, standing=active)
            t.commit()
            t = tx(record)
            first = t.create("type", code="FIRST")
            second = t.create("type", code="SECOND")
            t.supersede(old, [first, second])
            t.commit()
            self.assertEqual(record.lookup("successors_of", (old,)),
                             {(old, first), (old, second)})
            self.assertEqual(record.resolve("OLD"), old)
            self.assertEqual(record.get(member).data["type_id"], old)
            self.assertIn((old, member), record.facts("classification"))
            self.assertNotIn((active, old), record.facts("standing"))
            self.assertEqual(record.at(old, 1).data["successors"], [])
            self.assertEqual(record.at(old, 2).data["successors"], sorted([first, second]))
            t = tx(record)
            t.restore(old)
            t.commit()
            self.assertFalse(record.lookup("successors_of", (old,)))
            self.assertEqual(record.at(old, 2).data["successors"], sorted([first, second]))

    def test_invalid_mutations_rollback_and_code_swaps(self):
        with Record() as record:
            t = tx(record)
            a = t.create(code="A")
            b = t.create(code="B")
            p = t.create("predicate")
            t.commit()
            for make in (
                lambda t: t.create(code="A"),
                lambda t: t.create(type_id=p),
                lambda t: t.relate(a, p, str(uuid4())),
                lambda t: t.supersede(a, [a]),
                lambda t: t.revise(a, code="A"),
                lambda t: t.create(object_id=a),
                lambda t: t.create(properties={p: "not a field"}),
            ):
                candidate = tx(record)
                make(candidate)
                with self.assertRaises(InvalidMutation):
                    candidate.commit()
                self.assertEqual(record.head, 1)
                self.assertEqual(len(record.facts("identity")), 3)
                self.assertEqual(len(record.facts("revision")), 3)
            t = tx(record)
            t.revise(a, code="B")
            t.revise(b, code="A")
            t.commit()
            self.assertEqual(record.resolve("A"), b)
            self.assertEqual(record.resolve("B"), a)
            with self.assertRaises(InvalidMutation):
                tx(record).create(properties={p: float("nan")})

    def test_durable_history_stale_head_and_candidate_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "record.db"
            with Record(path) as record:
                t = tx(record)
                a = t.create(code="A")
                t.commit()
                stale = tx(record)
                stale.revise(a, code="stale")
                with Record(path) as other:
                    t = tx(other)
                    t.revise(a, code="B")
                    t.commit()
                with self.assertRaises(StaleHead):
                    stale.commit()
                self.assertEqual(record.head, 2)
                t = tx(record)
                t.revise(a, code="C")
                def reject(candidate):
                    self.assertEqual(candidate.head, 3)
                    self.assertEqual(candidate.at(a, 3).data["code"], "C")
                    self.assertEqual(candidate.commit_info(3).events[0].operation, "revise")
                    self.assertEqual(candidate.resolve("C"), a)
                    raise RuntimeError("policy veto")
                with self.assertRaisesRegex(RuntimeError, "policy veto"):
                    t.commit(validate=reject)
                self.assertEqual(record.head, 2)
                self.assertIsNone(record.resolve("C"))
                self.assertEqual(record.resolve("B"), a)
                self.assertEqual(len(record.history(a)), 2)
            with Record(path) as record:
                self.assertEqual(record.at(a, 1).data["code"], "A")
                self.assertEqual(record.get(a).data["code"], "B")
                self.assertEqual(record.commit_info(2).actor, "tester")
                t = tx(record)
                t.revise(a, code="D")
                t.commit()
                self.assertEqual([r.number for r in record.history(a)], [1, 2, 3])
            with self.assertRaises(IncompatiblePlan):
                open_graph(path)

    def test_randomized_projection_matches_independent_model(self):
        rng = random.Random(17)
        with Record() as record:
            t = tx(record)
            kinds = [t.create("type") for _ in range(3)]
            people = [t.create(type_id=kinds[0]) for _ in range(15)]
            predicate = t.create("predicate")
            relations = {}
            for _ in range(20):
                a, b = rng.sample(people, 2)
                rid = t.relate(a, predicate, b)
                relations[rid] = (a, predicate, b)
            t.commit()
            types = {p: kinds[0] for p in people}
            live = set(relations)
            for i in range(100):
                t = tx(record)
                for p in rng.sample(people, 3):
                    new = rng.choice([k for k in kinds if k != types[p]])
                    t.revise(p, type_id=new)
                    types[p] = new
                for r in rng.sample(list(relations), 3):
                    if r in live:
                        t.withdraw(r)
                        live.remove(r)
                    else:
                        t.restore(r)
                        live.add(r)
                t.commit()
                self.assertEqual(record.facts("classification"),
                                 {(k, p) for p, k in types.items()})
                self.assertEqual(record.facts("asserted_relation"),
                                 {(*relations[r], r) for r in live})
                self.assertEqual(record.facts("asserted_edge"), {relations[r] for r in live})
                self.assertEqual(record.head, i + 2)

    def test_extension_operators_observe_semantic_deltas(self):
        # A governance operator that reports members with no outgoing edge.
        claim, supports, title = (str(uuid4()) for _ in range(3))
        def unsupported(key, reader):
            (oid,) = key
            return {key} if not reader.lookup("outgoing", (oid, supports)) else set()
        extension = dict(
            collections=(Collection("unsupported", 1),),
            paths=(AccessPath("unsupported_members", "unsupported", ()),),
            operators=(Operator("unsupported", "unsupported", ("outgoing",), unsupported,
                                Domain("type_members", (claim,), (1,)),
                                version="1:" + supports),),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "native.db"
            with Record(path, **extension) as record:
                t = tx(record)
                t.create("type", object_id=claim)
                t.create("predicate", object_id=supports)
                t.create("field", object_id=title)
                a = t.create(type_id=claim)
                b = t.create(type_id=claim)
                t.commit()
                self.assertEqual(record.facts("unsupported"), {(a,), (b,)})
                t = tx(record)
                t.revise(a, properties={title: "new expression"})
                stats = t.commit().operators
                self.assertEqual(stats["unsupported"].evaluated, 0)
                t = tx(record)
                rid = t.relate(a, supports, b)
                stats = t.commit().operators
                self.assertEqual(stats["unsupported"].evaluated, 1)
                self.assertEqual(record.facts("unsupported"), {(b,)})
            with Record(path, **extension) as record:
                t = tx(record)
                t.withdraw(rid)
                t.commit()
                self.assertEqual(record.facts("unsupported"), {(a,), (b,)})
            with self.assertRaises(IncompatiblePlan):
                Record(path)
        with self.assertRaises(InvalidMutation):
            Record(collections=(Collection("arbitrary_base", 1),))

    def test_snapshot_read_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "native.db"
            with Record(path) as reader, Record(path) as writer:
                t = tx(writer)
                a = t.create(code="A")
                t.commit()
                with reader.snapshot() as head:
                    self.assertEqual(head, 1)
                    t = tx(writer)
                    t.revise(a, code="B")
                    t.commit()
                    self.assertEqual(reader.head, 1)
                    self.assertEqual(reader.get(a).data["code"], "A")
                    with reader.snapshot() as nested:
                        self.assertEqual(nested, head)
                    self.assertEqual(reader.resolve("A"), a)
                self.assertEqual(reader.head, 2)
                self.assertEqual(reader.resolve("B"), a)
