"""Smoke the baseline's correctness checks, never assert timing."""
from contextlib import redirect_stdout
import io
import json
import unittest

from luria_substrate.kernel_baseline import main


class KernelBaselineTests(unittest.TestCase):
    def test_bounded_baseline(self):
        for storage in ("json", "compact", "interned"):
            with self.subTest(storage=storage):
                output = io.StringIO()
                with redirect_stdout(output):
                    main(["--storage", storage, "--size", "4", "--reads", "2", "--rounds", "1"])
                report = json.loads(output.getvalue())
                self.assertTrue(report["verified"])
                cases = {m["case"]: m for m in report["measurements"]}
                self.assertEqual(cases["stable_reads"]["operators"]["out"]["evaluated"], 1)
                self.assertEqual(cases["shared_fanout"]["operators"]["out"]["evaluated"], 4)
                self.assertEqual(cases["domain_duplicate_remove"]["operators"]["out"]["evaluated"], 0)
                self.assertIsNone(cases["veto"]["operators"])


if __name__ == "__main__":
    unittest.main()
