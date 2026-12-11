"""Independent config and exact presentation provenance tests."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate import Segment, Placement
from luria_substrate.journal import Journal
from luria_substrate.publication import publish as deliver, verify_bundle
from luria_substrate.publication_profiles import install, select, VIEW_RENDERERS
from luria_substrate.publication_templates import Presentation
from project.publication import publish, DEFAULT_CONFIG
from luria_substrate.project_record import check, resolve

ROOT = DEFAULT_CONFIG.parent / "record" / "transactions"


class PresentationConfigTests(unittest.TestCase):
    def test_independent_project_no_local_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = root / "journal"
            journal.mkdir()
            with Journal(journal) as j:
                r = j.record
                tx = r.transaction(actor="garden editor", reason="create independent publication")
                typ, field = install(tx)
                fragment = tx.fragment("Lavender <script>alert(1)</script>\n")
                view = tx.view([Segment.follow(fragment)])
                oid = tx.create("entity", code="PUB-GARDEN", type_id=typ,
                    properties={field: {"version": 2, "scope": "views", "purpose": "Garden notes",
                        "sections": [{"title": "Planting", "view": view}],
                        "renderers": list(VIEW_RENDERERS), "defaults": list(VIEW_RENDERERS)}})
                j.append(tx)
                self.assertIsNone(r.resolve("WORKING-CONTEXT"))
                before = select(r, oid).metadata["selection_digest"]
            (root/"first.html").write_text("<h1>$title</h1><pre>$text</pre>")
            (root/"second.html").write_text("<article>$text</article>")
            mapping = {"version":1, "templates":{"garden":"first.html"},
                       "publications":{"PUB-GARDEN":{"role":"garden", "text":"plants.md", "html":"plants.html"}}}
            first = Presentation(mapping, root=root)
            second = Presentation(mapping, root=root, overrides=["garden=second.html"])
            # The caller's config and file changes cannot mutate a snapshot.
            mapping["templates"]["garden"] = "second.html"
            (root/"first.html").write_text("Changed on disk: $text")
            for dest,p in ((root/"a",first),(root/"b",second),(root/"c",first)):
                deliver(journal,"PUB-GARDEN",destination=dest,presentation=p)
            a,b,c = (verify_bundle(root/x) for x in ("a","b","c"))
            self.assertEqual(a,c)
            self.assertEqual(a["profile"]["selection_digest"],before)
            self.assertEqual(b["profile"],a["profile"])
            self.assertNotEqual(a["presentation"]["digest"],b["presentation"]["digest"])
            self.assertEqual(set(a["outputs"]),{"plants.md","plants.html"})
            self.assertEqual(a["outputs"]["plants.md"],b["outputs"]["plants.md"])
            self.assertNotEqual(a["outputs"]["plants.html"],b["outputs"]["plants.html"])
            html=(root/"a"/"plants.html").read_text()
            self.assertIn("<h1>PUB-GARDEN</h1>",html)
            self.assertIn("&lt;script&gt;",html)
            self.assertNotIn("<script>",html)
            self.assertEqual(deliver(journal,"PUB-GARDEN",formats=["html"],stdout=True,presentation=first),html)
            with self.assertRaisesRegex(ValueError,"explicit presentation"):
                deliver(journal,"PUB-GARDEN",destination=root/"missing")
            self.assertFalse((root/"missing").exists())

    def test_configured_page_is_data_not_special_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            journal=root/"record"
            shutil.copytree(ROOT,journal)
            with Journal(journal,validate=check) as j:
                r=j.record
                field=resolve(r,"publication-definition")
                tx=r.transaction(actor="test",reason="configure unrelated native view")
                f=tx.fragment("Review fixture <b>escaped</b>\n")
                view=tx.view([Segment.follow(f)])
                tx.create("entity",code="PUB-FIXTURE",type_id=resolve(r,"PUBLICATION-SPECIFICATION"),
                    properties={field:{"version":2,"scope":"views","purpose":"Fixture",
                        "sections":[{"title":"Material","view":view}],
                        "renderers":list(VIEW_RENDERERS),"defaults":list(VIEW_RENDERERS)}})
                j.append(tx)
            config=Presentation.load(DEFAULT_CONFIG).config
            config["site"]["pages"]=[{"publication":"PUB-FIXTURE","role":"fixture","title":"Fixture",
                "output":"unrelated.html","markdown":"unrelated.md","navigation":"Fixture"}]
            shutil.copytree(DEFAULT_CONFIG.parent/"templates",root/"templates")
            (root/"templates"/"fixture.html").write_text("<h1>$title</h1>$text")
            config["templates"]["fixture"]="templates/fixture.html"
            p=Presentation(config,root=root)
            publish(journal,"PUB-RECORD",formats=["html"],destination=root/"site",presentation=p)
            site=root/"site"
            m=verify_bundle(site)
            self.assertNotIn("style-guide.html",m["outputs"])
            self.assertNotIn("style-guide.md",m["outputs"])
            self.assertNotIn('href="style-guide.html"',(site/"index.html").read_text())
            self.assertIn('href="unrelated.html"',(site/"index.html").read_text())
            self.assertIn("Review fixture &lt;b&gt;escaped&lt;/b&gt;",(site/"unrelated.html").read_text())
            self.assertEqual(set(m["configured_views"]),{"unrelated.html"})
            # Existing native guide remains in the same record, independently publishable.
            self.assertIn("magic numbers",publish(journal,"PUB-STYLE-GUIDE",stdout=True,presentation=p))
            config["site"]["pages"][0]["output"]="index.html"
            with self.assertRaisesRegex(ValueError,"conflicting publication output"):
                publish(journal,"PUB-RECORD",formats=["html"],destination=root/"bad",
                        presentation=Presentation(config,root=root))
            self.assertFalse((root/"bad").exists())

    def test_config_rejects_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"t.html").write_text("$text")
            (root/"config.toml").write_text('version=1\n[templates]\nstandalone="t.html"\n')
            snapshot=Presentation.load(root/"config.toml")
            self.assertEqual(snapshot.render("standalone",text="<b>"),"&lt;b&gt;")
            with self.assertRaises(KeyError):
                snapshot.render("standalone")
            with self.assertRaisesRegex(ValueError,"unmapped template"):
                snapshot.render("unknown")
            for overrides in (["unknown=t.html"],["standalone=t.html","standalone=t.html"],
                              ["standalone=../outside.html"],["standalone=/etc/passwd"],
                              ["standalone=missing.html"]):
                with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                    Presentation.load(root/"config.toml",overrides=overrides)
            for binding in ({"role":"missing"}, {"html":"../escape.html"}, {"html":"manifest.json"},
                            {"html":"same","text":"same"}, {"arbitrary":"value"}):
                with self.subTest(binding=binding), self.assertRaises(ValueError):
                    Presentation({"version":1,"templates":{"standalone":"t.html"},
                                  "publications":{"PUB":binding}},root=root)
