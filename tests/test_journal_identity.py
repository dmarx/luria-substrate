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
