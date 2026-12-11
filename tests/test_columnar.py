"""Tests for shared byte bundles and optional independent analytical consumers."""
import importlib.util
import json
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate import Placement, RealizationRecord, Segment, Selection
from luria_substrate.columnar import (SCHEMAS, decode, encoded_tables, fields, logical_digest, rows, tables,
                                      publish_columnar)
from luria_substrate.documentation import inspect_all
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check
from luria_substrate.publication import manifest, publish_files, verify_bundle
from luria_substrate.publish_record import publish

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"
HAS_ARROW = importlib.util.find_spec("pyarrow") is not None
HAS_DUCK = importlib.util.find_spec("duckdb") is not None


class BinaryBundleTests(unittest.TestCase):
    def test_exact_bytes_tamper_and_failed_publication(self):
        with tempfile.TemporaryDirectory() as tmp, Journal(ROOT, validate=check) as j:
            dest = Path(tmp) / "good"
            outputs = {"utf8.txt": "α\r\n", "binary.bin": b"\x00\xff\r\n"}
            m = manifest(j, source_ref="main", renderer="fixture-v1", outputs=outputs,
                         documents=[], views={})
            outputs["manifest.json"] = json.dumps(m)
            publish_files(ROOT, entries(ROOT), dest, outputs)
            self.assertEqual(verify_bundle(dest), m)
            self.assertEqual((dest / "binary.bin").read_bytes(), b"\x00\xff\r\n")
            (dest / "binary.bin").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                verify_bundle(dest)
            bad = Path(tmp) / "bad"
            with self.assertRaises(ValueError):
                publish_files(ROOT, entries(ROOT), bad, {**outputs, "../escape": b"x"})
            self.assertFalse(bad.exists())
            with self.assertRaises(ValueError):
                publish_files(ROOT, entries(ROOT), bad, {**outputs, "binary.bin": b"wrong"})
            self.assertFalse(bad.exists())

    def test_template_only_change_does_not_acknowledge_review(self):
        from luria_substrate import publish_record
        from luria_substrate import publication_templates
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            publish(ROOT, a)
            package = Path(tmp) / "package"
            package.mkdir()
            templates = package / "publication_templates"
            shutil.copytree(publication_templates.files("luria_substrate").joinpath("publication_templates"), templates)
            base = templates / "base.html"
            base.write_text(base.read_text(encoding="utf-8") + "<!-- fixture template change -->", encoding="utf-8")
            publication_templates.template.cache_clear()
            try:
                with patch.object(publication_templates, "files", return_value=package), patch.object(publish_record, "files", return_value=package):
                    publish(ROOT, b)
            finally:
                publication_templates.template.cache_clear()
            ma, mb = verify_bundle(a), verify_bundle(b)
            self.assertEqual(ma["documents"], mb["documents"])
            self.assertEqual(ma["journal_digest"], mb["journal_digest"])
            self.assertNotEqual(ma["assets"]["base.html"], mb["assets"]["base.html"])
            self.assertNotEqual(ma["outputs"]["index.html"], mb["outputs"]["index.html"])
            self.assertEqual(ma["outputs"]["context.txt"], mb["outputs"]["context.txt"])


