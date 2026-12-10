import random
import tempfile
import unittest
from pathlib import Path

from luria_substrate import AccessPath, Collection, Domain, IncompatiblePlan, Operator, StaleHead, Store
from luria_substrate.graph import open_graph


def apply(db, added=(), removed=(), **kw):
    return db.apply(added=added, removed=removed, actor="test", reason="test mutation", **kw)


class GraphTests(unittest.TestCase):
    def test_redundant_support_and_atomic_replacement(self):
        with open_graph() as db:
            base = {("type", (x, "CLAIM")) for x in ("c", "p")}
            for a in ("a", "b"):
                base |= {("type", (a, "ARG")), ("edge", (a, "concludes", "c")),
                         ("edge", (a, "rests_on", "p"))}
            apply(db, base)
            self.assertEqual(db.facts("argued_from"), {("c", "p")})
            result = apply(db, {("standing", ("a", "Rejected"))})
            self.assertEqual(db.facts("argument_support"), {("c", "p", "b")})
            self.assertEqual(result.operators["argued_from"].retracted, 0)
            self.assertEqual(result.operators["argument_chain"].evaluated, 0)
            result = apply(db, {("standing", ("b", "Rejected"))},
                           {("standing", ("a", "Rejected"))})
            self.assertEqual(result.operators["argued_from"].retracted, 0)
            self.assertEqual(result.operators["argued_from"].inserted, 0)
            self.assertEqual(db.facts("argument_support"), {("c", "p", "a")})
            apply(db, {("standing", ("a", "Rejected"))})
            self.assertFalse(db.facts("argued_from"))
            self.assertFalse(db.facts("chain"))

    def test_empty_lookup_reopen_and_removal(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "record.db"
            with open_graph(path) as db:
                apply(db, {("type", ("a", "ARG")), ("type", ("c", "CLAIM")),
                           ("edge", ("a", "concludes", "c")),
                           ("edge", ("a", "rests_on", "p"))})
                self.assertFalse(db.facts("argued_from"))
                base = db.base_at(1)
            with open_graph(path) as db:
                apply(db, {("type", ("p", "CLAIM"))}, expected_head=1)
                self.assertEqual(db.facts("argued_from"), {("c", "p")})
                self.assertEqual(db.base_at(1), base)
                apply(db, removed={("type", ("a", "ARG"))})
                self.assertFalse(db.facts("argued_from"))
                self.assertFalse(db.facts("argument_support"))

    def test_bridge_and_findings(self):
        with open_graph() as db:
            base = {("type", (x, "CLAIM")) for x in "abcd"}
            base |= {("line", (x, "left" if x in "ab" else "right")) for x in "abcd"}
            base |= {("edge", ("a", "rests_on", "b")),
                     ("edge", ("c", "rests_on", "d")),
                     ("edge", ("b", "rests_on", "c")),
                     ("standing", ("b", "Active")),
                     ("standing", ("c", "Proposed"))}
            apply(db, base)
            self.assertIn(("unbound_line", "a", "a"), db.facts("chain"))
            self.assertEqual(db.facts("inverted_premise"), {("b", "c")})
            apply(db, removed={("edge", ("b", "rests_on", "c"))})
            self.assertFalse(db.facts("inverted_premise"))
            self.assertEqual(db.facts("chain"),
                             {("member", "a", "a"), ("member", "a", "b"),
                              ("member", "c", "c"), ("member", "c", "d")})

    def test_rollback_and_stale_head(self):
        with open_graph() as db:
            apply(db, {("type", ("a", "ARG"))})
            before = db.base_at(1)
            def reject(_):
                raise RuntimeError("reject")
            with self.assertRaises(RuntimeError):
                apply(db, {("standing", ("a", "Rejected"))}, validate=reject)
            self.assertEqual(db.head, 1)
            self.assertEqual(db.base_at(1), before)
            self.assertFalse(db.facts("standing"))
            with self.assertRaises(StaleHead):
                apply(db, expected_head=0)
            with self.assertRaises(ValueError):
                apply(db, {("argued_from", ("c", "p"))})
            self.assertEqual(db.head, 1)

    def test_randomized_incremental_vs_fresh(self):
        rng = random.Random(19)
        universe = ([("type", (a, "ARG")) for a in "xyz"]
                    + [("type", (c, "CLAIM")) for c in "abcd"]
                    + [("standing", (a, "Rejected")) for a in "xyz"]
                    + [("edge", (a, rel, c)) for a in "xyz"
                       for rel in ("concludes", "rests_on") for c in "abcd"]
                    + [("edge", (a, "rests_on", b)) for a in "abcd" for b in "abcd"]
                    + [("line", (a, v)) for a in "abcd" for v in ("L", "R")]
                    + [("standing", (a, v)) for a in "abcd" for v in ("Active", "Proposed")])
        state = set()
        with open_graph() as incremental:
            for i in range(200):
                changed = set(rng.sample(universe, rng.randint(1, 5)))
                added, removed = changed - state, changed & state
                state ^= changed
                apply(incremental, added, removed)
                with open_graph() as reference:
                    apply(reference, state)
                    for name in incremental.outputs:
                        self.assertEqual(incremental.facts(name), reference.facts(name), (i, name))
                self.assertEqual(incremental.base_at(incremental.head), state)


class KernelTests(unittest.TestCase):
    def test_empty_domain_and_dynamic_reads(self):
        collections = (Collection("subject", 1), Collection("value", 2), Collection("out", 2))
        paths = (AccessPath("subjects", "subject", ()), AccessPath("values", "value", (0,)))
        def evaluate(key, reader):
            return reader.lookup("values", key)
        op = Operator("op", "out", ("values",), evaluate, Domain("subjects", (), (0,)))
        with Store(":memory:", collections, paths, (op,)) as db:
            apply(db, {("subject", ("a",))})
            self.assertFalse(db.facts("out"))
            result = apply(db, {("value", ("b", 1))})
            self.assertEqual(result.operators["op"].evaluated, 0)
            result = apply(db, {("value", ("a", 2))})
            self.assertEqual(result.operators["op"].evaluated, 1)
            self.assertEqual(db.facts("out"), {("a", 2)})
            apply(db, {("subject", ("b",))})
            self.assertEqual(db.facts("out"), {("a", 2), ("b", 1)})
            apply(db, removed={("subject", ("a",))})
            self.assertEqual(db.facts("out"), {("b", 1)})

    def test_incompatible_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "db"
            with Store(path, (Collection("a", 1),), (), ()) as db:
                apply(db, {("a", (1,))})
            with self.assertRaises(IncompatiblePlan):
                Store(path, (Collection("a", 2),), (), ())

    def test_undeclared_reads_reject_transaction(self):
        collections = (Collection("base", 1), Collection("out", 1))
        paths = (AccessPath("all", "base", ()),)
        op = Operator("bad", "out", (), lambda key, reader: reader.lookup("all"))
        with Store(":memory:", collections, paths, (op,)) as db:
            with self.assertRaises(ValueError):
                apply(db, {("base", (1,))})
            self.assertEqual(db.head, 0)
            self.assertFalse(db.facts("base"))


if __name__ == "__main__":
    unittest.main()
