"""Dogfood the actual project record and the native journal transport."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from luria_substrate import Placement, RealizationRecord, Segment, StaleHead
from luria_substrate.journal import Journal, JournalError, entries
from luria_substrate.project_record import check, resolve, main

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / "transactions"
        self.directory.mkdir()

    def test_roundtrip_native_transaction_and_capture(self):
        with Journal(self.directory) as j:
            r = j.record
            tx = r.transaction(actor="test", reason="create view")
            f = tx.fragment("hello world", authors=["Alice"])
            c = tx.composition([Placement.slice(f, 0, 11)])
            v = tx.view([Segment.follow(c)])
            j.append(tx)
            tx = r.transaction(actor="test", reason="capture")
            capture = tx.capture(v)
            j.append(tx)
            tx = r.transaction(actor="test", reason="edit")
            tx.replace_range(c, 0, 5, "goodbye")
            j.append(tx)
            facts = r._store.base_at(r.head)
            commits = tuple(r._store.db.execute("SELECT * FROM commits ORDER BY revision"))
            manifest = r.capture_manifest(capture)
            digest = j.digest
        with Journal(self.directory) as j:
            r = j.record
            self.assertEqual(r._store.base_at(r.head), facts)
            self.assertEqual(tuple(r._store.db.execute("SELECT * FROM commits ORDER BY revision")), commits)
            self.assertEqual(r.capture_manifest(capture), manifest)
            self.assertEqual(r.preview(v).text, "goodbye world")
            self.assertEqual(r.realize(capture).text, "hello world")
            self.assertEqual(r.freshness(capture), "stale")
            self.assertEqual(j.digest, digest)
            dest = self.directory.parent / "record.db"
            j.materialize(dest)
            with self.assertRaises(FileExistsError):
                j.materialize(dest)
        with RealizationRecord(dest) as r:
            self.assertEqual(r._store.base_at(r.head), facts)
            self.assertIn(capture, {h.target for h in r.search("hello")})
            self.assertEqual(r.freshness(capture), "stale")

    def test_concurrent_append_rejected_and_parent_tampering_detected(self):
        with Journal(self.directory) as a, Journal(self.directory) as b:
            t1 = a.record.transaction(actor="a", reason="first")
            t1.create()
            t2 = b.record.transaction(actor="b", reason="competing")
            t2.create()
            a.append(t1)
            with self.assertRaises(StaleHead):
                b.append(t2)
            t = a.record.transaction(actor="a", reason="second")
            t.create()
            a.append(t)
        first = self.directory / "000001.json"
        first.write_bytes(first.read_bytes() + b"\n")
        with self.assertRaisesRegex(JournalError, "parent"):
            Journal(self.directory)

    def test_veto_and_forged_operation(self):
        def veto(r):
            raise JournalError("policy veto")
        with Journal(self.directory, validate=veto) as j:
            t = j.record.transaction(actor="test", reason="rejected")
            t.create()
            with self.assertRaisesRegex(JournalError, "policy veto"):
                j.append(t)
            self.assertEqual(j.record.head, 0)
            self.assertEqual(entries(self.directory), [])
        with Journal(self.directory) as j:
            t = j.record.transaction(actor="test", reason="valid")
            t.create()
            j.append(t)
        path = self.directory / "000001.json"
        data = json.loads(path.read_text())
        data["commands"][0]["operation"] = "erase-history"
        path.write_text(json.dumps(data))
        with self.assertRaises(JournalError):
            Journal(self.directory)


class DogfoodTests(unittest.TestCase):
    def test_record_uses_real_native_queries_and_pinned_provenance(self):
        with Journal(ROOT, validate=check) as j:
            r = j.record
            self.assertGreaterEqual(r.head, 1)
            working = r.preview(resolve(r, "WORKING-CONTEXT"))
            proposals = r.preview(resolve(r, "OPEN-PROPOSALS"))
            self.assertEqual(working.status, "ok")
            self.assertEqual(proposals.status, "ok")
            # The live journal evolves: a specific ADR need not stay Proposed.
            # Compute expected membership independently of the view definitions.
            active = resolve(r, "Active")
            provisional = {resolve(r, "Proposed"), resolve(r, "Deferred")}
            governing_types = {resolve(r, code) for code in ("PRINCIPLE", "GUIDELINE", "DECISION")}
            entry_types = governing_types | {resolve(r, code) for code in ("OBSERVATION", "QUESTION")}
            expected_working, expected_proposals = set(), set()
            for oid, kind in r.facts("identity"):
                if kind != "composition":
                    continue
                data = r.get(oid).data
                if data["withdrawn"]:
                    continue
                if data["type_id"] in governing_types and data["standing"] == active:
                    expected_working.add(oid)
                if data["type_id"] in entry_types and data["standing"] in provisional:
                    expected_proposals.add(oid)
            for preview, expected in ((working, expected_working), (proposals, expected_proposals)):
                members = [m for q in preview.manifest["queries"].values() for m in q["members"]]
                self.assertEqual(set(members), expected)
                self.assertEqual(len(members), len(expected))
            # ADR-008's original proposal is historical evidence, not a
            # constraint on its present standing.
            history = r.history(resolve(r, "ADR-008"))
            self.assertEqual(history[0].data["standing"], resolve(r, "Proposed"))
            sources = {oid for _, oid in r.lookup("type_members", (resolve(r, "SOURCE"),))}
            source_locator = resolve(r, "source-locator")
            locators = [r.get(oid).data["properties"][source_locator] for oid in sources]
            for repo in ("luria", "Nucleation", "anthology-of-the-sota"):
                self.assertTrue(any(f"/dmarx/{repo}/blob/" in url for url in locators))
            self.assertTrue(r.search("counterfeit", kind="composition"))
            self.assertFalse(r.findings())

    def test_governing_proposal_promotion_and_guard_sabotage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "transactions"
            shutil.copytree(ROOT, root)
            with Journal(root, validate=check) as j:
                r = j.record
                base_head = r.head
                def stage(code, condition=True, source=True):
                    t = r.transaction(actor="test", reason="dogfood proposal")
                    text = "\n## Distinct test policy\n\nTest only.\n"
                    f = t.fragment(text)
                    oid = t.composition([Placement.slice(f, 0, len(text))], code=code,
                        type_id=resolve(r, "GUIDELINE"), standing=resolve(r, "Proposed"),
                        properties={resolve(r, "promotion-condition"): "Owner review"} if condition else {})
                    if source:
                        t.relate(oid, resolve(r, "origin"), resolve(r, "LU-DP-005"))
                    return t, oid
                t, _ = stage("GL-TEST-BAD", condition=False)
                with self.assertRaisesRegex(JournalError, "promotion-condition"):
                    j.append(t)
                t, _ = stage("GL-TEST-NO-SOURCE", source=False)
                with self.assertRaisesRegex(JournalError, "origin or evidence"):
                    j.append(t)
                self.assertEqual(r.head, base_head)
                # A successful but empty view is the cheapest counterfeit:
                # it must not pass merely because evaluation returned "ok".
                t = r.transaction(actor="test", reason="sabotage context")
                t.revise_view(resolve(r, "WORKING-CONTEXT"), [])
                with self.assertRaisesRegex(JournalError, "query membership"):
                    j.append(t)
                self.assertEqual(r.head, base_head)
                t, oid = stage("GL-TEST")
                j.append(t)
                self.assertIn("Distinct test policy", r.preview(resolve(r, "OPEN-PROPOSALS")).text)
                self.assertNotIn("Distinct test policy", r.preview(resolve(r, "WORKING-CONTEXT")).text)
                t = r.transaction(actor="test-owner", reason="simulate explicit owner review")
                t.revise(oid, standing=resolve(r, "Active"))
                j.append(t)
                self.assertIn("Distinct test policy", r.preview(resolve(r, "WORKING-CONTEXT")).text)
                self.assertNotIn("Distinct test policy", r.preview(resolve(r, "OPEN-PROPOSALS")).text)
            with Journal(root, validate=check) as j:
                self.assertEqual(j.record.head, base_head + 2)
                self.assertIn("Distinct test policy", j.record.preview(resolve(j.record, "WORKING-CONTEXT")).text)

    def test_cli_context_and_show(self):
        for args, expected in (
            (["publish", "PUB-RECORD", "--stdout"], "PROPOSED / DEFERRED"),
            (["show", "DP-004"], "NU-DP-004"),
            (["search", "counterfeit"], "DP-004"),
            (["check"], "journal_digest"),
        ):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                main(["--journal", str(ROOT), *args])
            self.assertIn(expected, output.getvalue())


if __name__ == "__main__":
    unittest.main()