@unittest.skipUnless(HAS_ARROW and HAS_DUCK, "requires optional PyArrow and DuckDB")
class ColumnarTests(unittest.TestCase):
    def test_project_history_round_trip_and_duckdb(self):
        import duckdb
        with tempfile.TemporaryDirectory() as tmp, Journal(ROOT, validate=check) as j:
            dest = Path(tmp) / "bundle"
            from luria_substrate.publication import publish as deliver
            deliver(ROOT, "PUB-RECORD", formats=["html", "arrow", "parquet"], destination=dest)
            self.assertTrue((dest / "index.html").is_file())
            m = verify_bundle(dest)
            r = j.record
            expected = rows(r, transactions=entries(ROOT))
            self.assertEqual(m["columnar"]["logical_digest"], logical_digest(expected))
            self.assertEqual(set(m["columnar"]["tables"]), set(SCHEMAS))
            self.assertEqual({tuple(v) for v in expected["identity"]}, r.facts("identity"))
            self.assertEqual({tuple(v) for v in expected["revision"]}, r.facts("revision"))
            for oid, kind in r.facts("identity"):
                history = r.history(oid)
                self.assertEqual([tuple(v) for v in expected["revision"] if v[0] == oid],
                                 [(oid, rev.number, rev.commit, rev.payload) for rev in history])
                for rev in history:
                    if kind == "composition" and "realization" in rev.data:
                        row = next(v for v in expected["capture"] if v[0] == oid and v[1] == rev.number)
                        self.assertEqual(json.loads(row[5]), r.capture_manifest(oid)["manifest"])
            for name, vals in expected.items():
                names = [col for col, _ in fields(name)]
                for fmt in ("arrow", "parquet"):
                    table = decode((dest / f"{name}.{fmt}").read_bytes(), fmt)
                    self.assertEqual([[row[k] for k in names] for row in table.to_pylist()], vals)
                    self.assertEqual(table.schema.metadata[b"journal_digest"].decode(), j.digest)
            with duckdb.connect(config={"threads": 1}) as con:
                for name in SCHEMAS:
                    con.read_parquet(str(dest / f"{name}.parquet")).create_view(name)
                    con.register("arrow_" + name, decode((dest / f"{name}.arrow").read_bytes(), "arrow"))
                for name, vals in expected.items():
                    for relation in (name, "arrow_" + name):
                        result = con.execute(f'SELECT * FROM "{relation}"').fetchall()
                        key = lambda row: json.dumps(row, sort_keys=True, ensure_ascii=True)
                        self.assertEqual(sorted(map(key, result)), sorted(map(key, vals)), name)
                counts = con.execute('SELECT i.kind, count(*) FROM revision r JOIN identity i ON r.id=i.id GROUP BY i.kind ORDER BY i.kind').fetchall()
                kinds = dict(r.facts("identity"))
                expected_counts = {}
                for oid, *_ in r.facts("revision"):
                    expected_counts[kinds[oid]] = expected_counts.get(kinds[oid], 0)+1
                self.assertEqual(counts, sorted(expected_counts.items()))
                status = con.execute('SELECT code, status FROM document ORDER BY code').fetchall()
                self.assertEqual(status, sorted((d.code, d.status) for d in inspect_all(r).values()))
                result = con.execute("""
                    SELECT p.id, p.number, string_agg(substr(f.content, p.start_cp+1, p.end_cp-p.start_cp), '' ORDER BY p.ordinal)
                    FROM placement p JOIN fragment f ON p.fragment_id=f.id AND f.number=1
                    GROUP BY p.id,p.number ORDER BY p.id,p.number
                """).fetchall()
                for oid, number, text in result:
                    self.assertEqual(text, r.realize(oid, number).text)
                self.assertTrue(result)

    def test_fixture_missing_null_nested_unicode_and_pinned_capture(self):
        with RealizationRecord() as r:
            tx = r.transaction(actor="fixture", reason="mixed values")
            field = tx.define_field("json")
            nullable = tx.define_field("json")
            layer = tx.create("term")
            text = "α🐈e\u0301\n"
            f = tx.fragment(text, authors=["α", "β"], source="fixture")
            c = tx.composition([Placement.slice(f, 0, len(text))],
                properties={field: {"list": [1, 1, None, {"large": 2**80}], "nested": {"x": True}},
                            nullable: None})
            missing = tx.composition([Placement.slice(f, 0, len(text))])
            tx.annotate(Selection(c, 1, ((0, 1), (2, 4))), layer, {"x": None})
            v = tx.view([Segment.follow(c)])
            tx.commit()
            tx = r.transaction(actor="fixture", reason="capture original")
            capture = tx.capture(v)
            tx.commit()
            tx = r.transaction(actor="fixture", reason="edit live text")
            tx.replace_range(c, 0, 1, "β")
            tx.commit()
            data = rows(r)
            ts = tables(data, head=r.head, journal_digest=None)
            encoded = encoded_tables(ts, "both")
            self.assertEqual(encoded, encoded_tables(ts, "both"))
            for n in SCHEMAS:
                for fmt in ("arrow", "parquet"):
                    self.assertTrue(decode(encoded[f"{n}.{fmt}"], fmt).equals(ts[n], check_metadata=True))
            props = {(oid, key): val for oid, key, val, kind in data["property"]}
            self.assertEqual(props[c, nullable], "null")
            self.assertNotIn((missing, nullable), props)
            self.assertEqual(json.loads(props[c, field])["list"], [1, 1, None, {"large": 2**80}])
            self.assertEqual(r.realize(capture).text, text)
            self.assertIn([capture, "stale"], data["capture_freshness"])
            self.assertEqual(json.loads(data["annotation"][0][5]), [[0, 1], [2, 4]])


    def test_scoped_columnar_exact_selection(self):
        from luria_substrate.columnar import SCOPED_SCHEMAS, scoped_rows
        from luria_substrate.publication_profiles import select
        from luria_substrate.project_record import resolve
        from luria_substrate.publication import publish as deliver
        import duckdb
        with tempfile.TemporaryDirectory() as tmp, Journal(ROOT, validate=check) as j:
            dest = Path(tmp) / "scoped"
            r = j.record
            s = select(r, resolve(r, "PUB-INTERCHANGE"))
            expected = scoped_rows(r, s)
            deliver(ROOT, "PUB-INTERCHANGE", formats=["text", "arrow", "parquet"], destination=dest)
            m = verify_bundle(dest)
            self.assertEqual(set(m["columnar"]["tables"]), set(SCOPED_SCHEMAS))
            self.assertEqual(m["columnar"]["selection_digest"], s.metadata["selection_digest"])
            self.assertFalse((dest / "revision.parquet").exists())
            self.assertEqual((dest / "context.txt").read_text(), s.text)
            with duckdb.connect(config={"threads": 1}) as con:
                for name, vals in expected.items():
                    cols = [k for k,_ in fields(name, SCOPED_SCHEMAS)]
                    for fmt in ("arrow", "parquet"):
                        t = decode((dest / f"{name}.{fmt}").read_bytes(), fmt)
                        self.assertEqual([[row[k] for k in cols] for row in t.to_pylist()], vals)
                        if fmt == "arrow":
                            con.register(name + "_ipc", t)
                            result = con.execute(f'SELECT * FROM "{name}_ipc"').fetchall()
                        else:
                            result = con.read_parquet(str(dest / f"{name}.parquet")).fetchall()
                        key = lambda row: json.dumps(row, ensure_ascii=True, sort_keys=True)
                        self.assertEqual(sorted(map(key,result)), sorted(map(key,vals)))
                ids = {x[0] for x in expected["selected_revision"]}
                self.assertIn(resolve(r,"OBS-024"), ids)
                self.assertNotIn(resolve(r,"OBS-025"), ids)
                self.assertNotIn(resolve(r,"DOC-HANDOFF"), ids)
                self.assertLess(len(ids), len(r.facts("identity")))
