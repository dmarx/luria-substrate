"""Native import pilot: preservation and an independent upstream held oracle."""
from dataclasses import replace
import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate.import_projection import ImportRecord
from luria_substrate.import_governance import (
    GovernanceRecord, governance_rows, require_governance_clean, upstream_findings,
)
from luria_substrate.native import InvalidMutation
from luria_substrate.kernel import StaleHead
from luria_substrate.snapshot_import import reconcile_sample
from luria_substrate.native_import import (ImportError, read_sample, import_sample,
    recover_source, recover_source_revision, native_references, native_held, main, _oracle, _split)
from luria_substrate.migration import migrate
from luria_substrate.realization import RealizationRecord
from luria_substrate.source_cache import pack, unpack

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
        with ImportRecord() as r:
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
        with ImportRecord() as r:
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
        with ImportRecord() as r:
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
        with ImportRecord() as a, ImportRecord() as b:
            import_sample(a, sample)
            import_sample(b, sample)
            self.assertEqual(a._store.base_at(1), b._store.base_at(1))
            self.assertEqual(a.resolve("CLAIM-001"), b.resolve("CLAIM-001"))
            with self.assertRaisesRegex(ImportError, "empty native record"):
                import_sample(a, sample)

    def test_oracle_veto_and_unknown_sample(self):
        sample = self.sample()
        with ImportRecord() as r:
            with patch("luria_substrate.native_import.native_held", return_value=set()):
                with self.assertRaisesRegex(ImportError, "Clingo"):
                    import_sample(r, sample)
            self.assertEqual(r.head, 0)
            self.assertFalse(r.facts("identity"))
            self.assertFalse(r.search("persistent"))
        with self.assertRaisesRegex(ImportError, "unknown sample"):
            read_sample(self.root, namespace="fixture", source_ref="snapshot",
                        codes=["CLAIM-999"])

    def test_held_mutations_track_empty_reads_and_independent_support(self):
        source = self.root / "maintained.db"
        sample = self.sample()
        with ImportRecord(source) as r:
            import_sample(r, sample)
            claim = r.resolve("CLAIM-001")
            target = r.resolve("CLAIM-002")
            rests = r.resolve("@legacy/predicate/CLAIM/rests_on")
            supports = r.resolve("@legacy/predicate/CLAIM/supports")
            spec_field = r.resolve("@legacy/field/legacy-predicate")
            spec = r.get(supports).data["properties"][spec_field]
            _, _, _, original = next(row for row in r.facts("asserted_relation")
                                     if row[:3] == (claim, rests, target))
            support_row = ("CLAIM-002", "supports", "CLAIM-001")
            rest_row = ("CLAIM-001", "rests_on", "CLAIM-002")
            converse = ("ref_converse", ("CLAIM", "supports", "rests_on"))

            def compare(*, removed=(), added=(), schema=None, docs=None):
                snapshot = replace(sample,
                    schema=sample.schema if schema is None else schema,
                    docs=sample.docs if docs is None else docs,
                    references=(sample.references - set(removed)) | set(added))
                expected = _oracle(snapshot)
                self.assertEqual(native_held(r), expected)
                rebuilt = self.root / f"held-at-{r.head}.db"
                migrate(source, rebuilt, target="import")
                with ImportRecord(rebuilt) as fresh:
                    self.assertEqual(native_held(fresh), expected)

            tx = r.transaction(actor="test", reason="Withdraw converse declaration")
            tx.revise(supports, properties={spec_field: {**spec, "converses": []}})
            tx.commit()
            compare(schema=sample.schema - {converse})

            tx = r.transaction(actor="test", reason="Restore the formerly empty converse lookup")
            tx.revise(supports, properties={spec_field: spec})
            tx.commit()
            compare()

            tx = r.transaction(actor="test", reason="Add two independent supports")
            duplicate = tx.relate(claim, rests, target)
            reverse = tx.relate(target, supports, claim)
            commit = tx.commit()
            self.assertEqual(commit.operators["import_held"].evaluated, 2)
            compare(added=[support_row])
            self.assertEqual(len(r.facts("asserted_relation")), 4)
            tx = r.transaction(actor="test", reason="Withdraw original assertion")
            tx.withdraw(original)
            tx.commit()
            compare(added=[support_row])
            self.assertEqual(r.get(original).number, 2)

            tx = r.transaction(actor="test", reason="Withdraw both remaining supports")
            tx.withdraw(duplicate)
            tx.withdraw(reverse)
            tx.commit()
            compare(removed=[rest_row])

            tx = r.transaction(actor="test", reason="Restore relation and rename its endpoint")
            tx.restore(original)
            tx.revise(claim, code="CLAIM-005")
            tx.commit()
            docs = dict(sample.docs)
            docs["CLAIM-005"] = replace(docs.pop("CLAIM-001"), code="CLAIM-005")
            old_rows = {row for row in sample.references if row[0] == "CLAIM-001"}
            renamed = {("CLAIM-005", field, target) for _, field, target in old_rows}
            compare(removed=old_rows, added=renamed, docs=docs)
            self.assertIn((claim, rests, target, original), r.facts("asserted_relation"))

            # Native endpoint policy can suppress projection while preserving evidence.
            tx = r.transaction(actor="test", reason="Disallow the target type in the native contract")
            tx.revise_definition(rests, {**r.get(rests).data["ontology"], "target_types": []})
            tx.commit()
            compare(removed=old_rows)
            self.assertIn((claim, rests, target, original), r.facts("asserted_relation"))
            held = native_held(r)
            authoritative = r._store.base_at(r.head)
        with ImportRecord(source) as r:
            self.assertEqual(native_held(r), held)
        rebuilt = self.root / "rebuilt.db"
        migrate(source, rebuilt, target="import", storage="compact")
        with ImportRecord(rebuilt, storage="compact") as r:
            self.assertEqual(native_held(r), held)
            self.assertEqual(r._store.base_at(r.head), authoritative)

    def test_upgrade_original_import_plan_preserves_history(self):
        source = self.root / "legacy.db"
        dest = self.root / "upgraded.db"
        sample = self.sample()
        with RealizationRecord(source) as r:
            import_sample(r, sample)
            self.assertEqual(native_held(r), _oracle(sample))
            old = r._store.base_at(r.head)
        migrate(source, dest, target="import")
        with ImportRecord(dest) as r:
            self.assertEqual(native_held(r), _oracle(sample))
            self.assertEqual(r._store.base_at(r.head), old)

    def test_reviewed_rename_reuse_and_reference_resolution_are_atomic(self):
        initial = self.sample()
        changed = self.root / "record/claims.d/CLAIM-001.md"
        new_path = changed.with_name("CLAIM-005.md")
        new_path.write_bytes(changed.read_bytes().replace(b"CLAIM-001", b"CLAIM-005")
                             .replace(b"CLAIM-099", b"CLAIM-006"))
        changed.unlink()
        added = changed.with_name("CLAIM-006.md")
        added.write_text("---\nstatus: Proposed\ntitle: New target\n---\nNew text.\n")
        reused = changed.with_name("CLAIM-002.md")
        reused.write_text("---\nstatus: Active\ntitle: Different entity\n---\nNew content.\n")
        second = read_sample(self.root, namespace="fixture", source_ref="second",
                             codes=["CLAIM-005", "CLAIM-002", "CLAIM-006", "NOTE-001"])
        lineage = [
            {"kind": "rename", "before": ["CLAIM-001"], "after": ["CLAIM-005"]},
            {"kind": "reuse", "before": ["CLAIM-002"], "after": ["CLAIM-002"]},
            {"kind": "remove", "before": ["CLAIM-004"], "after": []},
            {"kind": "add", "before": [], "after": ["CLAIM-006"]},
            {"kind": "continue", "before": ["NOTE-001"], "after": ["NOTE-001"]},
        ]
        with ImportRecord() as record, ImportRecord() as independent:
            import_sample(record, initial)
            oid = record.resolve("CLAIM-001")
            replaced = record.resolve("CLAIM-002")
            old = record._store.base_at(1)

            with self.assertRaises(StaleHead):
                reconcile_sample(record, second, lineage, expected_head=0)
            with self.assertRaisesRegex(ImportError, "unresolved identity"):
                ambiguous = [{**lineage[0], "kind": "ambiguous"}, *lineage[1:]]
                reconcile_sample(record, second, ambiguous, expected_head=1)

            def reject(_):
                raise ImportError("review veto")

            with self.assertRaisesRegex(ImportError, "review veto"):
                reconcile_sample(record, second, lineage, expected_head=1, validate=reject)
            self.assertEqual(record.head, 1)
            self.assertEqual(record._store.base_at(1), old)
            self.assertIsNone(record.resolve("CLAIM-005"))

            report = reconcile_sample(record, second, lineage, expected_head=1)
            self.assertFalse(report["idempotent"])
            self.assertEqual(record.resolve("CLAIM-005"), oid)
            self.assertNotEqual(record.resolve("CLAIM-002"), replaced)
            self.assertTrue(record.get(replaced).data["withdrawn"])
            self.assertEqual(recover_source_revision(record, replaced, 1)[0], self.raw["CLAIM-002"])
            self.assertEqual(recover_source_revision(record, oid, 1)[0], self.raw["CLAIM-001"])
            self.assertEqual(recover_source(record, "CLAIM-005")[0], new_path.read_bytes())
            self.assertEqual(native_held(record), _oracle(second))
            self.assertIn(("CLAIM-005", "rests_on", "CLAIM-006", "resolved"), native_references(record))
            retry = reconcile_sample(record, second, lineage[::-1], expected_head=2)
            self.assertTrue(retry["idempotent"])
            self.assertEqual(record.head, 2)
            with self.assertRaisesRegex(ImportError, "different content"):
                changed_second = replace(second, conditions=[["counterfeit"]])
                reconcile_sample(record, changed_second, lineage, expected_head=2)

            import_sample(independent, initial)
            reconcile_sample(independent, second, lineage[::-1], expected_head=1)
            self.assertEqual(record._store.base_at(2), independent._store.base_at(2))

    def test_split_and_merge_are_lineage_without_continuity(self):
        initial = self.sample()
        second = read_sample(self.root, namespace="fixture", source_ref="reorganized",
                             codes=["CLAIM-001", "CLAIM-002", "CLAIM-003", "CLAIM-004"])
        lineage = [
            {"kind": "split", "before": ["CLAIM-001"], "after": ["CLAIM-001", "CLAIM-003"]},
            {"kind": "merge", "before": ["CLAIM-002", "CLAIM-004"], "after": ["CLAIM-002"]},
            {"kind": "supersession", "before": ["NOTE-001"], "after": ["CLAIM-004"]},
        ]
        with ImportRecord() as record:
            import_sample(record, initial)
            old = {code: record.resolve(code) for code in initial.docs}
            report = reconcile_sample(record, second, lineage, expected_head=1)
            self.assertCountEqual(report["lineage"], lineage)
            for code, oid in old.items():
                self.assertTrue(record.get(oid).data["withdrawn"])
                self.assertEqual(record.get(oid).data["successors"], [])
                self.assertNotEqual(record.resolve(code), oid)
            self.assertEqual(native_held(record), _oracle(second))

    def governance_sample(self):
        config = self.root / "luria.yaml"
        text = config.read_text(encoding="utf-8")
        text = text.replace("schemes:", """
vocabularies:
  statuses: {Active: {}, Proposed: {}, Superseded: {}}
schemes:""")
        text = text.replace("    references:", """
    fields:
      status: {vocabulary: statuses}
      priority: {type: integer, min: 1, max: 5}
      level: {type: integer, default: 2}
      detail: {required_when: {level: ['2']}}
      rationale: {required_when: {status: [Proposed]}}
    references:""", 1)
        text = text.replace("converse: supports}", "converse: supports, forbidden_when: {status: [Active]}}")
        config.write_text(text, encoding="utf-8")
        for code, priority, detail in [
            ("CLAIM-001", "0", "present"), ("CLAIM-002", "[1, 2]", "present"),
            ("CLAIM-004", "true", "null"),
        ]:
            path = self.root / "record/claims.d" / (code + ".md")
            raw = path.read_bytes()
            separator = b"\r\n" if b"\r\n" in raw else b"\n"
            if code == "CLAIM-004":
                raw = raw.replace(b"status: Proposed", 'status: "Proposed — awaiting review"'.encode())
            path.write_bytes(raw.replace(b"title: ", f"priority: {priority}".encode() + separator
                             + f"detail: {detail}".encode() + separator + b"title: ", 1))
        return self.sample()

    def test_governance_findings_match_upstream_and_opt_in_veto(self):
        sample = self.governance_sample()
        expected = {
            ("CLAIM-001", "rests_on", "forbidden"),
            ("CLAIM-001", "priority", "integer-range"),
            ("CLAIM-002", "priority", "integer-shape"),
            ("CLAIM-004", "detail", "required"),
            ("CLAIM-004", "rationale", "required"),
            ("CLAIM-004", "priority", "integer-type"),
        }
        self.assertEqual(upstream_findings(self.root, sample), expected)
        with GovernanceRecord() as record:
            with self.assertRaisesRegex(InvalidMutation, "imported governance findings"):
                import_sample(record, sample, validate=require_governance_clean)
            self.assertEqual(record.head, 0)
            self.assertFalse(record.facts("identity"))
            self.assertFalse(record.search("persistent"))
            import_sample(record, sample)
            self.assertEqual(governance_rows(record), expected)
            self.assertEqual(native_held(record), _oracle(sample))
            for code, doc in sample.docs.items():
                self.assertEqual(recover_source(record, code)[0], doc.raw)

    def test_governance_edits_track_negative_reads_and_unknowns(self):
        sample = self.governance_sample()
        path = self.root / "governance.db"
        with GovernanceRecord(path) as record:
            import_sample(record, sample)
            oid = record.resolve("CLAIM-004")
            metadata_field = record.resolve("@legacy/field/interpreted-meta")
            properties = record.get(oid).data["properties"]
            doc_path = self.root / sample.docs["CLAIM-004"].path
            doc_path.write_bytes(doc_path.read_bytes().replace(b"priority: true",
                                                               b"priority: 1\nrationale: supplied"))
            edited = self.sample()

            tx = record.transaction(actor="test", reason="Supply the absent rationale")
            tx.revise(oid, properties={**properties, metadata_field: pack(edited.docs["CLAIM-004"].interpreted)})
            commit = tx.commit()
            self.assertEqual(commit.operators["import_governance_finding"].evaluated, 1)
            self.assertEqual(governance_rows(record), upstream_findings(self.root, edited))
            self.assertEqual(recover_source(record, "CLAIM-004")[0], sample.docs["CLAIM-004"].raw)

            tx = record.transaction(actor="test", reason="Remove interpreted inputs")
            tx.revise(oid, properties={key: value for key, value in properties.items() if key != metadata_field})
            self.assertEqual(tx.commit().operators["import_governance_finding"].evaluated, 1)
            self.assertEqual({row for row in governance_rows(record) if row[0] == "CLAIM-004"},
                             {("CLAIM-004", "", "unknown-interpretation")})

            tx = record.transaction(actor="test", reason="Restore interpretation without standing")
            tx.revise(oid, properties=properties, standing=None)
            tx.commit()
            self.assertIn(("CLAIM-004", "rationale", "unknown-standing"), governance_rows(record))

            priority = record.resolve("@legacy/scheme-field/CLAIM/priority")
            spec_field = record.resolve("@legacy/field/legacy-field-spec")
            spec = unpack(record.get(priority).data["properties"][spec_field])
            tx = record.transaction(actor="test", reason="Lower the minimum for the CLAIM scheme")
            tx.revise(priority, properties={spec_field: pack({**spec, "minimum": 0})})
            self.assertEqual(tx.commit().operators["import_governance_finding"].evaluated, 3)
            findings = governance_rows(record)
            self.assertNotIn(("CLAIM-001", "priority", "integer-range"), findings)

        migrated = self.root / "rebuild.db"
        migrate(path, migrated, target="governance")
        with GovernanceRecord(migrated) as record:
            self.assertEqual(governance_rows(record), findings)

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
        with ImportRecord(dest) as r:
            self.assertEqual(r.head, 1)
            self.assertEqual(recover_source(r, "CLAIM-001")[0], self.raw["CLAIM-001"])
        with self.assertRaises(FileExistsError):
            main(argv)


if __name__ == "__main__":
    unittest.main()
