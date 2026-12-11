import shutil
import tempfile
from pathlib import Path
import unittest

from luria_substrate import Placement, Selection
from luria_substrate.journal import Journal, JournalError
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect, review_document
from luria_substrate.justification import inspect as justification
from luria_substrate.publication import verify_bundle
from project.publication import publish

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"
SENTENCE = "Substrate uses native maintained views rather than Jinja as the semantic selection mechanism."


class SpanJustificationTests(unittest.TestCase):
    def test_exact_quote_links_and_publication(self):
        with tempfile.TemporaryDirectory() as tmp, Journal(ROOT, validate=check) as j:
            r = j.record
            oid = resolve(r, "DOC-STYLE-GUIDE")
            info = inspect(r, oid)
            self.assertEqual(info.status, "fresh")
            a, = info.justifications
            self.assertEqual(a["quote"], [SENTENCE])
            self.assertEqual(a["status"], "current")
            self.assertEqual({p["code"] for p in a["premises"]}, {"DP-002", "ADR-006"})
            self.assertEqual({p[2] for p in r.lookup("outgoing", (a["id"], resolve(r, "justified-by")))},
                             {p["id"] for p in a["premises"]})
            self.assertEqual(r.read_selection(Selection(*a["anchor"])), (SENTENCE,))
            dest = Path(tmp) / "site"
            publish(ROOT, "PUB-RECORD", formats=["html"], destination=dest)
            m = verify_bundle(dest)
            md = (dest / f"document-{oid}.md").read_text()
            html = (dest / f"document-{oid}.html").read_text()
            self.assertIn(SENTENCE, md)
            self.assertIn("<blockquote>" + SENTENCE + "</blockquote>", html)
            for p in a["premises"]:
                self.assertIn(f"entry-{p['id']}.html#revision-{p['revision']}", html)
            self.assertEqual(next(d for d in m["documents"] if d["id"] == oid)["justifications"][0], a)
            self.assertIn(f"document-{oid}.html", (dest / "style-guide.html").read_text())

    def test_independent_anchor_and_premise_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "record"
            shutil.copytree(ROOT, root)
            with Journal(root, validate=check) as j:
                r = j.record
                oid = resolve(r, "DOC-STYLE-GUIDE")
                original, = inspect(r, oid).justifications
                a = original["id"]
                dep = resolve(r, "ADR-006")
                tx = r.transaction(actor="test", reason="revise only premise metadata")
                tx.revise(dep, properties={**r.get(dep).data["properties"],
                    resolve(r, "promotion-condition"): "fixture review condition"})
                j.append(tx)
                self.assertEqual(justification(r,a)["anchor_status"], "current")
                self.assertEqual(justification(r,a)["status"], "stale")
                self.assertEqual(justification(r,a)["quote"], [SENTENCE])
                self.assertEqual(inspect(r,oid).status, "stale")
                with self.assertRaisesRegex(JournalError, "span justifications"):
                    review_document(j,oid,actor="test",reason="premature",expected_head=r.head)
                tx = r.transaction(actor="test",reason="insert before retained body")
                tx.replace_range(oid,0,0,"Intro.\n")
                j.append(tx)
                assessment = r.annotation_review(a)
                self.assertEqual(assessment.status,"stale-mappable")
                tx = r.transaction(actor="test",reason="review anchor only")
                tx.review_annotation(assessment)
                j.append(tx)
                self.assertEqual(justification(r,a)["anchor_status"],"current")
                self.assertEqual(justification(r,a)["status"],"stale")
                self.assertEqual(justification(r,a)["premises"], [
                    {**p, "current_revision":r.get(p["id"]).number,
                     "status":"current" if p["revision"]==r.get(p["id"]).number else "stale"}
                    for p in original["premises"]])
                payload = r.get(a).data["text"]
                tx = r.transaction(actor="test",reason="review premise revisions explicitly")
                tx.revise_annotation(a,Selection(*payload["selection"]),payload["layer"],
                    {**payload["value"],"premises":[[p["id"],r.get(p["id"]).number] for p in original["premises"]]})
                j.append(tx)
                self.assertEqual(justification(r,a)["status"],"current")
                review_document(j,oid,actor="test",reason="review full document",expected_head=r.head)
                self.assertEqual(inspect(r,oid).status,"fresh")
                self.assertEqual(r.read_selection(Selection(*original["anchor"])),(SENTENCE,))
                self.assertEqual(r.revision(a,1).data["text"]["value"]["premises"],
                                 [[p["id"],p["revision"]] for p in original["premises"]])
                payload = r.get(a).data["text"]
                tx = r.transaction(actor="test",reason="counterfeit unmatched premise")
                tx.revise_annotation(a,Selection(*payload["selection"]),payload["layer"],
                    {**payload["value"],"premises":payload["value"]["premises"][:1]})
                with self.assertRaisesRegex(JournalError,"graph edges"):
                    j.append(tx)
