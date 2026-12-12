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
