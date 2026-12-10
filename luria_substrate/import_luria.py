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
    parser.add_argument("--actor", default="luria-import")
    parser.add_argument("--reason", default="reconcile source fact snapshot")
    args = parser.parse_args()
    start = perf_counter()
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
            "seconds": {"ingest": ingested-start, "open": opened-ingested,
                        "reconcile_and_maintain": finished-opened},
        }, indent=2))


if __name__ == "__main__":
    main()
