"""Import a Luria project, optionally compare against its Clingo rules."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from time import perf_counter

from .luria_adapter import open_record, read_project, sync


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("--compare", action="store_true",
                        help="evaluate upstream rules and roll back if parity fails")
    parser.add_argument("--source-cache", type=Path, help="persistent content-verified ingestion cache")
    parser.add_argument("--verify-source", action="store_true", help="compare cached extraction with full upstream facts")
    parser.add_argument("--actor", default="luria-import")
    parser.add_argument("--reason", default="reconcile source fact snapshot")
    args = parser.parse_args()
    start = perf_counter()
    source_stats = None
    if args.source_cache:
        from .source_cache import read_cached
        if args.source_cache.resolve() == args.database.resolve():
            parser.error("source cache and projection must use separate files")
        snapshot, source_stats = read_cached(args.project, args.source_cache, verify=args.verify_source)
    else:
        if args.verify_source:
            parser.error("--verify-source requires --source-cache")
        snapshot = read_project(args.project)
    ingested = perf_counter()
    with open_record(args.database, snapshot.patterns) as db:
        opened = perf_counter()
        result = sync(db, snapshot, actor=args.actor, reason=args.reason,
                      compare=args.compare)
        finished = perf_counter()
        print(json.dumps({
            "commit": asdict(result),
            "facts": len(snapshot.facts),
            "patterns": len(snapshot.patterns),
            "compared": args.compare,
            "source_cache": asdict(source_stats) if source_stats is not None else None,
            "seconds": {"ingest": ingested-start, "open": opened-ingested,
                        "reconcile_and_maintain": finished-opened},
        }, indent=2))


if __name__ == "__main__":
    main()
