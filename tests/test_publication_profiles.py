import json
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate import Placement, Segment
from luria_substrate.journal import Journal, JournalError
from luria_substrate.project_record import check, resolve
from luria_substrate.publication import verify_bundle
from luria_substrate.publication_profiles import select, FIELD
from project.publication import publish

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


class ProfileTests(unittest.TestCase):
    def test_selection_and_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            with Journal(ROOT, validate=check) as j:
                r = j.record
                c = select(r, resolve(r, "PUB-CONTRIBUTOR"))
                s = select(r, resolve(r, "PUB-INTERCHANGE"))
                self.assertIn("Keep the repository organized", c.text)
                self.assertIn("Keep the repository organized", s.text)
                self.assertNotIn("OBS-024", c.text)
                self.assertIn("OBS-024", s.text)
                self.assertNotEqual(c.metadata["selection_digest"], s.metadata["selection_digest"])
                from project.publication import context_text
                self.assertLess(len(c.text.encode()), len(context_text(r).encode()))
            publish(ROOT, "PUB-INTERCHANGE", destination=p/"a")
            publish(ROOT, "PUB-INTERCHANGE", destination=p/"b")
            self.assertEqual({x.name:x.read_bytes() for x in (p/"a").iterdir()},
                             {x.name:x.read_bytes() for x in (p/"b").iterdir()})
            m = verify_bundle(p/"a")
            self.assertEqual(m["profile"], s.metadata)
            self.assertEqual((p/"a"/"context.txt").read_text(), s.text)
            from html import escape
            self.assertIn(escape(s.text, quote=True), (p/"a"/"index.html").read_text())

    def test_unrelated_observation_scope_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)/"record"
            shutil.copytree(ROOT,d)
            with Journal(d,validate=check) as j:
                r=j.record
                oid=resolve(r,"PUB-INTERCHANGE")
                start=select(r,oid)
                tx=r.transaction(actor="test",reason="unrelated observation")
                f=tx.fragment("\n## Irrelevant fixture\n\nNot selected.\n")
                tx.composition([Placement.slice(f,0,len("\n## Irrelevant fixture\n\nNot selected.\n"))],
                               code="OBS-PROFILE-FIXTURE",type_id=resolve(r,"OBSERVATION"),standing=resolve(r,"Active"))
                j.append(tx)
                self.assertEqual(select(r,oid).metadata["selection_digest"],start.metadata["selection_digest"])
                tx=r.transaction(actor="test",reason="edit selected observation")
                tx.replace_range(resolve(r,"OBS-024"),len(r.realize(resolve(r,"OBS-024")).text),len(r.realize(resolve(r,"OBS-024")).text),"Selected edit.\n")
                j.append(tx)
                edited=select(r,oid)
                self.assertIn("Selected edit.",edited.text)
                self.assertNotEqual(edited.metadata["selection_digest"],start.metadata["selection_digest"])
                field=resolve(r,FIELD)
                spec=r.get(oid).data["properties"][field]
                tx=r.transaction(actor="test",reason="unknown renderer")
                tx.revise(oid,properties={field:{**spec,"renderers":["python-eval"]}})
                with self.assertRaisesRegex(JournalError,"renderer"):
                    j.append(tx)
                tx=r.transaction(actor="test",reason="bounded selection")
                tx.revise(oid,properties={field:{**spec,"max_bytes":1}})
                j.append(tx)
                with self.assertRaisesRegex(JournalError,"byte budget"):
                    select(r,oid)
            with self.assertRaisesRegex(JournalError,"byte budget"):
                publish(d,"PUB-INTERCHANGE",destination=Path(tmp)/"failed")
            self.assertFalse((Path(tmp)/"failed").exists())

    def test_blocked_evidence_and_pinned_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)/"record"
            shutil.copytree(ROOT,d)
            with Journal(d,validate=check) as j:
                r=j.record
                oid=resolve(r,"PUB-INTERCHANGE")
                original=select(r,oid)
                tx=r.transaction(actor="test",reason="isolated evidence fixture")
                text="\n## Isolated evidence fixture\n\nA pinned selection.\n"
                f=tx.fragment(text)
                evidence=tx.composition([Placement.slice(f,0,len(text))],code="OBS-PIN-FIXTURE",
                    type_id=resolve(r,"OBSERVATION"),standing=resolve(r,"Active"))
                j.append(tx)
                view=r.get(original.metadata["definition"]["evidence_view"])
                tx=r.transaction(actor="test",reason="pin selected evidence")
                tx.revise_view(view.id,[Segment.pin(evidence,r.get(evidence).number)])
                j.append(tx)
                pinned=select(r,oid)
                tx=r.transaction(actor="test",reason="withdraw selected historical evidence")
                tx.withdraw(evidence)
                j.append(tx)
                self.assertEqual(select(r,oid).text,pinned.text)
                tx=r.transaction(actor="test",reason="follow withdrawn evidence")
                tx.revise_view(view.id,[Segment.follow(evidence)])
                j.append(tx)
                with self.assertRaisesRegex(JournalError,"blocked publication"):
                    select(r,oid)


    def test_byte_budget_is_native_policy_not_a_hardcoded_ceiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "record"
            shutil.copytree(ROOT, directory)
            with Journal(directory, validate=check) as j:
                r = j.record
                oid = resolve(r, "PUB-INTERCHANGE")
                field = resolve(r, FIELD)
                original = r.get(oid).data["properties"][field]
                for bad in (0, -1, True, 1.5, "65536"):
                    with self.subTest(budget=bad):
                        tx = r.transaction(actor="test", reason="invalid byte budget")
                        tx.revise(oid, properties={field: {**original, "max_bytes": bad}})
                        with self.assertRaisesRegex(JournalError, "positive integer"):
                            j.append(tx)
                # The previous implementation rejected budgets over 1 MiB.
                # The native author may choose a larger limit without a code change.
                budget = 2 * 1024 * 1024
                tx = r.transaction(actor="test", reason="larger authored budget")
                tx.revise(oid, properties={field: {**original, "max_bytes": budget}})
                j.append(tx)
                result = select(r, oid)
                self.assertEqual(result.metadata["definition"]["max_bytes"], budget)
                self.assertLessEqual(result.metadata["utf8_bytes"], budget)
