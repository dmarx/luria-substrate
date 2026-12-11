import json
from pathlib import Path
import tempfile
import unittest

from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from project.publication import publish_site as publish, DEFAULT_CONFIG
from project.site import prose, safe_url
from luria_substrate.publication_templates import HTML, join_html, Presentation

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


class PublicationTests(unittest.TestCase):
    def test_actual_record_deterministic_read_only_and_complete(self):
        before = {p.name: p.read_bytes() for p in ROOT.glob("*.json")}
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            publish(ROOT, a)
            publish(ROOT, b)
            self.assertEqual({p.name: p.read_bytes() for p in a.iterdir()},
                             {p.name: p.read_bytes() for p in b.iterdir()})
            manifest = json.loads((a / "manifest.json").read_text())
            with Journal(ROOT, validate=check) as j:
                self.assertEqual(manifest["head"], j.record.head)
                self.assertEqual(manifest["journal_digest"], j.digest)
                for key, code, page in (("working", "WORKING-CONTEXT", "governing.html"),
                                        ("review", "OPEN-PROPOSALS", "review.html")):
                    preview = j.record.preview(resolve(j.record, code))
                    expected = {oid for q in preview.manifest["queries"].values() for oid in q["members"]}
                    self.assertEqual(set(manifest[key]), expected)
                    html = (a / page).read_text()
                    for oid in manifest["entries"]:
                        self.assertEqual(manifest["entries"][oid] in html, oid in expected)
                for oid, name in manifest["entries"].items():
                    html = (a / name).read_text()
                    self.assertIn(j.digest, html)
                    for rev in j.record.history(oid):
                        self.assertIn(f'id="revision-{rev.number}"', html)
            with self.assertRaises(FileExistsError):
                publish(ROOT, a)
        self.assertEqual(before, {p.name: p.read_bytes() for p in ROOT.glob("*.json")})

    def test_markup_is_data(self):
        html = prose('<script>alert(1)</script>\n\n[bad](javascript:alert(1))\n\n[good](https://example.com)')
        self.assertNotIn("<script>", html)
        self.assertNotIn('href="javascript:', html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn('href="https://example.com"', html)
        self.assertIsNone(safe_url("javascript:alert(1)"))
        self.assertIsNone(safe_url("https://user:password@example.com"))

    def test_template_escaping_and_strict_composition(self):
        render = Presentation.load(DEFAULT_CONFIG).render
        html = render("link", href='https://example.com/?x=" onclick="evil', label="<script>")
        self.assertIsInstance(html, HTML)
        self.assertIn("&quot;", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn('<script>', html)
        self.assertNotIn('" onclick="evil', html)
        self.assertIn(str(html), render("list-item", item=html))
        self.assertIn("&lt;b&gt;", render("list-item", item="<b>"))
        with self.assertRaises(KeyError):
            render("link", label="missing href")
        with self.assertRaises(TypeError):
            join_html(["<script>"])
