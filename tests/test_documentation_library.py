# tests/test_documentation_library.py
"""The library documentation tooling assumes no project vocabulary.

Every code here is deliberately different from the project record's, so a
hard-coded project name in luria_substrate.documentation would fail.
"""
from pathlib import Path
import tempfile
import unittest

from luria_substrate.documentation import (
    DocProfile, attribute, audit, build, documented_by, page_sections, pages,
    write_document)
from luria_substrate.journal import Journal, JournalError

PROFILE = DocProfile(section_type="PART", path_field="route", reason_field="no-claim",
                     attribution="implements", catalog_binding="PARTS", page_prefix="P:")


def _setup(journal):
    r = journal.record
    tx = r.transaction(actor="test", reason="minimal documentation ontology")
    route = tx.define_field("string", code="route")
    reason = tx.define_field("string", code="no-claim")
    requirement = tx.define_type(code="REQUIREMENT")
    part = tx.define_type(fields=[route, reason], required=[route], closed=True, code="PART")
    tx.define_predicate(source_types=[part], target_types=[requirement], code="implements")
    query = tx.define_query(kind="composition", code="PART-QUERY")
    tx.bind(query, {"type": part}, code="PARTS")
    tx.create("entity", code="REQ-1", type_id=requirement)
    tx.create("entity", code="NOTE", type_id=None)
    journal.append(tx)


def _validate(record):
    for row in record.findings():
        raise JournalError(f"contract: {row}")
    pages(record, PROFILE)


class GenericDocumentationTests(unittest.TestCase):
    def test_pages_attribution_and_build_with_foreign_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / "journal"
            directory.mkdir()
            with Journal(directory) as journal:
                _setup(journal)
                journal.validate = _validate
                r = journal.record
                write_document(journal, PROFILE, "docs/guide.md", "# Guide\n\nIntro.\n\n## Part\n\nBody.\n",
                               expected_head=r.head, actor="test", reason="new page")
                view = pages(r, PROFILE)["docs/guide.md"]
                self.assertEqual(r.get(view).data["code"], "P:docs/guide.md")
                self.assertEqual(len(page_sections(r, view)), 2)
                self.assertEqual(len(audit(r, PROFILE)["pending"]), 2)
                attribute(journal, PROFILE, "docs/guide.md", 1, ["REQ-1"],
                          expected_head=r.head, actor="test", reason="link")
                with self.assertRaisesRegex(JournalError, "inadmissible-target"):
                    attribute(journal, PROFILE, "docs/guide.md", 0, ["NOTE"],
                              expected_head=r.head, actor="test", reason="untyped target")
                attribute(journal, PROFILE, "docs/guide.md", 0, [], unattributed="Title only",
                          expected_head=r.head, actor="test", reason="review")
                report = audit(r, PROFILE)
                self.assertEqual((report["pending"], report["attributed"]), ([], 1))
                self.assertEqual(documented_by(r, PROFILE, r.resolve("REQ-1")),
                                 [page_sections(r, view)[1]])

                def render(record):
                    return {path: record.preview(v).text for path, v in pages(record, PROFILE).items()}
                build(root, journal.record, render, stamp="<!-- generated -->\n")
                self.assertEqual((root / "docs/guide.md").read_text(),
                                 "<!-- generated -->\n# Guide\n\nIntro.\n\n## Part\n\nBody.\n")
                build(root, journal.record, render, stamp="<!-- generated -->\n", check_only=True)

    def test_library_does_not_import_project_package(self):
        package = Path(__file__).resolve().parents[1] / "luria_substrate"
        offenders = [p.name for p in package.rglob("*.py")
                     if "substrate_project" in p.read_text(encoding="utf-8")]
        self.assertEqual(offenders, [])


class InterchangePolicyHookTests(unittest.TestCase):
    def test_validate_hook_loads_named_callable_only(self):
        from luria_substrate.interchange import _load_validator
        from substrate_project.record import check
        self.assertIs(_load_validator("substrate_project.record:check"), check)
        for bad in ("substrate_project.record", ":check", "substrate_project.record:ENTRY_TYPES"):
            with self.assertRaises(SystemExit):
                _load_validator(bad)


if __name__ == "__main__":
    unittest.main()
