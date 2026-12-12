"""Project migration evidence harness; runs against a pinned Git checkout."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from luria_substrate.journal import Journal, entries, stage_entry
from luria_substrate.journal_migration import migrate_journal
from luria_substrate import RealizationRecord
from luria_substrate.columnar import rows, logical_digest
from luria_substrate.project_record import check

def git(*args):
    return subprocess.check_output(["git",*args])

def emit(event):
    print("MIGRATION_TIMING "+json.dumps(event),flush=True)

def provenance(source):
    start=perf_counter()
    result={}
    for e in entries(source):
        path=e.path.as_posix()
        # Select earliest reachable commit containing the exact current bytes.
        for commit in git("log","--format=%H","--reverse","HEAD","--",path).decode().splitlines():
            try:
                raw=git("show",f"{commit}:{path}")
            except subprocess.CalledProcessError:
                continue
            if hashlib.sha256(raw).hexdigest()==e.digest:
                timestamp=git("show","-s","--format=%cI",commit).decode().strip()
                from datetime import datetime,timezone
                result[e.digest]={"commit":commit,"committed_at":datetime.fromisoformat(timestamp).astimezone(timezone.utc).isoformat().replace("+00:00","Z"),"path":path}
                break
    emit({"phase":"git_provenance","seconds":perf_counter()-start,"matched":len(result)})
    return result

def compare(source,target,storage):
    a,b=entries(source),entries(target)
    with RealizationRecord(storage=storage) as x, RealizationRecord(storage=storage) as y:
        for old,new in zip(a,b):
            for r,e,arm in ((x,old,"original"),(y,new,"migrated")):
                start=perf_counter()
                tx=stage_entry(r,e.data)
                staged=perf_counter()
                tx.commit()
                emit({"phase":"replay","arm":arm,"storage":storage,"sequence":r.head,"id":e.transaction_id,"commands":len(e.data["commands"]),"stage_seconds":staged-start,"commit_seconds":perf_counter()-staged})
            start=perf_counter()
            assert x._store.base_at(x.head)==y._store.base_at(y.head)
            assert list(x._store.db.execute("SELECT * FROM commits ORDER BY revision"))==list(y._store.db.execute("SELECT * FROM commits ORDER BY revision"))
            # Exact logical tables include revision payloads, events, current
            # queries, views, immutable captures, and documentation metadata.
            left,right=rows(x,documents=[]),rows(y,documents=[])
            assert left==right,(storage,x.head)
            for term in ("history","record","ontology","counterfeit"):
                assert x.search(term)==y.search(term),(storage,x.head,term)
            emit({"phase":"historical_equivalence","storage":storage,"sequence":x.head,"seconds":perf_counter()-start})
        check(x)
        check(y)
        return logical_digest(rows(x))

def main():
    source=Path("record/transactions")
    out=Path(sys.argv[1])
    out.mkdir()
    original=entries(source)
    assert len(original)==87
    metadata=provenance(source)
    assert len(metadata)==len(original),"missing exact Git provenance"
    mapping=migrate_journal(source,out/"migrated",provenance=metadata,timing=emit)
    assert mapping==migrate_journal(source,out/"repeat",provenance=metadata)
    (out/"crosswalk.json").write_text(json.dumps({"source_commit":git("rev-parse","HEAD").decode().strip(),"source_digest":original[-1].digest,"entries":mapping},indent=2))
    digests={}
    for storage in ("json","compact","interned"):
        digests[storage]=compare(source,out/"migrated",storage)
        # Uninterleaved full replay provides a separate whole-process sample.
        for arm,directory in (("original",source),("migrated",out/"migrated")):
            start=perf_counter()
            with Journal(directory,validate=check,storage=storage,timing=lambda e:emit(dict(e,arm=arm,storage=storage,mode="full"))) as j:
                emit({"phase":"full_replay","arm":arm,"storage":storage,"seconds":perf_counter()-start})
                start=perf_counter()
                dest=out/f"{arm}-{storage}.sqlite"
                j.materialize(dest)
                emit({"phase":"materialize","arm":arm,"storage":storage,"seconds":perf_counter()-start,"bytes":dest.stat().st_size})
    assert len(set(digests.values()))==1,digests
    assert [e.digest for e in entries(source)]==[e.digest for e in original]
    print("MIGRATION_EQUIVALENCE "+json.dumps(digests),flush=True)

if __name__=="__main__":
    main()
