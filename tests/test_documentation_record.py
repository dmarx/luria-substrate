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
                tx.revise(dep, properties=r.get(dep).data["properties"])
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
            self.assertIn("Review status: stale", (tmp / "site" / f"document-{oid}.html").read_text())
            m = json.loads((tmp / "site" / "manifest.json").read_text())
            self.assertEqual(m["documents"][0]["status"], "stale")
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
