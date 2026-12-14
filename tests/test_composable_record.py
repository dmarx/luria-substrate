import json
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate import Placement, Segment
from luria_substrate.documentation import inspect, inspect_all, review_document
from luria_substrate.journal import Journal, JournalError
from luria_substrate.project_record import check, resolve
from project.publication import publish_site as publish

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


class ComposableDocumentationTests(unittest.TestCase):
    def test_shared_passage_review_propagation_and_navigation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            directory = tmp / "transactions"
            # The test requires a known reviewed starting state. Later real
            # observations may legitimately stale the handoff; never acknowledge
            # those changes just to make this synthetic propagation test green.
            # Head 127 is the verified pre-pilot fixture, with fresh baselines.
            directory.mkdir()
            for path in sorted(ROOT.glob("*.json"))[:127]:
                shutil.copy2(path, directory / path.name)
            with Journal(directory, validate=check) as j:
                r = j.record
                self.assertEqual(r.head, 127)
                passage, req, handoff = (resolve(r, c) for c in ("PASS-AUTHORITY", "DOC-REQUIREMENTS", "DOC-HANDOFF"))
                original = inspect_all(r)
                for oid in (passage, req, handoff):
                    self.assertEqual(original[oid].status, "fresh")
                body = original[passage].text
                frozen_text = r.realize(original[passage].baseline).text
                frozen_manifest = r.capture_manifest(original[passage].baseline)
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
                self.assertEqual(r.realize(original[passage].baseline).text, frozen_text)
                self.assertEqual(r.capture_manifest(original[passage].baseline), frozen_manifest)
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

    def test_live_evidence_query_and_pinned_passage(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "transactions"
            shutil.copytree(ROOT, directory)
            with Journal(directory, validate=check) as j:
                r = j.record
                handoff, req, passage = (resolve(r, c) for c in ("DOC-HANDOFF", "DOC-REQUIREMENTS", "PASS-AUTHORITY"))
                old = inspect_all(r)
                tx = r.transaction(actor="test", reason="new active observation")
                text = "\n## Fixture evidence\n\nA new observation changes the handoff query.\n"
                f = tx.fragment(text)
                obs = tx.composition([Placement.slice(f, 0, len(text))],
                                     code="OBS-FIXTURE", type_id=resolve(r, "OBSERVATION"),
                                     standing=resolve(r, "Active"))
                j.append(tx)
                now = inspect_all(r)
                self.assertIn(text, now[handoff].text)
                self.assertEqual(now[handoff].status, "stale")
                self.assertEqual(now[req].status, "fresh")
                self.assertIn(obs, {x["id"] for x in now[handoff].changes})
                self.assertEqual(r.freshness(old[handoff].baseline), "stale")
                # Replace one live inclusion with a pinned body. Review must
                # remove the corresponding child reliance; pinned text is not
                # a new live interpretation of that passage.
                pub = r.get(old[req].publication_view)
                rv = r.get(old[req].review_view)
                tx = r.transaction(actor="test", reason="pin historical passage citation")
                segments = [Segment(*x) if x[1] != old[passage].publication_view
                            else Segment.pin(passage, r.get(passage).number)
                            for x in pub.data["realization"]["segments"]]
                tx.revise_view(pub.id, segments)
                tx.revise_view(rv.id, [Segment(*x) for x in rv.data["realization"]["segments"]
                                       if x[1] != old[passage].review_view])
                j.append(tx)
                review_document(j, req, actor="test", reason="review pinned citation", expected_head=r.head)
                pinned = inspect(r, req)
                tx = r.transaction(actor="test", reason="edit live passage")
                tx.replace_range(passage, 0, 0, "Edited live material.\n")
                j.append(tx)
                self.assertEqual(inspect(r, req).text, pinned.text)
                self.assertEqual(inspect(r, req).status, "fresh")
                self.assertEqual(inspect(r, passage).status, "stale")
                self.assertIn("Edited live material.", inspect(r, handoff).text)
