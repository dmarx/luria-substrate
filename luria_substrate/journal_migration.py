"""Deterministic, non-destructive journal envelope migration."""
from pathlib import Path
from time import perf_counter
import tempfile
import os

from .journal import entries, _bytes, _hash, JournalError


def migrate_journal(source, destination, *, provenance=None, timing=None):
    """Convert a frozen format-1 journal, preserving native commands exactly.

    Provenance maps original entry digest to externally verified Git evidence.
    Missing evidence remains null. Destination must not exist.
    """
    start = perf_counter()
    source, destination = Path(source), Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    original = entries(source)
    if any(e.data["format"] != 1 for e in original):
        raise JournalError("migration expects a frozen format-1 source")
    provenance = provenance or {}
    if set(provenance) - {e.digest for e in original}:
        raise JournalError("provenance includes unknown original digest")
    if timing:
        timing({"phase":"migration_ingest","seconds":perf_counter()-start})
    with tempfile.TemporaryDirectory(prefix=".journal-migration-",dir=destination.parent) as tmp:
        stage = Path(tmp)/"journal"
        stage.mkdir()
        crosswalk = []
        parent = parent_id = None
        for e in original:
            start = perf_counter()
            data = dict(e.data, format=2, parent=parent,
                        transaction_id=e.transaction_id, parent_id=parent_id,
                        recorded_at=None, legacy={"digest":e.digest,"git":provenance.get(e.digest)})
            raw = _bytes(data)
            (stage/e.path.name).write_bytes(raw)
            parent, parent_id = _hash(raw), e.transaction_id
            crosswalk.append({"sequence":data["expected_head"]+1,"id":parent_id,
                              "original_digest":e.digest,"migrated_digest":parent})
            if timing:
                timing({"phase":"migration_entry","sequence":data["expected_head"]+1,
                        "seconds":perf_counter()-start})
        start = perf_counter()
        migrated = entries(stage)
        if [e.transaction_id for e in migrated] != [e.transaction_id for e in original]:
            raise JournalError("identity mismatch")
        if [e.digest for e in entries(source)] != [e.digest for e in original]:
            raise JournalError("source changed during migration")
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        # Reserve the destination atomically; never replace another journal.
        destination.mkdir()
        try:
            for e in migrated:
                os.link(e.path,destination/e.path.name)
        except BaseException:
            for p in destination.glob("*.json"):
                p.unlink()
            destination.rmdir()
            raise
        if timing:
            timing({"phase":"migration_verify_publish","seconds":perf_counter()-start})
    return crosswalk
