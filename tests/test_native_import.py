"""Native import pilot: preservation and an independent upstream held oracle."""
import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate import RealizationRecord
from luria_substrate.native_import import (ImportError, read_sample, import_sample,
    recover_source, native_references, native_held, main, _split)
from luria_substrate.source_cache import pack

HAS_LURIA = importlib.util.find_spec("luria") is not None


@unittest.skipUnless(HAS_LURIA, "requires pinned upstream Luria")
class NativeImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "luria.yaml").write_text("""
issue_url: https://example.test/issues/{n}
schemes:
  CLAIM:
    dir: record/claims.d
    output: docs/claims
    references:
      rests_on: {scheme: CLAIM, many: true, required: false, converse: supports}
      supports: {scheme: CLAIM, many: true, required: false, converse: rests_on}
      supersedes: {scheme: CLAIM, many: true, required: false}
  NOTE:
    dir: record/notes.d
    output: docs/notes
patterns:
  active:
    match: "(c:CLAIM {status: 'Active'})"
""", encoding="utf-8")
        for kind in ("claims", "notes"):
            (self.root / "record" / (kind + ".d")).mkdir(parents=True)
        self.raw = {}
        def doc(code, status, extra="", body="Body.\n", crlf=False):
            folder = "claims" if code.startswith("CLAIM") else "notes"
            content = f"---\nstatus: {status}\ntitle: {code}\ndate: 2026-01-01\n{extra}---\n\n# {code}\n\n{body}"
            if crlf:
                content = content.replace("\n", "\r\n")
            raw = content.encode("utf-8")
            (self.root / "record" / (folder + ".d") / (code + ".md")).write_bytes(raw)
            self.raw[code] = raw
        doc("CLAIM-001", "Active", "rests_on:\n- CLAIM-002\n- CLAIM-003\n- CLAIM-099\n- NOTE-001\nversion: 4\ncustom:\n  nested: [true, 7, null]\n",
            body="α😀 persistent material.\n", crlf=True)
        doc("CLAIM-002", "Superseded", "supersedes:\n- CLAIM-004\n")
        doc("CLAIM-003", "Active")
        doc("CLAIM-004", "Proposed")
        doc("NOTE-001", "Read")
        self.codes = ["CLAIM-001", "CLAIM-002", "CLAIM-004", "NOTE-001"]

    def sample(self):
        return read_sample(self.root, namespace="fixture", source_ref="snapshot",
                           codes=self.codes)

    def test_preservation_reference_states_and_converse(self):
        sample = self.sample()
        with RealizationRecord() as r:
            report = import_sample(r, sample)
            self.assertEqual(report["sample_documents"], 4)
            self.assertEqual(report["source_documents"], 5)
            self.assertEqual(report["reference_states"], {
                "resolved": 2, "outside-sample": 1, "unresolved": 1,
                "wrong-or-unsupported-target": 1,
            })
            self.assertEqual(native_held(r), {
                ("CLAIM", "rests_on", "CLAIM-001", "CLAIM-002"),
                ("CLAIM", "supports", "CLAIM-002", "CLAIM-001"),
                ("CLAIM", "supersedes", "CLAIM-002", "CLAIM-004"),
            })
            self.assertIn(("CLAIM-001", "rests_on", "CLAIM-099", "unresolved"),
                          native_references(r))
            for code in self.codes:
                raw, metadata = recover_source(r, code)
                self.assertEqual(raw, self.raw[code])
                self.assertEqual(pack(metadata), pack(sample.docs[code].authored))
            oid = r.resolve("CLAIM-001")
            self.assertEqual(r.get(oid).number, 1)  # not invented from version: 4
            self.assertTrue(r.realize(oid).text.endswith("α😀 persistent material.\r\n"))
            hit, = r.search('"persistent material"', kind="composition")
            self.assertEqual(hit.target, oid)
            self.assertEqual(r.read_selection(hit.selection), ("persistent material",))
            retired = r.get(r.resolve("CLAIM-002"))
            self.assertFalse(retired.data["withdrawn"])
            self.assertEqual(r.get(retired.data["standing"]).data["code"],
                             "@legacy/standing/CLAIM/Superseded")
            self.assertEqual(r.revision(r.resolve("@legacy/config"), 1).data["text"]["content"],
                             (self.root / "luria.yaml").read_text(encoding="utf-8"))
            self.assertFalse(r.findings())

    def test_field_contracts_and_normalized_export(self):
        config = self.root / "luria.yaml"
        text = config.read_text(encoding="utf-8")
        config.write_text(text.replace("schemes:", """
vocabularies:
  statuses: {Active: {}, Proposed: {}, Superseded: {}, Unobserved: {}}
  choices: {one: {}, two: {}, unobserved: {}}
schemes:""").replace("    references:", """
    alias: "CLAIM-example-{number}"
    transitions: {Proposed: [Active]}
    fields:
      status: {vocabulary: statuses}
      choices: {vocabulary: choices, many: true, required: true}
      rank: {type: integer, min: 1}
      rationale: {required_when: {status: [Proposed]}}
    references:""", 1), encoding="utf-8")
        first = self.root / "record/claims.d/CLAIM-001.md"
        first.write_bytes(first.read_bytes().replace(b"CLAIM-003", b"CLAIM-example-3")
                          .replace(b"version: 4", b"choices: [two, one, two]\r\nrank: null\r\nversion: 4"))
        sample = self.sample()
        with RealizationRecord() as r:
            report = import_sample(r, sample)
            typ = r.get(r.resolve("CLAIM")).data["ontology"]
            choices = r.resolve("@legacy/scheme-field/CLAIM/choices")
            self.assertIn(choices, typ["required"])
            choice_spec = r.get(choices).data["ontology"]
            vocab = r.get(choice_spec["vocabulary"]).data["ontology"]
            self.assertEqual({r.get(oid).data["code"].rsplit("/", 1)[1] for oid in vocab["members"]},
                             {"one", "two", "unobserved"})
            subject = r.get(r.resolve("CLAIM-001")).data["properties"]
            self.assertEqual([r.get(oid).data["code"].rsplit("/", 1)[1] for oid in subject[choices]],
                             ["two", "one", "two"])
            rank = r.resolve("@legacy/scheme-field/CLAIM/rank")
            self.assertNotIn(rank, subject)
            self.assertIsNone(recover_source(r, "CLAIM-001")[1]["rank"])
            self.assertNotIn("rank", recover_source(r, "CLAIM-002")[1])
            self.assertIn(("CLAIM-001", "rests_on", "CLAIM-003", "outside-sample"), native_references(r))
            self.assertIn(["CLAIM-004", "rationale", True, False], report["conditional_readings"])
            self.assertIn("transitions", report["contract_mapping"]["CLAIM"]["unsupported"])
            self.assertIsNone(typ["transitions"])
            standing = r.get(typ["standing_vocabulary"]).data["ontology"]
            self.assertIn(r.resolve("@legacy/standing/CLAIM/Unobserved"), standing["members"])
        with RealizationRecord() as r:
            with patch("luria_substrate.native_import.native_normalized_rows", return_value=set()):
                with self.assertRaisesRegex(ImportError, "normalized field rows"):
                    import_sample(r, sample)
            self.assertEqual(r.head, 0)

    def test_empty_and_absent_frontmatter_preserve_coordinates(self):
        for raw, expected in ((b"---\r\n---\r\nbody\r\n", "body\r\n"),
                              (b"body\r\n", "body\r\n")):
            text, start, meta = _split(raw)
            self.assertEqual(text[start:], expected)
            self.assertEqual(meta, {})

    def test_independent_imports_preserve_ids_and_fact_sets(self):
        sample = self.sample()
        with RealizationRecord() as a, RealizationRecord() as b:
            import_sample(a, sample)
            import_sample(b, sample)
            self.assertEqual(a._store.base_at(1), b._store.base_at(1))
            self.assertEqual(a.resolve("CLAIM-001"), b.resolve("CLAIM-001"))
            with self.assertRaisesRegex(ImportError, "empty native record"):
                import_sample(a, sample)

    def test_oracle_veto_and_unknown_sample(self):
        sample = self.sample()
        with RealizationRecord() as r:
            with patch("luria_substrate.native_import.native_held", return_value=set()):
                with self.assertRaisesRegex(ImportError, "Clingo"):
                    import_sample(r, sample)
            self.assertEqual(r.head, 0)
            self.assertFalse(r.facts("identity"))
            self.assertFalse(r.search("persistent"))
        with self.assertRaisesRegex(ImportError, "unknown sample"):
            read_sample(self.root, namespace="fixture", source_ref="snapshot",
                        codes=["CLAIM-999"])

    def test_cli_atomic_publication_and_reopen(self):
        dest = self.root / "native.db"
        argv = [str(self.root), str(dest), "--namespace", "fixture", "--source-ref", "snapshot"]
        for code in self.codes:
            argv.extend(["--code", code])
        with patch("luria_substrate.native_import.native_held", return_value=set()):
            with self.assertRaises(ImportError):
                main(argv)
        self.assertFalse(dest.exists())
        output = io.StringIO()
        with redirect_stdout(output):
            main(argv)
        report = json.loads(output.getvalue())
        self.assertEqual(report["held_edges"], 3)
        self.assertFalse(report["source_ref_verified"])
        with RealizationRecord(dest) as r:
            self.assertEqual(r.head, 1)
            self.assertEqual(recover_source(r, "CLAIM-001")[0], self.raw["CLAIM-001"])
        with self.assertRaises(FileExistsError):
            main(argv)


if __name__ == "__main__":
    unittest.main()
