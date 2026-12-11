"""Contract tests for opt-in logical maintenance diagnostics."""
import unittest

from luria_substrate.graph import COLLECTIONS, PATHS, OPERATORS
from luria_substrate.kernel import Store, TraceEvent


def apply(store, added=(), removed=(), **kwargs):
    return store.apply(added=added, removed=removed,
                       actor="test", reason="trace fixture", **kwargs)


class MaintenanceTraceTests(unittest.TestCase):
    def scenario(self, storage):
        with Store(":memory:", COLLECTIONS, PATHS, OPERATORS, storage=storage) as db:
            base = {("type", ("c", "CLAIM"))}
            for a in ("a", "b"):
                base.update({("type", (a, "ARG")),
                             ("edge", (a, "concludes", "c")),
                             ("edge", (a, "rests_on", "p"))})
            first = apply(db, base, trace_limit=1000)
            self.assertEqual(first.trace.omitted, 0)
            self.assertFalse(db.facts("argued_from"))
            self.assertEqual(db.supporting_partitions("argued_from", ("c", "p")), ())
            second = apply(db, {("type", ("p", "CLAIM"))}, trace_limit=1000)
            self.assertIn(TraceEvent("argued_from", "invalidated", ("a",),
                                     ("type_of", ("p",))), second.trace.events)
            self.assertEqual(db.supporting_partitions("argued_from", ("c", "p")),
                             (("a",), ("b",)))
            reject_a = ("standing", ("a", "Rejected"))
            third = apply(db, {reject_a}, trace_limit=1000)
            self.assertIn(TraceEvent("argued_from", "output_retained", row=("c", "p")),
                          third.trace.events)
            fourth = apply(db, {("standing", ("b", "Rejected"))}, {reject_a},
                           trace_limit=1000)
            self.assertEqual(fourth.operators["argument_chain"].evaluated, 0)
            self.assertIn(TraceEvent("argued_from", "output_retained", row=("c", "p")),
                          fourth.trace.events)
            self.assertEqual(db.supporting_partitions("argued_from", ("c", "p")), (("a",),))
            fifth = apply(db, removed={("type", ("a", "ARG"))}, trace_limit=1000)
            self.assertIn(TraceEvent("argued_from", "retired", ("a",),
                                     ("instances", ("ARG",))), fifth.trace.events)
            self.assertIn(TraceEvent("argued_from", "output_retracted", row=("c", "p")),
                          fifth.trace.events)
            return tuple(c.trace for c in (first, second, third, fourth, fifth))

    def test_logical_events_match_across_formats(self):
        expected = self.scenario("json")
        for storage in ("compact", "interned"):
            with self.subTest(storage=storage):
                self.assertEqual(self.scenario(storage), expected)

    def test_bound_and_veto_and_disabled(self):
        for storage in ("json", "compact", "interned"):
            with self.subTest(storage=storage):
                with Store(":memory:", COLLECTIONS, PATHS, OPERATORS,
                           storage=storage) as db:
                    base = {("type", ("a", "ARG")), ("type", ("b", "ARG"))}
                    def veto(candidate):
                        raise RuntimeError("veto")
                    with self.assertRaisesRegex(RuntimeError, "veto"):
                        apply(db, base, trace_limit=1, validate=veto)
                    self.assertEqual(db.head, 0)
                    self.assertFalse(db.facts("type"))
                    result = apply(db, base, trace_limit=1)
                    self.assertEqual(len(result.trace.events), 1)
                    self.assertGreater(result.trace.omitted, 0)
                    self.assertIsNone(apply(db).trace)
                    with self.assertRaises(ValueError):
                        apply(db, trace_limit=-1)

    def test_multiple_read_causes(self):
        with Store(":memory:", COLLECTIONS, PATHS, OPERATORS) as db:
            apply(db, {("type", ("a", "ARG"))})
            result = apply(db, {("edge", ("a", "concludes", "c")),
                                ("edge", ("a", "rests_on", "p"))}, trace_limit=1000)
            causes = {e.access for e in result.trace.events
                      if e.operator == "argued_from" and e.kind == "invalidated"}
            self.assertEqual(causes, {("outgoing", ("a", "concludes")),
                                      ("outgoing", ("a", "rests_on"))})


if __name__ == "__main__":
    unittest.main()
