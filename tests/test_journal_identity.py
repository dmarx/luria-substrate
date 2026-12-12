import tempfile
import unittest
from pathlib import Path
from luria_substrate.journal import Journal, entries, _bytes, _hash, JournalError
from luria_substrate.journal_migration import migrate_journal
from luria_substrate import Placement, Segment

class JournalIdentityTests(unittest.TestCase):
    def test_legacy_migration_and_mixed_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/"source"
            src.mkdir()
            with Journal(src) as j:
                tx=j.record.transaction(actor="fixture",reason="create")
                f=tx.fragment("original")
                c=tx.composition([Placement.slice(f,0,8)])
                v=tx.view([Segment.follow(c)])
                j.append(tx)
                tx=j.record.transaction(actor="fixture",reason="capture")
                cap=tx.capture(v)
                j.append(tx)
                expected=j.record.facts("revision")
                manifest=j.record.capture_manifest(cap)
            parent=None
            for e in entries(src):
                data={k:v for k,v in e.data.items() if k in {"format","parent","expected_head","actor","reason","commands"}}
                data.update(format=1,parent=parent)
                raw=_bytes(data)
                e.path.write_bytes(raw)
                parent=_hash(raw)
            old=entries(src)
            target=root/"migrated"
            mapping=migrate_journal(src,target)
            self.assertEqual(mapping,migrate_journal(src,root/"again"))
            self.assertEqual([e.digest for e in old],[e.digest for e in entries(src)])
            for a,b in zip(old,entries(target)):
                self.assertEqual(a.transaction_id,b.transaction_id)
                self.assertEqual(a.data["commands"],b.data["commands"])
                self.assertIsNone(b.data["recorded_at"])
                self.assertEqual(b.data["legacy"]["digest"],a.digest)
            for directory in (src,target):
                timings=[]
                with Journal(directory,timing=timings.append) as j:
                    self.assertEqual(j.record.facts("revision"),expected)
                    self.assertEqual(j.record.capture_manifest(cap),manifest)
                    self.assertEqual([x["phase"] for x in timings],["ingest","replay","replay"])
                    tx=j.record.transaction(actor="fixture",reason="append")
                    tx.create()
                    j.append(tx)
                e=entries(directory)
                self.assertEqual(e[-1].data["parent_id"],e[-2].transaction_id)
                self.assertTrue(e[-1].data["recorded_at"].endswith("Z"))
            last=entries(target)[-1]
            data=dict(last.data,parent_id=None)
            last.path.write_bytes(_bytes(data))
            with self.assertRaisesRegex(JournalError,"parent identity"):
                entries(target)

    def test_explicit_time_not_used_for_order_and_invalid_time_not_published(self):
        # #86: sequence and parent, not wall-clock order, govern replay.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            times = ["2026-12-11T12:00:00Z", "2026-12-11T12:00:00Z",
                     "2026-12-10T12:00:00.123456Z"]
            with Journal(path) as j:
                for bad in ("2026-12-11", "2026-12-11T12:00:00",
                            "2026-12-11T12:00:00+00:00", "2026-12-11T12:00:00.1234567Z"):
                    tx = j.record.transaction(actor="fixture", reason="invalid")
                    tx.create()
                    with self.assertRaisesRegex(JournalError, "recorded_at"):
                        j.append(tx, recorded_at=bad)
                    self.assertEqual(j.record.head, 0)
                    self.assertFalse(entries(path))
                for timestamp in times:
                    tx = j.record.transaction(actor="fixture", reason="explicit time")
                    tx.create()
                    j.append(tx, recorded_at=timestamp)
            before = [(e.digest, e.data["recorded_at"]) for e in entries(path)]
            self.assertEqual([t for _, t in before], times)
            with Journal(path) as j:
                self.assertEqual(j.record.head, 3)
            self.assertEqual([(e.digest, e.data["recorded_at"]) for e in entries(path)], before)

    def test_materialized_times_copy_checkpoint_and_veto(self):
        # #86: metadata is committed atomically, not inferred from Git or replay.
        from luria_substrate import RealizationRecord
        from luria_substrate.interchange import export_checkpoint, materialize_checkpoint
        from luria_substrate.migration import migrate
        from luria_substrate.columnar import rows
        from luria_substrate.native import InvalidMutation
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "journal"
            path.mkdir()
            time = "2026-12-11T12:00:00.123456Z"
            with Journal(path) as j:
                tx = j.record.transaction(actor="fixture", reason="legacy")
                tx.create()
                j.append(tx, recorded_at=time)
            # Construct an actual format-1 prefix: its native time is unknown.
            e, = entries(path)
            e.path.write_bytes(_bytes({k: e.data[k] for k in
                ("format", "parent", "expected_head", "actor", "reason", "commands")} | {"format": 1}))
            with Journal(path) as j:
                tx = j.record.transaction(actor="fixture", reason="known")
                tx.create()
                j.append(tx, recorded_at=time)
                def veto(candidate):
                    self.assertEqual(candidate.commit_info(3).recorded_at, time)
                    raise InvalidMutation("veto")
                j.validate = veto
                tx = j.record.transaction(actor="fixture", reason="veto")
                tx.create()
                with self.assertRaisesRegex(InvalidMutation, "veto"):
                    j.append(tx, recorded_at=time)
                self.assertEqual(j.record.head, 2)
                self.assertEqual(list(j.record._store.db.execute("SELECT * FROM commit_time")), [(2, time)])
            for storage in ("json", "compact", "interned"):
                db = root / (storage + ".db")
                with Journal(path, storage=storage) as j:
                    self.assertIsNone(j.record.commit_info(1).recorded_at)
                    self.assertEqual(j.record.commit_info(2).recorded_at, time)
                    self.assertEqual([v[-1] for v in rows(j.record, documents=[])["commit"]], [None, time])
                    j.materialize(db)
                with RealizationRecord(db, storage=storage) as restored:
                    self.assertIsNone(restored.commit_info(1).recorded_at)
                    self.assertEqual(restored.commit_info(2).recorded_at, time)
                target = root / (storage + "-copy.db")
                migrate(db, target, storage="interned")
                with RealizationRecord(target, storage="interned") as restored:
                    self.assertEqual(restored.commit_info(2).recorded_at, time)
                cp = root / (storage + "-checkpoint.db")
                materialize_checkpoint(export_checkpoint(path), cp, storage=storage)
                with RealizationRecord(cp, storage=storage) as restored:
                    self.assertEqual(restored.commit_info(2).recorded_at, time)
            # Older physical databases have no commit_time table.
            legacy = root / "legacy.db"
            with RealizationRecord(legacy) as record:
                tx = record.transaction(actor="fixture", reason="old direct commit")
                tx.create()
                tx.commit()
            with sqlite3.connect(legacy) as db:
                db.execute("DROP TABLE commit_time")
            old_copy = root / "old-copy.db"
            migrate(legacy, old_copy)
            for db in (legacy, old_copy):
                with RealizationRecord(db) as record:
                    self.assertIsNone(record.commit_info(1).recorded_at)
                    tx = record.transaction(actor="fixture", reason="explicit direct commit")
                    tx.create()
                    tx.commit(recorded_at=time)
                    self.assertEqual(record.commit_info(2).recorded_at, time)
