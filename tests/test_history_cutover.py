"""Counterfeit checks for the bounded project migration manifest verifier."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from luria_substrate.journal import Journal, entries, _bytes, _hash
from luria_substrate.journal_migration import migrate_journal
from project.verify_history_cutover import verify_manifest


class HistoryCutoverTests(unittest.TestCase):
    def test_reject_incomplete_and_counterfeit_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            with Journal(source) as j:
                tx = j.record.transaction(actor="test", reason="legacy")
                tx.create()
                j.append(tx, recorded_at="2026-12-11T12:00:00Z")
            e, = entries(source)
            original = {k: e.data[k] for k in ("format", "parent", "expected_head",
                                                "actor", "reason", "commands")}
            original["format"] = 1
            e.path.write_bytes(_bytes(original))
            old, = entries(source)
            git = {"commit": "a" * 40, "committed_at": "2026-12-10T12:00:00Z",
                   "path": "record/transactions/000001.json"}
            target = root / "target"
            mapping = migrate_journal(source, target, provenance={old.digest: git})
            new, = entries(target)
            mapping[0].update(git=git, command_encoding_changed=False)
            manifest = {"source_head": 1, "source_digest": old.digest,
                        "successor_digest": new.digest, "entries": mapping}
            verify_manifest([old], [new], manifest, lambda _: git)
            bad = deepcopy(manifest)
            bad["entries"] = []
            with self.assertRaisesRegex(ValueError, "incomplete crosswalk"):
                verify_manifest([old], [new], bad, lambda _: git)

            def counterfeit(data, match):
                # A counterfeit has a valid local hash and a matching edited
                # manifest. It must still fail against independently read evidence.
                new.path.write_bytes(_bytes(data))
                changed, = entries(target)
                bad = deepcopy(manifest)
                bad["successor_digest"] = changed.digest
                bad["entries"][0]["migrated_digest"] = changed.digest
                bad["entries"][0]["git"] = data["legacy"]["git"]
                bad["entries"][0]["command_encoding_changed"] = (
                    old.path.read_bytes().split(b'  "commands": [', 1)[1] !=
                    changed.path.read_bytes().split(b'  "commands": [', 1)[1])
                with self.assertRaisesRegex(ValueError, match):
                    verify_manifest([old], [changed], bad, lambda _: git)

            data = deepcopy(new.data)
            data["legacy"]["git"]["committed_at"] = "2026-12-09T12:00:00Z"
            counterfeit(data, "Git timestamp evidence differs")
            data = deepcopy(new.data)
            data["reason"] = "counterfeit rationale"
            counterfeit(data, "semantic content differs")
