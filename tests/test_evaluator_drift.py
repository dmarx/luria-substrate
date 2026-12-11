"""Characterization of the trusted operator version contract.

These tests deliberately violate the manual version-bump obligation.
A passing counterexample documents the current limitation, not desired
future behavior. No fingerprinting policy is assumed.
"""
from pathlib import Path
import tempfile
import unittest

from luria_substrate import (
    AccessPath, Collection, Domain, IncompatiblePlan, Operator, Store,
)


COLLECTIONS = (
    Collection("subject", 1), Collection("value", 2), Collection("out", 2),
)
PATHS = (
    AccessPath("subjects", "subject", ()),
    AccessPath("values", "value", (0,)),
)
INITIAL = {
    ("subject", ("a",)), ("subject", ("b",)),
    ("value", ("a", 2)), ("value", ("b", 3)),
}
ADDED = {("value", ("a", 5))}
REMOVED = {("value", ("a", 2))}
FINAL = (INITIAL - REMOVED) | ADDED


def plan(multiplier, version="1"):
    # Identical function source and declared version, different closure.
    def evaluate(key, reader):
        return {(subject, value * multiplier)
                for subject, value in reader.lookup("values", key)}
    return (Operator("multiply", "out", ("values",), evaluate,
                     Domain("subjects", (), (0,)), version=version),)


def open_store(path, storage, multiplier, version="1"):
    return Store(path, COLLECTIONS, PATHS, plan(multiplier, version), storage=storage)


def apply(store, added=(), removed=()):
    return store.apply(added=added, removed=removed, actor="test",
                       reason="evaluator drift characterization",
                       expected_head=store.head)


class EvaluatorDriftTests(unittest.TestCase):
    def test_same_version_changed_closure_can_mix_generations(self):
        for storage in ("json", "compact", "interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "record.db"
                with open_store(path, storage, 2) as original:
                    apply(original, INITIAL)
                    self.assertEqual(original.facts("out"), {("a", 4), ("b", 6)})
                    manifest = original.logical_manifest
                with open_store(path, storage, 3) as reopened:
                    self.assertEqual(reopened.logical_manifest, manifest)
                    self.assertEqual(reopened.facts("out"), {("a", 4), ("b", 6)})
                    result = apply(reopened, ADDED, REMOVED)
                    self.assertEqual(result.operators["multiply"].evaluated, 1)
                    self.assertEqual(reopened.base_at(reopened.head), FINAL)
                    mixed = reopened.facts("out")
                    self.assertEqual(mixed, {("a", 15), ("b", 6)})
                with open_store(":memory:", storage, 3) as fresh:
                    apply(fresh, FINAL)
                    correct = fresh.facts("out")
                    self.assertEqual(correct, {("a", 15), ("b", 9)})
                    self.assertEqual(mixed - correct, {("b", 6)})
                    self.assertEqual(correct - mixed, {("b", 9)})
                with open_store(path, storage, 3) as reopened:
                    self.assertEqual(reopened.facts("out"), mixed)

    def test_declared_version_change_refuses_existing_materialization(self):
        for storage in ("json", "compact", "interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "record.db"
                with open_store(path, storage, 2) as original:
                    apply(original, INITIAL)
                with self.assertRaises(IncompatiblePlan):
                    with open_store(path, storage, 3, version="2"):
                        self.fail("changed plan unexpectedly opened")
                with open_store(path, storage, 2) as original:
                    self.assertEqual(original.head, 1)
                    self.assertEqual(original.facts("out"), {("a", 4), ("b", 6)})

    def test_compatible_implementation_can_have_same_declared_version(self):
        def equivalent(key, reader):
            return {(subject, value + value)
                    for subject, value in reader.lookup("values", key)}
        equivalent_plan = (Operator("multiply", "out", ("values",), equivalent,
                                    Domain("subjects", (), (0,)), version="1"),)
        for storage in ("json", "compact", "interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "record.db"
                with open_store(path, storage, 2) as original:
                    apply(original, INITIAL)
                with Store(path, COLLECTIONS, PATHS, equivalent_plan,
                           storage=storage) as reopened:
                    apply(reopened, ADDED, REMOVED)
                    self.assertEqual(reopened.facts("out"), {("a", 10), ("b", 6)})
                with Store(":memory:", COLLECTIONS, PATHS, equivalent_plan,
                           storage=storage) as fresh:
                    apply(fresh, FINAL)
                    self.assertEqual(fresh.facts("out"), {("a", 10), ("b", 6)})


if __name__ == "__main__":
    unittest.main()
