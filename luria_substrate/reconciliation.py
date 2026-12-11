"""Read-only reconciliation pilot for exact shared journal ancestry.

Reports are not executable merge plans. Later source transactions are compared
against their own source parents and the unchanged destination, not a fictional
destination revision with the same ordinal. No implicit conflict resolution.
"""
from __future__ import annotations

import argparse
import json

from .journal import Journal, JournalError, entries, stage_entry
from .interchange import _identities
from .realization import RealizationRecord


def _state(v):
    return None if v is None else (v.kind, v.data)


def _changed(a, b):
    return _state(a) != _state(b)


def inventory(local_directory, source_directory):
    local_chain = entries(local_directory)
    source_chain = entries(source_directory)
    common = 0
    for a, b in zip(local_chain, source_chain):
        if a.digest != b.digest:
            break
        common += 1
    with Journal(local_directory) as local, RealizationRecord() as source:
        if local.digest != (local_chain[-1].digest if local_chain else None):
            raise JournalError("local history changed during inventory")
        rows = []
        for i, e in enumerate(source_chain, 1):
            before = {c["id"]: source.get(c["id"]) for c in e.data["commands"]}
            stage_entry(source, e.data).commit()
            if i <= common:
                continue
            affected = set(before)
            commands = []
            for c in e.data["commands"]:
                oid = c["id"]
                prior, incoming, target = before[oid], source.get(oid), local.record.get(oid)
                conflicts = []
                if _changed(prior, target):
                    conflicts.append("identity-collision" if prior is None else
                                     "missing-local-object" if target is None else "changed-object")
                code = incoming.data["code"]
                owner = local.record.resolve(code) if code else None
                if owner is not None and owner != oid:
                    conflicts.append("code-collision")
                references = []
                for ref in sorted(set(_identities(incoming.data)) - {oid}):
                    if ref in affected:
                        continue
                    base = source.at(ref, i-1)
                    current = local.record.get(ref)
                    if base is not None and _changed(base, current):
                        references.append({"id":ref,"kind":"missing-reference" if current is None else "changed-reference"})
                if references:
                    conflicts.append("reference-review")
                # A revision-bearing payload needs semantic interpretation.
                # Do not certify compatibility based on UUID scans alone.
                if incoming.kind == "composition" and "realization" in incoming.data:
                    conflicts.append("capture-review")
                commands.append({"id":oid,"operation":c["operation"],"kind":incoming.kind,
                                 "code":code,"source_before":prior.number if prior else None,
                                 "source_after":incoming.number,"local_revision":target.number if target else None,
                                 "same_payload":not _changed(incoming,target),
                                 "conflicts":conflicts,"references":references})
            rows.append({"revision":i,"digest":e.digest,"parent":e.data["parent"],
                         "actor":e.data["actor"],"reason":e.data["reason"],
                         "disposition":"requires-review","commands":commands})
        if [e.digest for e in entries(source_directory)] != [e.digest for e in source_chain] or (
                [e.digest for e in entries(local_directory)] != [e.digest for e in local_chain]):
            raise JournalError("source or local history changed during inventory")
        return {"common_head":common,"common_digest":local_chain[common-1].digest if common else None,
                "local_head":len(local_chain),"local_digest":local.digest,
                "source_head":len(source_chain),"source_digest":source_chain[-1].digest if source_chain else None,
                "local_suffix":[{"revision":i,"digest":e.digest,"reason":e.data["reason"]}
                                for i,e in enumerate(local_chain,1) if i>common],
                "source_suffix":rows,"mode":"read-only; no compatibility or application claims"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("local")
    p.add_argument("source")
    args=p.parse_args()
    print(json.dumps(inventory(args.local,args.source),indent=2,sort_keys=True))


if __name__ == "__main__":
    main()
