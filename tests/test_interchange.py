import json
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate import Placement, RealizationRecord, Segment, StaleHead
from luria_substrate.interchange import (
    _receipt_id, _seal, apply_changeset, export_changeset, export_checkpoint,
    materialize_checkpoint, review_changeset,
)
from luria_substrate.journal import Journal, JournalError, entries, _bytes
from luria_substrate.native import InvalidMutation


class InterchangeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / "base"
        self.base.mkdir()
        with Journal(self.base) as journal:
            tx = journal.record.transaction(actor="base", reason="shared history")
            self.typ = tx.define_type(code="KIND")
            self.first = tx.create(code="FIRST", type_id=self.typ)
            self.second = tx.create(code="SECOND", type_id=self.typ)
            self.predicate = tx.define_predicate(code="RELATED")
            fragment = tx.fragment("captured original")
            self.composition = tx.composition([Placement.slice(fragment, 0, 17)])
            self.view = tx.view([Segment.follow(self.composition)])
            journal.append(tx)

    def fork(self, name):
        return shutil.copytree(self.base, self.root / name)

    def apply(self, journal, bundle, *, resolutions=None):
        return apply_changeset(journal, bundle, expected_head=journal.record.head,
                               expected_digest=journal.digest, actor="reviewer", resolutions=resolutions)

    def test_independent_changes_preserve_intent_and_restart(self):
        first_branch = self.fork("branch-a")
        second_branch = self.fork("branch-b")
        with Journal(first_branch) as first:
            tx = first.record.transaction(actor="Alice", reason="rename first")
            tx.revise(self.first, code="FIRST-A")
            first.append(tx)
        with Journal(second_branch) as second:
            tx = second.record.transaction(actor="Bob", reason="rename second")
            tx.revise(self.second, code="SECOND-B")
            second.append(tx)
        bundle = export_changeset(second_branch, 2)
        with Journal(first_branch) as dest:
            review = review_changeset(dest, bundle)
            self.assertEqual(review.conflicts, ())
            self.assertEqual(review.base_head, 1)
            self.apply(dest, bundle)
            self.assertEqual(dest.record.resolve("FIRST-A"), self.first)
            self.assertEqual(dest.record.resolve("SECOND-B"), self.second)
            self.assertEqual(dest.record.at(self.second, 2).data["code"], "SECOND")
            receipt = dest.record.get(_receipt_id(bundle["sha256"]))
            log = json.loads(receipt.data["text"]["content"])
            self.assertEqual(log["source_actor"], "Bob")
            self.assertEqual(log["source_reason"], "rename second")
            self.assertEqual(log["reviewer"], "reviewer")
            self.assertEqual(log["source_entry"], bundle["entry"])
            self.assertEqual(log["target_digest"], review.target_digest)
        with Journal(first_branch) as dest:
            self.assertTrue(self.apply(dest, bundle).already_applied)
            self.assertEqual(dest.record.head, 3)
            self.assertEqual(dest.record.resolve("SECOND-B"), self.second)

    def test_conflict_review_replacements_and_durable_keep_local(self):
        branch = self.fork("incoming")
        destination = self.fork("destination")
        with Journal(branch) as incoming:
            tx = incoming.record.transaction(actor="source", reason="change type and add edge")
            tx.revise_definition(self.typ, {**incoming.record.get(self.typ).data["ontology"], "closed": True})
            created = tx.create(code="NEW")
            edge = tx.relate(self.first, self.predicate, self.second)
            incoming.append(tx)
        with Journal(destination) as local:
            tx = local.record.transaction(actor="local", reason="independent type, code and withdrawal")
            tx.revise(self.typ, code="LOCAL-KIND")
            tx.create(code="NEW")
            tx.withdraw(self.second)
            local.append(tx)
        bundle = export_changeset(branch, 2)
        with Journal(destination) as local:
            review = review_changeset(local, bundle)
            self.assertEqual({(c.command, c.kind) for c in review.conflicts}, {
                (self.typ, "ontology-edit"), (created, "code-collision"),
                (edge, "withdrawn-reference"),
            })
            with self.assertRaisesRegex(JournalError, "explicit resolutions"):
                self.apply(local, bundle)
            self.assertEqual(local.record.head, 2)
            decisions = {
                self.typ: {"action": "keep-local", "reason": "Use the local contract"},
                edge: {"action": "keep-local", "reason": "Target is withdrawn"},
                created: {"action": "replace", "reason": "Choose an unused code",
                          "command": next(c for c in json.loads(bundle["entry"])["commands"] if c["id"] == created)},
            }
            decisions[created]["command"]["data"]["code"] = "NEW-INCOMING"
            self.apply(local, bundle, resolutions=decisions)
            self.assertEqual(local.record.resolve("NEW-INCOMING"), created)
            self.assertIsNone(local.record.get(edge))
            self.assertEqual(local.record.resolve("LOCAL-KIND"), self.typ)
        with Journal(destination) as local:
            receipt = local.record.get(_receipt_id(bundle["sha256"]))
            self.assertEqual(json.loads(receipt.data["text"]["content"])["resolutions"], decisions)

    def test_declined_creation_cannot_bind_to_colliding_local_identity(self):
        branch = self.fork("new-dependency")
        destination = self.fork("own-identity")
        with Journal(branch) as incoming:
            tx = incoming.record.transaction(actor="incoming", reason="new target and reference")
            created = tx.create(code="INCOMING")
            tx.relate(self.first, self.predicate, created)
            incoming.append(tx)
        with Journal(destination) as local:
            tx = local.record.transaction(actor="local", reason="same allocated identity")
            tx.create(code="LOCAL", object_id=created)
            local.append(tx)
            bundle = export_changeset(branch, 2)
            with self.assertRaisesRegex(JournalError, "omitted incoming creation"):
                self.apply(local, bundle, resolutions={
                    created: {"action": "keep-local", "reason": "Independent identity"},
                })
            self.assertEqual(local.record.head, 2)
            self.assertFalse(local.record.facts("asserted_relation"))

    def test_concurrent_append_invalidates_reviewed_lease(self):
        incoming_path = self.fork("parallel-source")
        local_path = self.fork("parallel-target")
        with Journal(incoming_path) as incoming:
            tx = incoming.record.transaction(actor="incoming", reason="same-object edit")
            tx.revise(self.first, code="FROM-SOURCE")
            tx.relate(self.second, self.predicate, self.first)
            incoming.append(tx)
        bundle = export_changeset(incoming_path, 2)
        with Journal(local_path) as stale, Journal(local_path) as writer:
            review = review_changeset(stale, bundle)
            self.assertFalse(review.conflicts)
            tx = writer.record.transaction(actor="writer", reason="conflicting edit")
            tx.revise(self.first, code="FROM-LOCAL")
            writer.append(tx)
            with self.assertRaises(StaleHead):
                self.apply(stale, bundle)
        with Journal(local_path) as fresh:
            self.assertEqual({c.kind for c in review_changeset(fresh, bundle).conflicts},
                             {"same-object", "changed-reference"})
            self.assertEqual(fresh.record.head, 2)

    def test_capture_rebase_conflict_and_checkpoint_roundtrip(self):
        branch = self.fork("capture")
        destination = self.fork("capture-destination")
        with Journal(branch) as incoming:
            tx = incoming.record.transaction(actor="Alice", reason="freeze original")
            capture = tx.capture(self.view)
            incoming.append(tx)
        bundle = export_changeset(branch, 2)
        with Journal(destination) as dest:
            self.apply(dest, bundle)
            tx = dest.record.transaction(actor="reviewer", reason="replace live text")
            tx.replace_range(self.composition, 0, 17, "current text")
            dest.append(tx)
            historical = dest.record._store.base_at(2)
            log = list(dest.record._store.db.execute("SELECT * FROM commits ORDER BY revision"))
            manifest = dest.record.capture_manifest(capture)
        portable = export_checkpoint(destination)
        output = self.root / "restored.db"
        materialize_checkpoint(portable, output, storage="interned")
        with RealizationRecord(output, storage="interned") as restored:
            self.assertEqual(restored._store.base_at(2), historical)
            self.assertEqual(list(restored._store.db.execute("SELECT * FROM commits ORDER BY revision")), log)
            self.assertEqual(restored.realize(capture).text, "captured original")
            self.assertEqual(restored.capture_manifest(capture), manifest)
            self.assertEqual(restored.freshness(capture), "stale")
            self.assertTrue(restored.search("original"))

        advanced = self.fork("advanced")
        with Journal(advanced) as local:
            tx = local.record.transaction(actor="local", reason="unrelated new object")
            tx.create()
            local.append(tx)
            self.assertIn("capture-base", {c.kind for c in review_changeset(local, bundle).conflicts})
            self.apply(local, bundle, resolutions={
                capture: {"action": "keep-local", "reason": "Capture requires its original base"},
            })
            self.assertIsNone(local.record.get(capture))
            self.assertIsNotNone(local.record.get(_receipt_id(bundle["sha256"])))

    def test_tampering_stale_head_and_veto_fail_closed(self):
        branch = self.fork("source")
        destination = self.fork("target")
        with Journal(branch) as incoming:
            tx = incoming.record.transaction(actor="source", reason="new fragment")
            fragment = tx.fragment("counterfeit rollback content")
            incoming.append(tx)
        bundle = export_changeset(branch, 2)
        bad = {**bundle, "entry": bundle["entry"] + "\n"}
        with Journal(destination) as local:
            with self.assertRaisesRegex(JournalError, "checksum"):
                review_changeset(local, bad)
            with self.assertRaisesRegex(JournalError, "share"):
                clean = {key: value for key, value in bundle.items() if key != "sha256"}
                review_changeset(local, _seal({**clean, "base_digest": "wrong"}))
            with self.assertRaises(StaleHead):
                apply_changeset(local, bundle, expected_head=0, expected_digest=None, actor="reviewer")
            def veto(candidate):
                if candidate.get(fragment):
                    raise InvalidMutation("policy veto")
            local.validate = veto
            with self.assertRaisesRegex(InvalidMutation, "policy veto"):
                self.apply(local, bundle)
            self.assertEqual(len(entries(destination)), 1)
            self.assertIsNone(local.record.get(fragment))
            self.assertFalse(local.record.search("counterfeit"))
        checkpoint = export_checkpoint(branch)
        changes = {key: value for key, value in checkpoint.items() if key != "sha256"}
        changes["entries"] = [changes["entries"][0] + "\n", changes["entries"][1]]
        with self.assertRaisesRegex(JournalError, "parent"):
            materialize_checkpoint(_seal(changes), self.root / "bad.db")
        self.assertFalse((self.root / "bad.db").exists())

    def test_same_transaction_identity_with_changed_content_is_rejected(self):
        # #86/#87: a UUID is not proof of content integrity.
        branch = self.fork("identity")
        with Journal(branch) as journal:
            tx = journal.record.transaction(actor="author", reason="original")
            tx.create(code="ORIGINAL")
            journal.append(tx)
            bundle = export_changeset(branch, 2)
            self.assertTrue(review_changeset(journal, bundle).already_applied)
            data = json.loads(bundle["entry"])
            data["reason"] = "counterfeit"
            forged = _seal({**{k: v for k, v in bundle.items() if k != "sha256"},
                            "entry": _bytes(data).decode("ascii")})
            with self.assertRaisesRegex(JournalError, "conflicting transaction identity"):
                review_changeset(journal, forged)
            self.assertEqual(journal.record.head, 2)
