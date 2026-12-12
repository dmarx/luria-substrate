import tempfile
from pathlib import Path
import shutil
import unittest

from luria_substrate.journal import Journal, JournalError, entries, _bytes
from luria_substrate.reconciliation import inventory, fork_history
from luria_substrate.journal_migration import migrate_journal
from luria_substrate.kernel import StaleHead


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

    def test_fork_at_identity_preserves_bytes_and_never_replaces_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source"
            src.mkdir()
            with Journal(src) as j:
                tx = j.record.transaction(actor="test", reason="first")
                oid = tx.create(code="ORIGINAL")
                j.append(tx, recorded_at="2026-12-11T12:00:00Z")
                tx = j.record.transaction(actor="test", reason="later")
                tx.revise(oid, code="LATER")
                j.append(tx, recorded_at="2026-12-10T12:00:00Z")
            first, second = entries(src)
            before = [e.path.read_bytes() for e in (first, second)]
            with self.assertRaises(StaleHead):
                fork_history(src, root / "wrong", transaction_id=first.transaction_id,
                             expected_digest=second.digest)
            self.assertFalse((root / "wrong").exists())
            dest = root / "fork"
            result = fork_history(src, dest, transaction_id=first.transaction_id,
                                  expected_digest=first.digest)
            self.assertEqual(result["head"], 1)
            self.assertEqual(entries(dest)[0].path.read_bytes(), before[0])
            with self.assertRaises(FileExistsError):
                fork_history(src, dest, transaction_id=first.transaction_id,
                             expected_digest=first.digest)
            with Journal(dest) as j:
                self.assertEqual(j.record.resolve("ORIGINAL"), oid)
                tx = j.record.transaction(actor="test", reason="alternative")
                tx.revise(oid, code="ALTERNATIVE")
                j.append(tx, recorded_at="2026-12-11T12:00:00Z")
            self.assertEqual([e.path.read_bytes() for e in entries(src)], before)
            report = inventory(dest, src)
            self.assertEqual(report["common_transaction_id"], first.transaction_id)
            self.assertEqual(report["source_suffix"][0]["recorded_at"], "2026-12-10T12:00:00Z")
            self.assertEqual(report["source_suffix"][0]["parent_id"], first.transaction_id)

    def test_reviewed_translation_and_counterfeit_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source"
            src.mkdir()
            with Journal(src) as j:
                tx = j.record.transaction(actor="test", reason="legacy")
                tx.create(code="ORIGINAL")
                j.append(tx)
            old, = entries(src)
            data = {k: old.data[k] for k in
                    ("format", "parent", "expected_head", "actor", "reason", "commands")}
            data["format"] = 1
            old.path.write_bytes(_bytes(data))
            old, = entries(src)
            dest = root / "migrated"
            migrate_journal(src, dest)
            new, = entries(dest)
            with self.assertRaisesRegex(JournalError, "unreviewed representation"):
                inventory(dest, src)
            pairs = [(new.digest, old.digest)]
            report = inventory(dest, src, reviewed_translations=pairs)
            self.assertEqual(report["common_head"], 1)
            self.assertEqual(report["common_transaction_id"], old.transaction_id)
            self.assertNotEqual(report["common_digest"], report["common_source_digest"])
            altered = dict(new.data, reason="counterfeit")
            new.path.write_bytes(_bytes(altered))
            fake, = entries(dest)
            with self.assertRaisesRegex(JournalError, "conflicting transaction identity"):
                inventory(dest, src, reviewed_translations=[(fake.digest, old.digest)])


if __name__ == "__main__":
    unittest.main()
