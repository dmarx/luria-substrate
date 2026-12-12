"""Counterfactual outcomes require explicit disposition of blocked descendants."""
import tempfile
import unittest
from pathlib import Path

from project.lineage_counterfactual import run


class CounterfactualLineageTests(unittest.TestCase):
    def test_omission_and_substitution(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run(Path(tmp) / "experiment")
            self.assertTrue(report["source_unchanged"])
            self.assertFalse(report["causal_inference"])
            original = report["original"]["outcome"]
            self.assertEqual(original["intervention"]["code"], "DEPENDENT-OUTCOME")
            for name, arm in report["alternatives"].items():
                self.assertFalse(arm["blocked_intermediate"]["complete_outcome"])
                self.assertEqual(arm["blocked_intermediate"]["status"], "blocked")
                self.assertEqual(arm["outcome"]["independent"], original["independent"])
                self.assertEqual(len(arm["receipts"]), 3)
            omit = report["alternatives"]["omission"]
            self.assertFalse(omit["outcome"]["intervention"]["exists"])
            self.assertEqual(omit["receipts"][1]["dispositions"][0]["action"], "omit")
            substitute = report["alternatives"]["substitution"]
            self.assertEqual(substitute["outcome"]["intervention"]["code"], "ALTERNATIVE-OUTCOME")
