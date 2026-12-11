import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate import Placement, Segment, StaleHead
from luria_substrate.documentation import document_ids, inspect, review_document
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.publication import publish_text
from luria_substrate.publish_record import publish

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


class DocumentationTests(unittest.TestCase):
    def test_native_review_and_cross_format_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            directory = tmp / "transactions"
            shutil.copytree(ROOT, directory)
            with Journal(directory, validate=check) as j:
                r = j.record
                oid = resolve(r, "DOC-ROADMAP")
                original = inspect(r, oid)
                self.assertEqual(original.status, "fresh")
                self.assertIn(oid, document_ids(r))
                # Unrelated edit does not affect review freshness.
                tx = r.transaction(actor="test", reason="unrelated note")
                tx.fragment("unrelated")
                j.append(tx)
                self.assertEqual(inspect(r, oid).status, "fresh")
                # Metadata-only decision revision must invalidate unchanged prose.
                dep = original.dependencies[1]["id"]
                tx = r.transaction(actor="test", reason="revise premise without changing text")
                tx.revise(dep, properties={**r.get(dep).data["properties"],
                    resolve(r, "promotion-condition"): "Test-only revised review condition"})
                j.append(tx)
                stale = inspect(r, oid)
                self.assertEqual(stale.status, "stale")
                self.assertEqual(stale.text, original.text)
                self.assertIn(dep, {d["id"] for d in stale.changes})
                self.assertEqual(stale.baseline, original.baseline)
                self.assertEqual(r.freshness(original.baseline), "stale")
                head = r.head
            publish(directory, tmp / "site")
            publish_text(directory, tmp / "text")
            filename = f"document-{oid}.md"
            self.assertEqual((tmp / "site" / filename).read_bytes(), (tmp / "text" / filename).read_bytes())
            self.assertIn("Review status: stale", (tmp / "site" / filename).read_text())
            self.assertIn("Review status: stale", (tmp / "site" / "context.txt").read_text())
            detail = (tmp / "site" / f"document-{oid}.html").read_text()
            self.assertIn("Review status: stale", detail)
            self.assertIn(f"entry-{dep}.html#revision-", detail)
            self.assertIn(f"document-{oid}.html", (tmp / "site" / "review.html").read_text())
            self.assertIn(f"document-{oid}.html", (tmp / "site" / f"entry-{dep}.html").read_text())
            m = json.loads((tmp / "site" / "manifest.json").read_text())
            self.assertEqual(next(d for d in m["documents"] if d["id"] == oid)["status"], "stale")
            for name, meta in m["outputs"].items():
                self.assertEqual(meta["sha256"], hashlib.sha256((tmp / "site" / name).read_bytes()).hexdigest())
            with Journal(directory, validate=check) as j:
                r = j.record
                self.assertEqual(inspect(r, oid).status, "stale")
                with self.assertRaises(StaleHead):
                    review_document(j, oid, actor="test", reason="stale lease", expected_head=head-1)
                review_document(j, oid, actor="test reviewer", reason="review unchanged prose", expected_head=head)
                fresh = inspect(r, oid)
                self.assertEqual(fresh.status, "fresh")
                self.assertEqual(fresh.revision, original.revision)
                self.assertNotEqual(fresh.baseline, original.baseline)
                self.assertEqual(r.freshness(original.baseline), "stale")
                # Changing membership is a semantic change even with unchanged prose.
                v = r.get(fresh.review_view)
                tx = r.transaction(actor="test", reason="remove a reliance")
                tx.revise_view(v.id, [Segment(*x) for x in v.data["realization"]["segments"][:-1]])
                j.append(tx)
                self.assertEqual(inspect(r, oid).status, "stale")
                self.assertIsNone(next(d["after"] for d in inspect(r, oid).changes if d["id"] == original.dependencies[-1]["id"]))
                # Authored document edit is independently stale.
                review_document(j, oid, actor="test", reason="review new reliance", expected_head=r.head)
                tx = r.transaction(actor="test", reason="edit documentation")
                tx.replace_range(oid, 0, 0, "Editorial note.\n")
                j.append(tx)
                self.assertEqual(inspect(r, oid).status, "stale")

    def test_retired_premise_blocks_review_and_preserves_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "transactions"
            shutil.copytree(ROOT, directory)
            with Journal(directory, validate=check) as j:
                r = j.record
                oid = resolve(r, "DOC-ROADMAP")
                d = inspect(r, oid)
                tx = r.transaction(actor="test", reason="add fixture premise")
                f = tx.fragment("fixture premise")
                premise = tx.composition([Placement.slice(f, 0, 15)], standing=resolve(r, "Active"))
                replacement = tx.composition([Placement.slice(f, 0, 15)])
                segments = [Segment(*row) for row in r.get(d.review_view).data["realization"]["segments"]]
                tx.revise_view(d.review_view, segments + [Segment.follow(premise)])
                j.append(tx)
                review_document(j, oid, actor="test", reason="review added premise", expected_head=r.head)
                tx = r.transaction(actor="test", reason="change only premise standing")
                tx.revise(premise, standing=resolve(r, "Proposed"))
                j.append(tx)
                self.assertEqual(inspect(r, oid).status, "stale")
                self.assertEqual(inspect(r, oid).text, d.text)
                review_document(j, oid, actor="test", reason="review changed standing", expected_head=r.head)
                tx = r.transaction(actor="test", reason="withdraw fixture premise")
                tx.withdraw(premise)
                j.append(tx)
                self.assertEqual(inspect(r, oid).status, "blocked")
                self.assertEqual(inspect(r, oid).text, d.text)
                from luria_substrate.journal import JournalError
                with self.assertRaises(JournalError):
                    review_document(j, oid, actor="test", reason="blocked", expected_head=r.head)
                tx = r.transaction(actor="test", reason="restore fixture premise")
                tx.restore(premise)
                j.append(tx)
                self.assertEqual(inspect(r, oid).status, "stale")
                review_document(j, oid, actor="test", reason="review restored premise", expected_head=r.head)
                tx = r.transaction(actor="test", reason="supersede fixture premise")
                tx.supersede(premise, [replacement])
                j.append(tx)
                self.assertEqual(inspect(r, oid).status, "blocked")
