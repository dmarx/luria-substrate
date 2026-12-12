"""Parity scope audit must fail closed on missing upstream coverage."""
import unittest
from project.parity_scope import audit, upstream_skipped


class ParityScopeTests(unittest.TestCase):
    def test_class_and_method_skips_and_registry_gap(self):
        @unittest.skip("requires pinned Luria")
        class ClassSkip(unittest.TestCase):
            def test_example(self):
                pass

        class MethodSkip(unittest.TestCase):
            @unittest.skip("requires Clingo")
            def test_example(self):
                pass

            @unittest.skip("requires optional PyArrow and DuckDB")
            def test_unrelated(self):
                pass

        ClassSkip.__module__ = "registered"
        MethodSkip.__module__ = "new_module"
        tests = [ClassSkip("test_example"), MethodSkip("test_example"),
                 MethodSkip("test_unrelated")]
        self.assertEqual([m for m, _ in upstream_skipped(tests)], ["new_module", "registered"])
        with self.assertRaisesRegex(ValueError, "missing from parity registry"):
            audit(tests, ("registered",))
        result = audit(tests, ("registered", "new_module"))
        self.assertEqual(len(result["upstream_skipped_test_ids"]), 2)
        with self.assertRaisesRegex(ValueError, "not discovered"):
            audit(tests, ("registered", "new_module", "missing"))
