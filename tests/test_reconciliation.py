import tempfile
from pathlib import Path
import shutil
import unittest

from luria_substrate.journal import Journal
from luria_substrate.reconciliation import inventory


class ReconciliationTests(unittest.TestCase):
    def test_divergence_and_actual_source_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "local"
            source = Path(tmp) / "source"
            local.mkdir()
            with Journal(local) as j:
                t = j.record.transaction(actor="test",reason="common")
                shared = t.create("entity",code="SHARED")
                j.append(t)
            shutil.copytree(local,source)
            with Journal(local) as j:
                t = j.record.transaction(actor="test",reason="local edit")
                t.revise(shared,code="LOCAL")
                t.create("entity",code="COLLISION")
                j.append(t)
            with Journal(source) as j:
                t = j.record.transaction(actor="test",reason="incoming creation")
                child = t.create("entity",code="COLLISION")
                j.append(t)
                t = j.record.transaction(actor="test",reason="incoming follow-up")
                t.revise(child,code="FOLLOWUP")
                t.revise(shared,code="INCOMING")
                j.append(t)
            def contents(p):
                return {f.name:f.read_bytes() for f in p.glob("*.json")}
            before = contents(local), contents(source)
            report = inventory(local,source)
            self.assertEqual(report["common_head"],1)
            self.assertEqual(report["local_head"],2)
            self.assertEqual(report["source_head"],3)
            first, second = report["source_suffix"]
            self.assertIn("code-collision",first["commands"][0]["conflicts"])
            follow = next(c for c in second["commands"] if c["id"]==child)
            self.assertEqual(follow["source_before"],1)
            self.assertIn("missing-local-object",follow["conflicts"])
            shared_report = next(c for c in second["commands"] if c["id"]==shared)
            self.assertIn("changed-object",shared_report["conflicts"])
            self.assertEqual(report,inventory(local,source))
            self.assertEqual(before,(contents(local),contents(source)))
            self.assertEqual(inventory(local,local)["source_suffix"],[])


if __name__ == "__main__":
    unittest.main()
