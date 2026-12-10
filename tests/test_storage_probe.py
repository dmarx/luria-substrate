import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zlib

from luria_substrate import RealizationRecord, Placement, Segment
from luria_substrate.storage_probe import (investigate, verify_layout, _build,
    _varints, _unvarints, VARIANTS, _decompress_atom, MAX_COMPRESSED_ATOM_BYTES)
from luria_substrate.storage_benchmark import synthetic


class StorageTests(unittest.TestCase):
    def test_varint_roundtrip_and_truncation(self):
        values = [0, 1, 127, 128, 16383, 16384, 2**63]
        self.assertEqual(list(_unvarints(_varints(values))), values)
        with self.assertRaisesRegex(ValueError, "truncated"):
            list(_unvarints(b"\x80"))

    def test_physical_report_and_exact_layouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.db"
            with RealizationRecord(path) as r:
                t = r.transaction(actor="test", reason="unicode, repeated text and history")
                f = t.fragment("α😀 reusable material " * 128)
                c = t.composition([Placement.slice(f, 0, 20)])
                v = t.view([Segment.follow(c)])
                t.commit()
                t = r.transaction(actor="test", reason="capture")
                capture = t.capture(v)
                t.commit()
                t = r.transaction(actor="test", reason="revise")
                t.replace_range(c, 0, 2, "changed")
                t.commit()
                head = r.head
                facts = r._store.base_at(head)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            report = investigate(path)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
            self.assertEqual(set(report["variants"]), set(VARIANTS))
            self.assertGreater(report["logical"]["tuple_occurrences_bytes"],
                               report["logical"]["distinct_tuple_bytes"])
            physical = report["physical"]
            self.assertEqual(physical["database_bytes"],
                             sum(v["bytes"] for v in physical["objects"].values())
                             + physical["unattributed_bytes"])
            for result in report["variants"].values():
                self.assertTrue(result["verified"])
                self.assertEqual(result["page_size"], physical["page_size"])
            with RealizationRecord(path) as r:
                self.assertEqual(r._store.base_at(head), facts)
                self.assertEqual(r.freshness(capture), "stale")
                self.assertTrue(r.search("reusable"))

    def test_counterfeit_layout_fails_full_row_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.db"
            synthetic(path, 4, 40)
            with sqlite3.connect(path) as source, sqlite3.connect(":memory:") as target:
                source.backup(target)
                _build(source, target, "compressed_history")
                verify_layout(source, target, "compressed_history")
                # Delete an index row, preserving all authoritative facts.
                row = target.execute("SELECT * FROM packed_access_entry LIMIT 1").fetchone()
                target.execute("DELETE FROM packed_access_entry WHERE path=? AND key=? AND row=?", row)
                with self.assertRaisesRegex(ValueError, "access_entry"):
                    verify_layout(source, target, "compressed_history")

    def test_bounded_atom_decompression(self):
        compressed = zlib.compress(b"x" * MAX_COMPRESSED_ATOM_BYTES)
        self.assertEqual(len(_decompress_atom(compressed)), MAX_COMPRESSED_ATOM_BYTES)
        for bad in (compressed + b"extra", compressed[:-1],
                    zlib.compress(b"x" * (MAX_COMPRESSED_ATOM_BYTES + 1))):
            with self.assertRaisesRegex(ValueError, "invalid or oversized"):
                _decompress_atom(bad)

    def test_empty_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.db"
            with RealizationRecord(path):
                pass
            report = investigate(path)
            self.assertEqual(report["logical"]["commit_log"]["commits"], 0)
            self.assertTrue(all(v["verified"] for v in report["variants"].values()))


if __name__ == "__main__":
    unittest.main()
