import shutil
import tempfile
from pathlib import Path
import unittest

from luria_substrate import Segment
from luria_substrate.journal import Journal, JournalError
from luria_substrate.project_record import check, resolve
from luria_substrate.publication import verify_bundle
from project.publication import publish
from project.style_guide import selection, FIELD, CODE

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


class StyleGuideTests(unittest.TestCase):
    def test_native_guide_and_site_agree(self):
        with tempfile.TemporaryDirectory() as tmp, Journal(ROOT, validate=check) as j:
            r = j.record
            s = selection(r)
            active, proposed = s.metadata["sections"]
            self.assertIn("DP-012", {m["code"] for m in active["members"]})
            self.assertIn("GL-004", {m["code"] for m in active["members"]})
            self.assertNotIn("GL-006", {m["code"] for m in proposed["members"]})
            self.assertIn("GL-006", {m["code"] for m in active["members"]})
            # Owner adopted the coverage audit (#69). Publish the existing
            # contributor guidelines and new rules without copying their prose
            # or confusing an implemented practice with policy adoption.
            expectations = {
                "GL-014": ("DP-013", "DP-004", "GL-002", "GL-013"),
                "GL-015": ("DP-003", "DP-005", "DP-008", "DP-013"),
                "GL-010": ("DP-009", "DP-010", "DP-013"),
                "GL-011": ("DP-002", "DP-003", "DP-005", "DP-012"),
                "GL-012": ("DP-007", "DP-011", "DP-013", "ADR-005", "ADR-006"),
            }
            # The incoming audit classified its twelve guidelines, not the
            # three independently adopted local guidelines from #84. Active
            # standing and style-guide classification are distinct.
            guidelines = {f"GL-{i:03}" for i in (*range(1, 7), *range(10, 16))}
            for code in guidelines | {"GL-007", "GL-008", "GL-009"}:
                self.assertEqual(r.get(resolve(r, code)).data["standing"],
                                 resolve(r, "Active"), code)
            active_codes = {m["code"] for m in active["members"]}
            proposed_codes = {m["code"] for m in proposed["members"]}
            self.assertFalse(guidelines - active_codes, guidelines - active_codes)
            self.assertFalse(guidelines & proposed_codes)
            self.assertIn("DP-013", active_codes)
            # Actual graph relations are required: a mention of a DP in
            # the rendered text is not a native assertion of reliance.
            pred = resolve(r, "depends-on")
            for code, premises in expectations.items():
                oid = resolve(r, code)
                for premise in premises:
                    self.assertIn((oid, pred, resolve(r, premise)),
                                  r.lookup("outgoing", (oid, pred)))
            self.assertIn("magic numbers", s.text)
            self.assertEqual(publish(ROOT, CODE, stdout=True), s.text)
            dest = Path(tmp) / "site"
            publish(ROOT, "PUB-RECORD", formats=["html"], destination=dest)
            m = verify_bundle(dest)
            self.assertEqual((dest / "style-guide.md").read_text(), s.text)
            self.assertEqual(m["configured_views"]["style-guide.html"]["selection_digest"], s.metadata["selection_digest"])
            html = (dest / "style-guide.html").read_text()
            self.assertIn("entry-" + resolve(r, "GL-006") + ".html", html)
            for code in guidelines | {"DP-013"}:
                self.assertIn("entry-" + resolve(r, code) + ".html", html)
            self.assertIn("Proposed rules", html)
            self.assertIn('href="style-guide.html"', (dest / "index.html").read_text())
            bundle = Path(tmp) / "view"
            publish(ROOT, CODE, destination=bundle)
            self.assertEqual((bundle / "view.md").read_text(), s.text)
            self.assertEqual(verify_bundle(bundle)["profile"]["selection_digest"], s.metadata["selection_digest"])

    def test_tag_promotion_edit_and_counterfeit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "record"
            shutil.copytree(ROOT, root)
            with Journal(root, validate=check) as j:
                r = j.record
                oid = resolve(r, "GL-006")
                tx = r.transaction(actor="test", reason="simulate provisional rule before owner promotion")
                tx.revise(oid, standing=resolve(r, "Proposed"))
                j.append(tx)
                before = selection(r)
                tx = r.transaction(actor="test", reason="simulate owner promotion")
                tx.revise(oid, standing=resolve(r, "Active"))
                j.append(tx)
                after = selection(r)
                self.assertIn("GL-006", {m["code"] for m in after.metadata["sections"][0]["members"]})
                self.assertNotIn("GL-006", {m["code"] for m in after.metadata["sections"][1]["members"]})
                self.assertNotEqual(before.metadata["selection_digest"], after.metadata["selection_digest"])
                tx = r.transaction(actor="test", reason="edit rule")
                tx.replace_range(oid, len(r.realize(oid).text), len(r.realize(oid).text), "Style fixture edit.\n")
                j.append(tx)
                self.assertIn("Style fixture edit.", selection(r).text)
                tx = r.transaction(actor="test", reason="untag rule")
                props = dict(r.get(oid).data["properties"])
                props.pop(resolve(r, FIELD))
                tx.revise(oid, properties=props)
                j.append(tx)
                self.assertNotIn("GL-006", {m["code"] for m in selection(r).metadata["sections"][0]["members"]})
                tx = r.transaction(actor="test", reason="counterfeit manual inclusion")
                tx.revise_view(after.metadata["sections"][0]["view"], [Segment.follow(oid)])
                with self.assertRaisesRegex(JournalError, "style guide membership"):
                    j.append(tx)
