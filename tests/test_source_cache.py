import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from datetime import date

from luria_substrate.source_cache import read_cached, pack, unpack


class EncodingTests(unittest.TestCase):
    def test_yaml_types_roundtrip(self):
        meta = {"date": date(2026, 1, 2), "map": {7: True, "x": [None, 2.5]},
                "bytes": b"abc", "tuple": (1, 2)}
        self.assertEqual(unpack(pack(meta)), meta)
        self.assertEqual(list(unpack(pack(meta["map"]))), [7, "x"])
        with self.assertRaises(TypeError):
            pack({1, 2})


@unittest.skipUnless(importlib.util.find_spec("luria"), "requires pinned Luria")
class SourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project"
        self.root.mkdir()
        self.db = Path(self.temp.name) / "cache.db"
        (self.root / "luria.yaml").write_text("""
issue_url: https://example.test/issues/{n}
vocabularies:
  statuses:
    Active: {}
    Proposed: {}
  topics:
    source: TOPIC
schemes:
  TOPIC:
    dir: record/topics.d
    output: docs/topics
    alias: TOPIC-{slug}
    fields:
      status: {vocabulary: statuses}
      slug: {unique: true}
  LIT:
    dir: record/literature.d
    output: docs/literature
    fields:
      published: {required: true}
  SOTA:
    dir: record/practices.d
    output: docs/practices
    fields:
      status: {vocabulary: statuses}
      tags: {vocabulary: topics, many: true}
      published:
        derive: '{published}'
        from: source[0]
    references:
      source: {scheme: LIT, many: true, required: false}
      topic_ref: {scheme: TOPIC, many: true, required: false}
patterns:
  dated:
    match: "(p:SOTA {published: '2020-10-01'})"
""")

    def doc(self, folder, code, extra="", status="Active"):
        path = self.root / f"record/{folder}.d/{code}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nstatus: {status}\ntitle: {code}\n"
                        f"date: 2026-01-01\n{extra}---\n\n# {code}\n\nBody.\n")
        return path

    def read(self):
        return read_cached(self.root, self.db, verify=True)

    def test_reopen_same_size_mtime_deletion_and_rename(self):
        self.doc("topics", "TOPIC-001", "slug: ecology\n")
        a = self.doc("literature", "LIT-001", "published: 2020-10-01\n")
        self.doc("literature", "LIT-002", "published: 2020-10-01\n")
        first, stats = self.read()
        self.assertEqual(stats.extracted, 3)
        again, stats = self.read()
        self.assertEqual(first.facts, again.facts)
        self.assertEqual(stats.parsed, 0)
        self.assertEqual(stats.extracted, 0)
        st = a.stat()
        a.write_text(a.read_text().replace("2020-10-01", "2021-10-01"))
        os.utime(a, ns=(st.st_atime_ns, st.st_mtime_ns))
        _, stats = self.read()
        self.assertEqual(stats.parsed, 1)
        self.assertEqual(stats.extracted, 1)
        a.rename(a.with_name("LIT-003.md"))
        after, stats = self.read()
        self.assertIn(("doc", ("LIT-003", "LIT")), after.facts)
        self.assertNotIn(("doc", ("LIT-001", "LIT")), after.facts)
        self.assertEqual(stats.parsed, 0)
        self.assertEqual(stats.extracted, 1)
        a.with_name("LIT-003.md").unlink()
        after, _ = self.read()
        self.assertNotIn(("doc", ("LIT-003", "LIT")), after.facts)

    def test_cross_document_and_missing_dependency(self):
        self.doc("topics", "TOPIC-001", "slug: ecology\n")
        self.doc("practices", "SOTA-001", "source: [LIT-001]\n")
        before, _ = self.read()
        self.assertFalse(any(c == "value" and r[:2] == ("SOTA-001", "published")
                             for c, r in before.facts))
        lit = self.doc("literature", "LIT-001", "published: '2020-10-01'\n")
        after, stats = self.read()
        self.assertEqual(stats.extracted, 2)
        self.assertIn(("value", ("SOTA-001", "published", 0, "2020-10-01")), after.facts)
        lit.write_text(lit.read_text().replace("2020-10-01", "2021-10-01"))
        after, stats = self.read()
        self.assertEqual(stats.extracted, 2)
        self.assertIn(("value", ("SOTA-001", "published", 0, "2021-10-01")), after.facts)
        lit.unlink()
        after, stats = self.read()
        self.assertNotIn(("value", ("SOTA-001", "published", 0, "2021-10-01")), after.facts)

    def test_alias_and_sourced_vocabulary_change(self):
        topic = self.doc("topics", "TOPIC-001", "slug: ecology\n")
        self.doc("practices", "SOTA-001",
                 "tags: [ecology]\ntopic_ref: [TOPIC-ecology]\n")
        first, _ = self.read()
        self.assertIn(("ref_value", ("SOTA-001", "tags", "TOPIC-001")), first.facts)
        self.assertIn(("ref_value", ("SOTA-001", "topic_ref", "TOPIC-001")), first.facts)
        topic.write_text(topic.read_text().replace("ecology", "botany"))
        after, stats = self.read()
        self.assertEqual(stats.extracted, 2)
        self.assertNotIn(("ref_value", ("SOTA-001", "tags", "TOPIC-001")), after.facts)
        self.assertNotIn(("ref_value", ("SOTA-001", "topic_ref", "TOPIC-001")), after.facts)
        self.doc("topics", "TOPIC-002", "slug: ecology\n")
        after, _ = self.read()
        self.assertIn(("ref_value", ("SOTA-001", "tags", "TOPIC-002")), after.facts)
        self.assertIn(("ref_value", ("SOTA-001", "topic_ref", "TOPIC-002")), after.facts)
