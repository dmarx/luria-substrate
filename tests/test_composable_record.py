import json
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate import Segment
from luria_substrate.documentation import inspect, inspect_all, review_document
from luria_substrate.journal import Journal, JournalError
from luria_substrate.project_record import check, resolve
from luria_substrate.publish_record import publish

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


class ComposableDocumentationTests(unittest.TestCase):
    def test_shared_passage_review_propagation_and_navigation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            directory = tmp / "transactions"
            shutil.copytree(ROOT, directory)
            with Journal(directory, validate=check) as j:
                r = j.record
                passage, req, handoff = (resolve(r, c) for c in ("PASS-AUTHORITY", "DOC-REQUIREMENTS", "DOC-HANDOFF"))
                original = inspect_all(r)
                for oid in (passage, req, handoff):
                    self.assertEqual(original[oid].status, "fresh")
                body = original[passage].text
                for oid in (req, handoff):
                    self.assertIn(body, original[oid].text)
                    self.assertIn(passage, {c["id"] for c in original[oid].children})
                # Native source maps identify the shared material, distinct occurrences.
                a, b = (original[x].publication_manifest["manifest"]["sources"] for x in (req, handoff))
                pa = [x for x in a if x["material"] == passage]
                pb = [x for x in b if x["material"] == passage]
                self.assertTrue(pa and pb)
                self.assertEqual([x["fragment"] for x in pa], [x["fragment"] for x in pb])
                self.assertNotEqual([x["path"] for x in pa], [x["path"] for x in pb])
                # Same authored bytes; premise revision is enough.
                dep = resolve(r, "ADR-001")
                tx = r.transaction(actor="test", reason="metadata-only change")
                tx.revise(dep, properties={**r.get(dep).data["properties"],
                    resolve(r, "promotion-condition"): "fixture review note"})
                j.append(tx)
                changed = inspect_all(r)
                for oid in (passage, req, handoff):
                    self.assertEqual(changed[oid].status, "stale")
                    self.assertEqual(changed[oid].text, original[oid].text)
                    self.assertIn(dep, {x["id"] for x in changed[oid].changes})
                self.assertEqual(r.freshness(original[req].baseline), "stale")
                with self.assertRaisesRegex(JournalError, "included passages"):
                    review_document(j, req, actor="test", reason="premature", expected_head=r.head)
                review_document(j, passage, actor="test", reason="review passage", expected_head=r.head)
                self.assertEqual(inspect(r, passage).status, "fresh")
                self.assertEqual(inspect(r, req).status, "stale")
                review_document(j, req, actor="test", reason="review requirements", expected_head=r.head)
                self.assertEqual(inspect(r, req).status, "fresh")
                self.assertEqual(inspect(r, handoff).status, "stale")
                self.assertEqual(r.realize(original[passage].baseline).text, r.realize(original[passage].baseline).text)
                # A new passage revision propagates actual material, not an
                # automatically approved interpretation.
                tx = r.transaction(actor="test", reason="edit shared passage")
                tx.replace_range(passage, 0, 0, "New explanation.\n")
                j.append(tx)
                for oid in (req, handoff):
                    self.assertIn("New explanation.", inspect(r, oid).text)
                    self.assertEqual(inspect(r, oid).status, "stale")
                # No review-view bypass by omitting the child's reliance view.
                spec = r.get(original[req].review_view)
                child_review = original[passage].review_view
                tx = r.transaction(actor="test", reason="attempt untracked inclusion")
                tx.revise_view(spec.id, [Segment(*s) for s in spec.data["realization"]["segments"] if s[1] != child_review])
                with self.assertRaisesRegex(JournalError, "included passage"):
                    j.append(tx)
            publish(directory, tmp / "site")
            m = json.loads((tmp / "site" / "manifest.json").read_text())
            self.assertEqual(next(x for x in m["documents"] if x["id"] == req)["status"], "stale")
            page = (tmp / "site" / f"document-{passage}.html").read_text()
            self.assertIn(f"document-{req}.html", page)
            self.assertIn(f"document-{handoff}.html", page)
            self.assertIn(f"document-{req}.html", (tmp / "site" / f"entry-{dep}.html").read_text())
            with Journal(directory, validate=check) as j:
                self.assertEqual(inspect(j.record, req).status, "stale")
