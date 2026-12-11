"""Exercise native source updates and the published freshness gate."""
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate.journal import Journal, JournalError
from luria_substrate.kernel import StaleHead
from luria_substrate.project_docs import build, check_docs, pages, write_document

ROOT = Path(__file__).resolve().parents[1]


class ProjectDocsTests(unittest.TestCase):
    def test_publication_and_historical_docs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal_path = root / "record/transactions"
            shutil.copytree(ROOT / "record/transactions", journal_path)
            build(root)
            build(root, check_only=True)
            route = "docs/handoff.md"
            handoff = root / route
            original_output = handoff.read_bytes()
            handoff.write_bytes(original_output + b"Manual edit\n")
            with self.assertRaisesRegex(JournalError, "stale documentation: docs/handoff.md"):
                build(root, check_only=True)
            build(root)
            self.assertEqual(handoff.read_bytes(), original_output)

            with Journal(journal_path, validate=check_docs) as journal:
                record = journal.record
                oid = pages(record)[route]
                head = record.head
                source = record.realize(oid).text
                modified = source + "\nNative documentation sentinel.\n"
                with self.assertRaises(StaleHead):
                    write_document(journal, route, modified, expected_head=head - 1,
                                   actor="test", reason="stale lease")
                write_document(journal, route, modified, expected_head=head,
                               actor="test", reason="record guide revision")
                self.assertEqual(pages(record)[route], oid)
                self.assertEqual(record.realize(oid, record.at(oid, head).number).text, source)
                write_document(journal, "docs/new-guide.md", "# Example native guide\n",
                               expected_head=record.head, actor="test", reason="add indexed guide")

            with self.assertRaisesRegex(JournalError, r"docs/governance\.md.*docs/handoff\.md"):
                build(root, check_only=True)
            build(root)
            build(root, check_only=True)
            self.assertIn("Native documentation sentinel.", handoff.read_text())
            self.assertIn("[Example native guide](new-guide.md)", (root / "docs/README.md").read_text())
