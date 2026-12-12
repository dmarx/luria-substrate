"""Verify the installed successor prefix against the frozen archive and manifest.

The archived Git commit is the evidence anchor, not the manifest by itself.
This is a bounded project migration check, not a generic lineage authority.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tempfile

from luria_substrate import RealizationRecord
from luria_substrate.journal import entries, _hash, stage_entry, legacy_identity
from luria_substrate.kernel import FORMATS
from luria_substrate.storage_churn import logical_state

SOURCE_COMMIT = "be024960976f046a03e71f146d70579989c9a78f"
SOURCE_HEAD = 89
SOURCE_DIGEST = "7bfcc8f493e74aabe00d19e785a28e7e55317a0009335afa3864dff5fc1d62cc"
MANIFEST = Path("reports/history-migration-manifest.json")


def git(*args):
    return subprocess.check_output(["git", *args])


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_manifest(source, successor, manifest, git_evidence):
    """Compare exact old and new entries with an independently read source."""
    mapping = manifest["entries"]
    n = manifest["source_head"]
    require(type(n) is int and n > 0 and len(source) == n
            and len(mapping) == n and len(successor) >= n,
            "incomplete crosswalk")
    successor = successor[:n]
    require(source[-1].digest == manifest["source_digest"], "source tip differs")
    require(successor[-1].digest == manifest["successor_digest"], "successor tip differs")
    for seq, (old, new, item) in enumerate(zip(source, successor, mapping), 1):
        require(item["sequence"] == seq and old.digest == item["original_digest"]
                and new.digest == item["migrated_digest"], "entry mapping differs")
        require(old.transaction_id == new.transaction_id == item["id"], "identity differs")
        require(new.data["format"] == 2, "successor format differs")
        for key in ("actor", "reason", "expected_head", "commands"):
            require(old.data[key] == new.data[key], "semantic content differs: " + key)
        require(old.data.get("recorded_at") == new.data["recorded_at"],
                "native recording time differs")
        parent_id = source[seq-2].transaction_id if seq > 1 else None
        require(new.data["parent_id"] == parent_id, "parent identity differs")
        if old.data["format"] == 1:
            require(new.transaction_id == legacy_identity(old.digest), "legacy identity differs")
            require(new.data["legacy"] == {"digest": old.digest, "git": item["git"]},
                    "legacy envelope differs")
            require(item["git"] == git_evidence(old), "Git timestamp evidence differs")
        else:
            require(item["git"] is None and old.data["legacy"] == new.data["legacy"],
                    "existing native provenance differs")
        marker = b'  "commands": ['
        changed = old.path.read_bytes().split(marker, 1)[1] != new.path.read_bytes().split(marker, 1)[1]
        require(type(item["command_encoding_changed"]) is bool
                and item["command_encoding_changed"] == changed, "encoding disposition differs")
    return successor


def evidence(old):
    """Re-read exact Git bytes and committer timestamp using the pinned selection."""
    path = "record/transactions/" + old.path.name
    for commit in git("log", "--format=%H", "--reverse", SOURCE_COMMIT, "--", path).decode().splitlines():
        try:
            raw = git("show", f"{commit}:{path}")
        except subprocess.CalledProcessError:
            continue
        if _hash(raw) == old.digest:
            timestamp = git("show", "-s", "--format=%cI", commit).decode().strip()
            return {"commit": commit, "path": path,
                    "committed_at": datetime.fromisoformat(timestamp).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")}
    raise ValueError("no exact Git evidence")


def replay_equivalence(source, target):
    """Compare every decoded kernel table, commit/time log, search text and findings."""
    counts = {}
    for storage in FORMATS:
        with RealizationRecord(storage=storage) as a, RealizationRecord(storage=storage) as b:
            for seq, (old, new) in enumerate(zip(source, target), 1):
                stage_entry(a, old.data).commit()
                stage_entry(b, new.data).commit()
                left, right = logical_state(a._store.db), logical_state(b._store.db)
                require(left == right, f"{storage} kernel state differs at {seq}")
                require(a.findings() == b.findings() and a.obligations() == b.obligations(),
                        f"{storage} findings or obligations differ at {seq}")
            counts[storage] = len(source)
            print(json.dumps({"storage": storage, "verified_heads": len(source),
                              "tables": sorted(left)}), flush=True)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text())
    require(manifest["source_commit"] == SOURCE_COMMIT
            and manifest["source_head"] == SOURCE_HEAD
            and manifest["source_digest"] == SOURCE_DIGEST,
            "frozen source anchor differs")
    with tempfile.TemporaryDirectory(prefix="history-archive-") as tmp:
        archive = Path(tmp)
        for seq in range(1, SOURCE_HEAD + 1):
            name = f"{seq:06}.json"
            (archive / name).write_bytes(git("show", SOURCE_COMMIT + ":record/transactions/" + name))
        source = entries(archive)
        target = verify_manifest(source, entries(args.journal), manifest, evidence)
        if args.replay:
            counts = replay_equivalence(source, target)
            print("HISTORY_KERNEL_EQUIVALENCE=" + json.dumps(counts), flush=True)
        print(json.dumps({"verified_prefix": len(target), "digest": target[-1].digest}))


if __name__ == "__main__":
    main()
