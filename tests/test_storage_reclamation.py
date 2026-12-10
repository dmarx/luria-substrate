"""Differential checks for the disposable reachability experiment."""
from contextlib import closing
import sqlite3
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate import Placement, RealizationRecord, Segment
from luria_substrate.storage_churn import logical_state
from luria_substrate.storage_reclamation import sweep_backup


def populate(record):
    tx = record.transaction(actor="test", reason="Original material")
    original = "α😀 shared leaf " * 64
    fragment = tx.fragment(original)
    doc = tx.composition([Placement.slice(fragment, 0, len(original))])
    view = tx.view([Segment.follow(doc)])
    tx.commit()
    tx = record.transaction(actor="test", reason="Capture original")
    capture = tx.capture(view)
    tx.commit()
    for value in ("first", "second", "third"):
        tx = record.transaction(actor="test", reason=value)
        tx.replace_range(doc, 0, 1, value)
        tx.commit()
    return doc, capture, original


class ReclamationTests(unittest.TestCase):
    def test_veto_and_copy_preserve_empty_reads_history_and_capture(self):
        for storage in ("compact", "interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as tmp:
                source, target = (Path(tmp) / name for name in ("source.db", "swept.db"))
                with RealizationRecord(source, storage=storage) as record:
                    doc, capture, original = populate(record)
                    before = logical_state(record._store.db)
                    self.assertTrue(record._store.db.execute(
                        "SELECT 1 FROM dependency d WHERE NOT EXISTS ("
                        "SELECT 1 FROM access_entry a WHERE a.path=d.path AND a.key=d.read_key) LIMIT 1"
                    ).fetchone())
                    with closing(sqlite3.connect(target, isolation_level=None)) as copy:
                        record._store.db.backup(copy)
                        counts = copy.execute("SELECT count(*) FROM tuple_pool").fetchone()

                        def veto(db):
                            self.assertLess(db.execute("SELECT count(*) FROM tuple_pool").fetchone(), counts)
                            raise RuntimeError("veto")

                        with self.assertRaisesRegex(RuntimeError, "veto"):
                            sweep_backup(copy, validate=veto)
                        self.assertEqual(copy.execute("SELECT count(*) FROM tuple_pool").fetchone(), counts)
                        self.assertEqual(logical_state(copy), before)
                        removed = sweep_backup(copy)
                        self.assertGreater(removed["tuples"], 0)
                        self.assertEqual(logical_state(copy), before)
                        if storage == "interned":
                            self.assertGreater(removed["atoms"], 0)

                with RealizationRecord(target, storage=storage) as copy:
                    self.assertEqual(copy.realize(capture).text, original)
                    self.assertEqual(copy.freshness(capture), "stale")
                    self.assertEqual(copy.history(doc)[0].number, 1)
                    self.assertTrue(copy.search("third"))
                    tx = copy.transaction(actor="test", reason="Post-sweep write")
                    tx.replace_range(doc, 0, 5, "later")
                    tx.commit()
                    self.assertTrue(copy.search("later"))
                    self.assertFalse(copy.search("third", kind="composition"))
                    self.assertEqual(copy.realize(capture).text, original)
                with RealizationRecord(source, storage=storage) as original_record:
                    self.assertEqual(logical_state(original_record._store.db), before)

    def test_reachable_digest_corruption_is_rejected(self):
        for storage in ("compact", "interned"):
            with self.subTest(storage=storage), RealizationRecord(storage=storage) as record:
                populate(record)
                with closing(sqlite3.connect(":memory:", isolation_level=None)) as copy:
                    record._store.db.backup(copy)
                    table = "tuple_pool" if storage == "compact" else "atom_pool"
                    if storage == "compact":
                        copy.execute("UPDATE tuple_pool SET digest=x'00' WHERE id IN (SELECT row FROM fact)")
                    else:
                        copy.execute("UPDATE atom_pool SET digest=x'00' WHERE kind=2")
                    count = copy.execute(f"SELECT count(*) FROM {table}").fetchone()
                    with self.assertRaisesRegex(ValueError, "digest mismatch|structured leaf"):
                        sweep_backup(copy)
                    self.assertEqual(copy.execute(f"SELECT count(*) FROM {table}").fetchone(), count)

    def test_unknown_tuple_root_schema_is_rejected(self):
        with RealizationRecord(storage="compact") as record:
            populate(record)
            with closing(sqlite3.connect(":memory:", isolation_level=None)) as copy:
                record._store.db.backup(copy)
                copy.execute("CREATE TABLE future_root (handle INTEGER REFERENCES tuple_pool(id))")
                with self.assertRaisesRegex(ValueError, "unexpected tuple reference schema"):
                    sweep_backup(copy)

    def test_digest_collisions_do_not_merge_unequal_reachable_rows(self):
        for storage in ("compact", "interned"):
            with (
                self.subTest(storage=storage),
                patch("luria_substrate.kernel.tuple_digest", return_value=b"collision"),
                patch("luria_substrate.storage_reclamation.tuple_digest", return_value=b"collision"),
                patch("luria_substrate.value_pool.atom_digest", return_value=b"collision"),
                RealizationRecord(storage=storage) as record,
            ):
                populate(record)
                before = logical_state(record._store.db)
                with closing(sqlite3.connect(":memory:", isolation_level=None)) as copy:
                    record._store.db.backup(copy)
                    self.assertGreater(sweep_backup(copy)["tuples"], 0)
                    self.assertEqual(logical_state(copy), before)
