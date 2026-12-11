# tests/test_doc_sections.py
"""Section-level documentation views and their typed record attributions."""
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate.documentation import (
    attribution_edges, audit as _audit, documented_by as _documented_by, page_sections,
    pages as _pages, split_sections)
from luria_substrate.journal import Journal, JournalError, entries
from luria_substrate.documentation import attribute as _attribute, write_document as _write
from substrate_project.docs import build, check_docs
from substrate_project.profile import PROFILE
from substrate_project.record import resolve

ROOT = Path(__file__).resolve().parents[1]
ATTRIBUTED, SECTION_TYPE = PROFILE.attribution, PROFILE.section_type


def pages(record):
    return _pages(record, PROFILE)


def audit(record):
    return _audit(record, PROFILE)


def documented_by(record, entry):
    return _documented_by(record, PROFILE, entry)


def attributions(record, section):
    return [target for _, target in attribution_edges(record, PROFILE, section)]


def attribute(journal, *args, **kwargs):
    return _attribute(journal, PROFILE, *args, **kwargs)


def write_document(journal, *args, **kwargs):
    return _write(journal, PROFILE, *args, **kwargs)


def _copy_journal(tmp):
    root = Path(tmp)
    shutil.copytree(ROOT / "record/transactions", root / "record/transactions")
    return root


class SplitTests(unittest.TestCase):
    def test_split_is_lossless_and_ignores_fenced_headings(self):
        text = ("# Title\n\nIntro.\n\n## One\n\nBody\n\n```sh\n## not a heading\n```\n"
                "\n## Two\n\n    ## indented code\n")
        spans = split_sections(text)
        self.assertEqual("".join(text[a:b] for a, b in spans), text)
        self.assertEqual([text[a:b].partition("\n")[0] for a, b in spans],
                         ["# Title", "## One", "## Two"])

    def test_single_section_and_empty_rejected(self):
        self.assertEqual(split_sections("# Only\n"), [(0, 7)])
        with self.assertRaises(ValueError):
            split_sections("")


class MigrationTests(unittest.TestCase):
    """Compare against the superseded whole-page compositions, not the splitter."""

    def test_page_views_reproduce_superseded_pages_from_shared_material(self):
        with Journal(ROOT / "record/transactions", validate=check_docs) as journal:
            r = journal.record
            doc_type = resolve(r, "DOCUMENTATION")
            superseded = [oid for (oid, kind) in r.facts("identity")
                          if kind == "composition" and r.get(oid).data["type_id"] == doc_type]
            commits = {r.get(oid).commit for oid in superseded}
        self.assertTrue(superseded)
        self.assertEqual(len(commits), 1, "one migration transaction")
        migration, = commits
        # Replay only through the migration: later guide revisions are not its output.
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / "transactions"
            prefix.mkdir()
            for entry in entries(ROOT / "record/transactions")[:migration]:
                shutil.copy(entry.path, prefix / entry.path.name)
            with Journal(prefix) as journal:
                r = journal.record
                published = pages(r)
                self.assertEqual(len(superseded), len(published))
                for oid in superseded:
                    data = r.get(oid).data
                    self.assertTrue(data["withdrawn"])
                    route = data["code"].removeprefix("DOC/")
                    before = r.realize(oid)
                    view = published[route]
                    self.assertEqual(r.preview(view).text, before.text, route)
                    fragments = {piece[1] for piece in r.get(oid).data["text"]["pieces"]}
                    sections = page_sections(r, view)
                    self.assertEqual(set(data["successors"]), set(sections))
                    for section in sections:
                        used = {piece[1] for piece in r.get(section).data["text"]["pieces"]}
                        self.assertLessEqual(used, fragments, "migration must reuse page material")


class AttributionTests(unittest.TestCase):
    def test_attribution_lifecycle_and_counterfeits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _copy_journal(tmp)
            path = root / "record/transactions"
            route = "docs/source-cache.md"
            with Journal(path, validate=check_docs) as journal:
                r = journal.record
                view = pages(r)[route]
                first = page_sections(r, view)[0]
                before = set(attributions(r, first))
                # A source citation is not a governing record entry.
                with self.assertRaisesRegex(JournalError, "inadmissible-target"):
                    attribute(journal, route, 0, ["SRC-NATIVE"], expected_head=r.head,
                              actor="test", reason="counterfeit target")
                attribute(journal, route, 0, ["DP-008"], expected_head=r.head,
                          actor="test", reason="attribute section")
                dp = resolve(r, "DP-008")
                self.assertEqual(set(attributions(r, first)), before | {dp})
                self.assertIn(first, documented_by(r, dp))
                with self.assertRaisesRegex(JournalError, "already attributed"):
                    attribute(journal, route, 0, ["DP-008"], expected_head=r.head,
                              actor="test", reason="duplicate")

                # Revising the section's body keeps its identity and its attribution,
                # and the audit reports that the attribution predates the text.
                text = r.preview(view).text
                write_document(journal, route, text + "\nAppended sentence.\n",
                               expected_head=r.head, actor="test", reason="revise")
                self.assertEqual(page_sections(r, view)[0], first)
                self.assertIn(dp, attributions(r, first))
                report = audit(r)
                self.assertIn((route, 0), {(row["route"], row["index"])
                                          for row in report["revised_since_attribution"]})

                # Removing a section withdraws its attribution edges, or the
                # retired-source finding would block publication.
                text = r.preview(view).text
                write_document(journal, route, text + "\n## Temporary\n\nNew.\n",
                               expected_head=r.head, actor="test", reason="add section")
                sections = page_sections(r, view)
                self.assertEqual(len(sections), 2)
                self.assertIn((route, 1), {(x["route"], x["index"]) for x in audit(r)["pending"]})
                attribute(journal, route, 1, ["DP-009"], expected_head=r.head,
                          actor="test", reason="attribute temporary")
                write_document(journal, route, text, expected_head=r.head,
                               actor="test", reason="remove section")
                self.assertEqual(page_sections(r, view), [first])
                self.assertTrue(r.get(sections[1]).data["withdrawn"])
                self.assertNotIn(sections[1], documented_by(r, resolve(r, "DP-009")))

                # Reviewed-without-attribution is distinct from not yet reviewed.
                attribute(journal, "docs/replay-benchmark.md", 0, [], unattributed="Example only",
                          expected_head=r.head, actor="test", reason="review none")
                pending = {(x["route"], x["index"]) for x in audit(r)["pending"]}
                self.assertNotIn(("docs/replay-benchmark.md", 0), pending)
            build(root)
            build(root, check_only=True)

    def test_orphan_section_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _copy_journal(tmp)
            with Journal(root / "record/transactions", validate=check_docs) as journal:
                r = journal.record
                tx = r.transaction(actor="test", reason="orphan section")
                f = tx.fragment("## Orphan\n")
                from luria_substrate.text import Placement
                tx.composition([Placement.slice(f, 0, 10)], type_id=resolve(r, SECTION_TYPE),
                               properties={resolve(r, "documentation-path"): "docs/handoff.md"})
                with self.assertRaisesRegex(JournalError, "page view .* differs"):
                    journal.append(tx)
            self.assertEqual(len(entries(root / "record/transactions")),
                             len(entries(ROOT / "record/transactions")))

    def test_predicate_is_declared(self):
        with Journal(ROOT / "record/transactions", validate=check_docs) as journal:
            self.assertIsNotNone(journal.record.resolve(ATTRIBUTED))


if __name__ == "__main__":
    unittest.main()
