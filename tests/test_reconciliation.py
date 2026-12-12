import tempfile
from pathlib import Path
import shutil
import unittest

from luria_substrate.journal import Journal, JournalError, entries, _bytes
from luria_substrate.reconciliation import (inventory, fork_history, review_transaction,
                                             apply_transaction)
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


    def test_sequential_application_receipts_stale_and_explicit_omissions(self):
        # #87: later review uses its real source parent, never a local ordinal.
        from luria_substrate import Placement, Segment
        from luria_substrate.native import InvalidMutation
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local, source, candidate = (root / n for n in ("local", "source", "candidate"))
            local.mkdir()
            with Journal(local) as j:
                tx = j.record.transaction(actor="base", reason="common")
                shared = tx.create(code="SHARED")
                j.append(tx, recorded_at="2026-12-11T12:00:00Z")
            shutil.copytree(local, source)
            with Journal(local) as j:
                tx = j.record.transaction(actor="local", reason="local changes")
                tx.revise(shared, code="LOCAL")
                collision = tx.create(code="COLLISION")
                j.append(tx)
            with Journal(source) as j:
                tx = j.record.transaction(actor="incoming", reason="create")
                child = tx.create(code="COLLISION")
                omitted = tx.create(code="OMITTED")
                j.append(tx, recorded_at="2026-12-11T12:00:00Z")
                tx = j.record.transaction(actor="incoming", reason="dependent edits")
                tx.revise(child, code="FOLLOWUP")
                tx.revise(shared, code="INCOMING")
                tx.revise(omitted, code="STILL-OMITTED")
                j.append(tx, recorded_at="2026-12-10T12:00:00Z")
                tx = j.record.transaction(actor="incoming", reason="revision-bearing material")
                f = tx.fragment("source evidence")
                comp = tx.composition([Placement.slice(f, 0, 15)])
                v = tx.view([Segment.follow(comp)])
                j.append(tx)
                tx = j.record.transaction(actor="incoming", reason="capture")
                cap = tx.capture(v)
                j.append(tx)
            def bytes_at(p):
                return [e.path.read_bytes() for e in entries(p)]
            original = bytes_at(local), bytes_at(source)
            last = entries(local)[-1]
            fork_history(local, candidate, transaction_id=last.transaction_id,
                         expected_digest=last.digest)
            with Journal(candidate) as j:
                with self.assertRaisesRegex(JournalError, "no reviewed disposition"):
                    review_transaction(j, source, 3)
                first = review_transaction(j, source, 2)
                self.assertEqual(first, review_transaction(j, source, 2))
                self.assertIn("code-collision", first["commands"][0]["conflicts"])
                with self.assertRaisesRegex(JournalError, "explicit resolutions"):
                    apply_transaction(j, source, first, actor="reviewer")
                before = bytes_at(candidate)
                self.assertEqual(before, original[0])
                receipt = apply_transaction(j, source, first, actor="reviewer",
                    recorded_at="2026-12-12T12:00:00Z", resolutions={
                        child: {"action": "replace-code", "code": "RECOVERED", "reason": "avoid local collision"},
                        omitted: {"action": "omit", "reason": "exclude this intervention"}})
                self.assertNotEqual(receipt["source_id"], receipt["destination_id"])
                self.assertEqual(receipt["destination_recorded_at"], "2026-12-12T12:00:00Z")
                self.assertEqual(j.record.resolve("COLLISION"), collision)
                self.assertEqual(j.record.resolve("RECOVERED"), child)
                self.assertIsNone(j.record.get(omitted))
                with self.assertRaises(StaleHead):
                    apply_transaction(j, source, first, actor="reviewer")
                again = review_transaction(j, source, 2)
                self.assertEqual(again["disposition"], "already-accounted")
                self.assertEqual(apply_transaction(j, source, again, actor="reviewer")["receipt"], receipt)
                self.assertEqual(j.record.head, 3)
                second = review_transaction(j, source, 3)
                reports = {c["id"]: c for c in second["commands"]}
                self.assertEqual(reports[child]["source_before"], 1)
                self.assertEqual(reports[child]["local_revision"], 1)
                self.assertIn("changed-object", reports[child]["conflicts"])
                self.assertIn("omitted-source-creation", reports[omitted]["conflicts"])
                choices = {child: {"action": "replace-code", "code": "FOLLOWUP",
                                  "reason": "review source follow-up against renamed parent"},
                           shared: {"action": "omit", "reason": "retain local revision"},
                           omitted: {"action": "omit", "reason": "creation was omitted"}}
                # Stale lease: another valid local transaction advances the candidate.
                tx = j.record.transaction(actor="local", reason="advance")
                tx.create(code="ADVANCE")
                j.append(tx)
                before = bytes_at(candidate)
                with self.assertRaises(StaleHead):
                    apply_transaction(j, source, second, actor="reviewer", resolutions=choices)
                self.assertEqual(bytes_at(candidate), before)
                second = review_transaction(j, source, 3)
                applied = apply_transaction(j, source, second, actor="reviewer", resolutions=choices)
                self.assertEqual(applied["destination_revision"], 5)
                self.assertEqual(j.record.resolve("FOLLOWUP"), child)
                self.assertEqual(j.record.resolve("LOCAL"), shared)
                self.assertEqual(second["source"]["recorded_at"], "2026-12-10T12:00:00Z")
                for n in (4, 5):
                    review = review_transaction(j, source, n)
                    self.assertTrue(all("unsupported-payload" in c["conflicts"] for c in review["commands"]))
                    before = bytes_at(candidate)
                    cid = review["commands"][0]["id"]
                    resolutions = {c["id"]: {"action": "omit", "reason": "preserve source material without repinning"}
                                   for c in review["commands"]}
                    invalid = {**resolutions, cid: {"action": "replace-code", "code": "UNSAFE", "reason": "no"}}
                    with self.assertRaisesRegex(JournalError, "unsupported lineage resolution"):
                        apply_transaction(j, source, review, actor="reviewer", resolutions=invalid)
                    self.assertEqual(bytes_at(candidate), before)
                    apply_transaction(j, source, review, actor="reviewer", resolutions=resolutions)
                self.assertIsNone(j.record.get(cap))
                snapshot = j.record.facts("revision")
                final = j.digest
                self.assertEqual(j.record.head, 7)
            with Journal(candidate) as j:
                self.assertEqual(j.digest, final)
                self.assertEqual(j.record.facts("revision"), snapshot)
                for n in range(2, 6):
                    review = review_transaction(j, source, n)
                    self.assertEqual(review["disposition"], "already-accounted")
                    self.assertEqual(len(review["receipt"]["dispositions"]), len(entries(source)[n-1].data["commands"]))
            self.assertEqual((bytes_at(local), bytes_at(source)), original)
            self.assertEqual(bytes_at(candidate)[:2], original[0])


    def test_counterfeit_receipt_provenance_and_disposition_fail_closed(self):
        import json
        from luria_substrate.native import canonical
        from luria_substrate.reconciliation import _lineage_receipt_id
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            with Journal(source) as j:
                tx = j.record.transaction(actor="source", reason="base")
                tx.create(code="BASE")
                j.append(tx)
                tx = j.record.transaction(actor="source", reason="incoming")
                oid = tx.create(code="INCOMING")
                j.append(tx, recorded_at="2026-12-11T12:00:00Z")
            first, second = entries(source)
            receipt_id = _lineage_receipt_id(second.transaction_id)
            honest = root / "honest"
            fork_history(source, honest, transaction_id=first.transaction_id,
                         expected_digest=first.digest)
            with Journal(honest) as j:
                review = review_transaction(j, source, 2)
                apply_transaction(j, source, review, actor="reviewer")
                payload = json.loads(j.record.get(receipt_id).data["text"]["content"])
            for field, value in (("source_recorded_at", None), ("source_actor", "forged"),
                                 ("source_parent_id", None), ("source_revision", 42),
                                 ("review", "0" * 64)):
                with self.subTest(field=field):
                    candidate = root / field
                    fork_history(source, candidate, transaction_id=first.transaction_id,
                                 expected_digest=first.digest)
                    with Journal(candidate) as j:
                        tx = j.record.transaction(actor="reviewer", reason="counterfeit")
                        tx.create(object_id=oid, code="INCOMING")
                        tx.fragment(canonical({**payload, field: value}), object_id=receipt_id)
                        j.append(tx)
                        with self.assertRaisesRegex(JournalError, "receipt identity"):
                            review_transaction(j, source, 2)
            candidate = root / "unrelated-replacement"
            fork_history(source, candidate, transaction_id=first.transaction_id,
                         expected_digest=first.digest)
            with Journal(candidate) as j:
                tx = j.record.transaction(actor="reviewer", reason="counterfeit")
                tx.create(object_id=oid, code="INCOMING", properties={})
                # A structurally valid receipt must not accept a disposition
                # with an absent rationale, even with exact applied commands.
                forged = json.loads(json.dumps(payload))
                forged["dispositions"][0]["reason"] = ""
                tx.fragment(canonical(forged), object_id=receipt_id)
                j.append(tx)
                with self.assertRaisesRegex(JournalError, "receipt identity"):
                    review_transaction(j, source, 2)


if __name__ == "__main__":
    unittest.main()
