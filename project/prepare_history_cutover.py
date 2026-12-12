"""Prepare an independently reproducible successor journal, never edit source."""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from luria_substrate.journal import entries, _bytes, _hash, Journal, JournalError
from luria_substrate.journal_migration import migrate_journal
from luria_substrate.kernel import FORMATS, commit_times
from luria_substrate.project_record import check
from luria_substrate.columnar import rows, logical_digest
from project.history_migration_evidence import compare

SOURCE_COMMIT = "be024960976f046a03e71f146d70579989c9a78f"
ARCHIVE = "refs/heads/archive/history-pre-v2-89"
SOURCE = Path("record/transactions")


def git(*args):
    return subprocess.check_output(["git", *args])


def evidence(original):
    """Select the first reachable exact-byte Git publication, not native time."""
    result = {}
    for e in original:
        path = e.path.as_posix()
        for commit in git("log", "--format=%H", "--reverse", SOURCE_COMMIT, "--", path).decode().splitlines():
            try:
                raw = git("show", f"{commit}:{path}")
            except subprocess.CalledProcessError:
                continue
            if _hash(raw) == e.digest:
                from datetime import datetime, timezone
                timestamp = git("show", "-s", "--format=%cI", commit).decode().strip()
                result[e.digest] = {
                    "commit": commit,
                    "committed_at": datetime.fromisoformat(timestamp).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                    "path": path,
                }
                break
        if e.digest not in result:
            raise JournalError("missing exact-byte publication evidence")
    return result


def transform(original, metadata, work, name):
    prefix = work / (name + "-prefix")
    prefix.mkdir()
    old = [e for e in original if e.data["format"] == 1]
    assert original[:len(old)] == old
    for e in old:
        shutil.copyfile(e.path, prefix / e.path.name)
    dest = work / name
    crosswalk = migrate_journal(prefix, dest, provenance={e.digest: metadata[e.digest] for e in old})
    parent = entries(dest)[-1].digest
    for e in original[len(old):]:
        data = dict(e.data, parent=parent)
        raw = _bytes(data)
        (dest / e.path.name).write_bytes(raw)
        parent = _hash(raw)
        crosswalk.append({"sequence": data["expected_head"] + 1, "id": e.transaction_id,
                          "original_digest": e.digest, "migrated_digest": parent})
    target = entries(dest)
    assert len(target) == len(original) == len(crosswalk)
    for a, b in zip(original, target):
        assert a.transaction_id == b.transaction_id
        assert b.data["format"] == 2
        assert all(a.data[k] == b.data[k] for k in ("expected_head", "actor", "reason", "commands"))
        assert a.data.get("recorded_at") == b.data["recorded_at"]
        if a.data["format"] == 1:
            assert b.data["legacy"] == {"digest": a.digest, "git": metadata[a.digest]}
        else:
            assert a.data["legacy"] == b.data["legacy"]
            assert a.data["parent_id"] == b.data["parent_id"]
        # Decoded command equality above is the semantic gate. Legacy byte
        # formatting is preserved in the archived source, not promised by the
        # canonical successor encoder. Record every changed command encoding.
        marker = b'  "commands": ['
        changed = a.path.read_bytes().split(marker, 1)[1] != b.path.read_bytes().split(marker, 1)[1]
        crosswalk[b.data["expected_head"]]["command_encoding_changed"] = changed
    return dest, crosswalk


def main():
    work = Path(sys.argv[1])
    work.mkdir()
    original = entries(SOURCE)
    assert len(original) == 89
    for e in original:
        assert git("show", SOURCE_COMMIT + ":" + e.path.as_posix()) == e.path.read_bytes()
    metadata = evidence([e for e in original if e.data["format"] == 1])
    dest, mapping = transform(original, metadata, work, "successor")
    repeat, mapping2 = transform(original, metadata, work, "repeat")
    assert mapping == mapping2
    assert [e.path.read_bytes() for e in entries(dest)] == [e.path.read_bytes() for e in entries(repeat)]
    digests = {}
    for storage in FORMATS:
        digests[storage] = compare(SOURCE, dest, storage)
        with Journal(SOURCE, storage=storage, validate=check) as a, Journal(dest, storage=storage, validate=check) as b:
            assert commit_times(a.record._store.db) == commit_times(b.record._store.db)
            assert rows(a.record) == rows(b.record)
            assert logical_digest(rows(a.record)) == digests[storage]
    assert len(set(digests.values())) == 1
    assert [e.digest for e in entries(SOURCE)] == [e.digest for e in original]
    manifest = {
        "format": 1, "source_commit": SOURCE_COMMIT, "source_archive": ARCHIVE,
        "tool_commit": git("rev-parse", "HEAD").decode().strip(),
        "source_head": len(original), "source_digest": original[-1].digest,
        "successor_digest": entries(dest)[-1].digest,
        "selection": "First reachable Git commit containing exact original entry bytes in reverse Git log order; committer time is a publication proxy, not native time.",
        "verified_logical_digests": digests,
        "entries": [{**v, "git": metadata.get(v["original_digest"])} for v in mapping],
    }
    raw = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    (work / "manifest.json").write_text(raw, encoding="ascii")
    print("CUTOVER_MANIFEST=" + json.dumps(manifest, separators=(",", ":")), flush=True)
    for e in entries(dest):
        header = e.path.read_bytes().split(b'  "commands": [', 1)[0].decode("ascii")
        print("CUTOVER_HEADER=" + json.dumps({"path": e.path.name, "header": header,
                                               "digest": e.digest}), flush=True)
        if mapping[e.data["expected_head"]]["command_encoding_changed"]:
            raw = e.path.read_bytes().decode("ascii")
            for offset in range(0, len(raw), 4000):
                print("CUTOVER_CHUNK=" + json.dumps({"path": e.path.name,
                      "offset": offset, "content": raw[offset:offset+4000]}), flush=True)
    print("CUTOVER_VERIFIED=" + json.dumps({"head": len(original), "digests": digests}), flush=True)


if __name__ == "__main__":
    main()
