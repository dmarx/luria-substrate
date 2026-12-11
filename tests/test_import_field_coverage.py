# tests/test_import_field_coverage.py
"""Issue #16 follow-up: declared defaults and keys outside the scheme contract."""
import importlib.util
import unittest

import test_native_import as base
from luria_substrate.import_contracts import effective_value
from luria_substrate.import_projection import ImportRecord
from luria_substrate.native_import import _split, import_sample, recover_source
from luria_substrate.source_cache import pack, unpack

HAS_LURIA = importlib.util.find_spec("luria") is not None


@unittest.skipUnless(HAS_LURIA, "requires pinned upstream Luria")
class FieldCoverageTests(unittest.TestCase):
    def setUp(self):
        base.NativeImportTests.setUp(self)
        config = self.root / "luria.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("schemes:", """
vocabularies:
  choices: {one: {}, two: {}}
schemes:""").replace("    references:", """
    fields:
      priority: {type: integer, min: 0, max: 100, default: 50}
      choices: {vocabulary: choices, default: two}
      rank: {type: integer}
    references:""", 1), encoding="utf-8")
        claim = self.root / "record/claims.d/CLAIM-001.md"
        claim.write_bytes(claim.read_bytes().replace(
            b"version: 4", b"priority: 10\r\nrank: null\r\ndoi: '10.1/x'\r\nkeywords: [a, b]\r\nversion: 4"))
        retired = self.root / "record/claims.d/CLAIM-002.md"
        retired.write_bytes(retired.read_bytes().replace(b"date:", b"rank: high\ndate:", 1))
        proposed = self.root / "record/claims.d/CLAIM-004.md"
        proposed.write_bytes(proposed.read_bytes().replace(b"date:", b"priority: null\ndate:", 1))

    def test_effective_values_distinguish_interpreted_default_gap_and_absent(self):
        with ImportRecord() as r:
            report = import_sample(r, base.NativeImportTests.sample(self))
            # An authored value, an authored null and an omitted key are three cases.
            self.assertEqual(effective_value(r, "CLAIM-001", "priority"), ("interpreted", 10))
            self.assertEqual(effective_value(r, "CLAIM-004", "priority"), ("declared-default", 50))
            self.assertEqual(effective_value(r, "CLAIM-002", "priority"), ("declared-default", 50))
            self.assertEqual(effective_value(r, "CLAIM-001", "rank"), ("absent", None))
            # A nonblank value the native integer field cannot hold is not "unset".
            self.assertEqual(effective_value(r, "CLAIM-002", "rank"), ("projection-gap", "high"))
            # The default is never written onto the document itself.
            field = r.resolve("@legacy/scheme-field/CLAIM/priority")
            self.assertNotIn(field, r.get(r.resolve("CLAIM-002")).data["properties"])
            # A closed-vocabulary default is a native term, like an interpreted value.
            state, term = effective_value(r, "CLAIM-002", "choices")
            self.assertEqual(state, "declared-default")
            self.assertEqual(r.get(term).data["code"], "@legacy/field-term/CLAIM/choices/two")
            unsupported = report["contract_mapping"]["CLAIM"]["unsupported"]
            self.assertNotIn(["priority", "default"], unsupported)
            self.assertIn(["priority", "minimum"], unsupported)
            with self.assertRaisesRegex(KeyError, "no-such-field"):
                effective_value(r, "CLAIM-001", "no-such-field")

    def test_keys_outside_the_contract_become_marked_native_fields(self):
        import yaml  # installed with the pinned reader; absent in the standalone suite
        with ImportRecord() as r:
            report = import_sample(r, base.NativeImportTests.sample(self))
            mapping = report["contract_mapping"]["CLAIM"]
            self.assertIn("doi", mapping["undeclared_fields"])
            self.assertNotIn("priority", mapping["undeclared_fields"])
            coverage = r.resolve("@legacy/field/contract-coverage")
            doi = r.resolve("@legacy/scheme-field/CLAIM/doi")
            priority = r.resolve("@legacy/scheme-field/CLAIM/priority")
            self.assertEqual(r.get(doi).data["properties"][coverage], "undeclared")
            self.assertEqual(r.get(priority).data["properties"][coverage], "declared")
            typ = r.get(r.resolve("CLAIM")).data["ontology"]
            self.assertIn(doi, typ["fields"])
            for code in base.NativeImportTests.sample(self).docs:
                if not code.startswith("CLAIM"):
                    continue
                # Independent of the importer's own metadata: parse the raw bytes.
                raw, _ = recover_source(r, code)
                text, _, _ = _split(raw)
                authored = yaml.safe_load(text.split("---")[1]) or {}
                props = r.get(r.resolve(code)).data["properties"]
                for name in authored.keys() - set(mapping["fields"]):
                    field = r.resolve(f"@legacy/scheme-field/CLAIM/{name}")
                    self.assertIsNotNone(field, name)
                    self.assertEqual(unpack(props[field]), unpack(pack(authored[name])), (code, name))
            self.assertEqual(effective_value(r, "CLAIM-001", "keywords"), ("interpreted", ["a", "b"]))
            self.assertFalse(r.findings())


if __name__ == "__main__":
    unittest.main()
