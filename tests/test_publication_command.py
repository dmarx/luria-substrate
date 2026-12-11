import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from luria_substrate.project_record import main
from luria_substrate.publication import verify_bundle
from project.publication import publish

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


class PublicationCommandTests(unittest.TestCase):
    def invoke(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            main(["--journal", str(ROOT), *args])
        return stream.getvalue()

    def test_one_selection_many_destinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "bundle"
            text = self.invoke("publish", "PUB-CONTRIBUTOR", "--stdout")
            html = self.invoke("publish", "PUB-CONTRIBUTOR", "--format", "html", "--stdout")
            self.invoke("publish", "PUB-CONTRIBUTOR", "--output", str(dest))
            self.assertEqual(text, (dest / "context.txt").read_text())
            self.assertEqual(html, (dest / "index.html").read_text())
            self.assertEqual(verify_bundle(dest)["publication"]["formats"], ["text", "html"])
            only = Path(tmp) / "only"
            self.invoke("publish", "PUB-CONTRIBUTOR", "--format", "html", "--output", str(only))
            self.assertEqual(set(verify_bundle(only)["outputs"]), {"index.html"})
            self.assertIn("PUB-RECORD", self.invoke("publications"))
            self.assertIn("PUB-CONTRIBUTOR", self.invoke("publications"))

    def test_whole_record_site_and_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "site"
            self.invoke("publish", "PUB-RECORD", "--format", "html", "--output", str(dest))
            self.assertEqual(self.invoke("publish", "PUB-RECORD", "--stdout"),
                             (dest/"context.txt").read_text())
            m = verify_bundle(dest)
            self.assertIn("index.html", m["outputs"])
            self.assertEqual(m["profile"]["definition"]["scope"], "record")
            self.assertEqual(m["publication"]["renderers"], ["project-html-v3"])

    def test_invalid_combinations_and_removed_commands(self):
        for args in (["context"], ["export-text", "out"], ["export-columnar", "out"],
                     ["publish", "PUB-RECORD"], ["publish", "PUB-RECORD", "--format", "html", "--stdout"],
                     ["publish", "PUB-CONTRIBUTOR", "--format", "arrow", "--stdout"],
                     ["publish", "PUB-CONTRIBUTOR", "--format", "text", "--format", "text", "--stdout"]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.invoke(*args)

    def test_whole_record_selection_not_special_code(self):
        import shutil
        from luria_substrate.journal import Journal
        from luria_substrate.project_record import check, resolve
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "record"
            shutil.copytree(ROOT, root)
            with Journal(root, validate=check) as j:
                r = j.record
                oid = resolve(r, "PUB-RECORD")
                tx = r.transaction(actor="test", reason="rename native record publication")
                tx.revise(oid, code="PUB-RENAMED")
                j.append(tx)
            self.assertEqual(publish(root, "PUB-RENAMED", stdout=True),
                             self.invoke("publish", "PUB-RECORD", "--stdout"))
            with self.assertRaisesRegex(Exception, "unknown code"):
                publish(root, "PUB-RECORD", stdout=True)
