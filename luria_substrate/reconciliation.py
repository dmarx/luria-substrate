"""Read-only reconciliation pilot for exact shared journal ancestry.

Reports are not executable merge plans. Later source transactions are compared
against their own source parents and the unchanged destination, not a fictional
destination revision with the same ordinal. No implicit conflict resolution.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

from .journal import Journal, JournalError, entries, stage_entry, _hash
from .interchange import _identities, _entry_bytes
from .realization import RealizationRecord
from .kernel import StaleHead


def _state(v):
    return None if v is None else (v.kind, v.data)


def _changed(a, b):
    return _state(a) != _state(b)


def _tip(chain):
    return chain[-1].digest if chain else None


def _identity(chain, index):
    return chain[index - 1].transaction_id if index else None


def fork_history(source_directory, destination, *, transaction_id, expected_digest):
    """Copy a validated historical prefix at a stable ID and reviewed digest.

    None selects the empty prefix. No source or existing destination writes.
    The result is an independent linear journal, not a DAG or SQLite alias.
    """
    chain = entries(source_directory)
    if transaction_id is None:
        head = 0
    else:
        matches = [i for i, entry in enumerate(chain, 1)
                   if entry.transaction_id == transaction_id]
        if len(matches) != 1:
            raise JournalError("unknown fork transaction identity")
        head = matches[0]
    prefix = chain[:head]
    if _tip(prefix) != expected_digest:
        raise StaleHead("fork digest differs from reviewed representation")
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(prefix=".history-fork-", dir=destination.parent) as tmp:
        staged = Path(tmp) / "journal"
        staged.mkdir()
        for e in prefix:
            (staged / e.path.name).write_bytes(_entry_bytes(e).encode("utf-8"))
        with Journal(staged) as candidate:
            if candidate.record.head != head or candidate.digest != expected_digest:
                raise JournalError("fork replay differs")
        if [e.digest for e in entries(source_directory)] != [e.digest for e in chain]:
            raise StaleHead("source changed during fork")
        # Reserve a new destination; never replace a preexisting directory.
        destination.mkdir()
        copied = []
        try:
            for p in sorted(staged.glob("*.json")):
                target = destination / p.name
                with target.open("xb") as out:
                    copied.append(target)
                    with p.open("rb") as inp:
                        shutil.copyfileobj(inp, out)
        except BaseException:
            for p in copied:
                p.unlink()
            destination.rmdir()
            raise
    return {"head": head, "transaction_id": transaction_id, "digest": expected_digest,
            "source_head": len(chain), "source_digest": _tip(chain)}


def _semantic_transaction(chain, index):
    entry = chain[index]
    data = entry.data
    return (_identity(chain, index), data["actor"], data["reason"],
            data["commands"], data.get("recorded_at"))


def common_ancestry(local_chain, source_chain, *, reviewed_translations=()):
    """Find a contiguous prefix; never equate UUIDs or times with integrity.

    Each reviewed translation is an ordered (local digest, source digest)
    pair from separately reviewed evidence. Even explicit pairs cannot
    authorize different commands, original parents, or native times.
    """
    pairs = set()
    for pair in reviewed_translations:
        if (not isinstance(pair, (tuple, list)) or len(pair) != 2
                or any(type(x) is not str or len(x) != 64
                       or any(c not in "0123456789abcdef" for c in x) for x in pair)):
            raise JournalError("invalid reviewed digest translation")
        pairs.add(tuple(pair))
    local_ids = {e.transaction_id: i for i, e in enumerate(local_chain)}
    common = 0
    for i, e in enumerate(source_chain):
        if e.transaction_id not in local_ids:
            continue
        j = local_ids[e.transaction_id]
        other = local_chain[j]
        if _semantic_transaction(local_chain, j) != _semantic_transaction(source_chain, i):
            raise JournalError("conflicting transaction identity")
        if i != j or i != common:
            raise JournalError("shared transaction identity outside common ancestry")
        if other.digest != e.digest:
            if (other.digest, e.digest) not in pairs:
                raise JournalError("unreviewed representation translation")
            # Preserve existing v2 provenance; v1-to-v2 must name the exact
            # old digest, not just claim the same UUID.
            a, z = other.data, e.data
            if a["format"] == z["format"] == 2:
                if a["legacy"] != z["legacy"]:
                    raise JournalError("conflicting transaction provenance")
            elif a["format"] != z["format"]:
                old, new = (other, e) if a["format"] == 1 else (e, other)
                if not new.data["legacy"] or new.data["legacy"]["digest"] != old.digest:
                    raise JournalError("translation does not preserve legacy digest")
            else:
                raise JournalError("unsupported legacy representation translation")
        common += 1
    return common


def _summary(entry, revision, chain):
    return {"revision": revision, "digest": entry.digest, "transaction_id": entry.transaction_id,
            "parent": entry.data["parent"], "parent_id": _identity(chain, revision - 1),
            "recorded_at": entry.data.get("recorded_at"),
            "legacy": entry.data.get("legacy"), "actor": entry.data["actor"],
            "reason": entry.data["reason"]}


def inventory(local_directory, source_directory, *, reviewed_translations=()):
    local_chain = entries(local_directory)
    source_chain = entries(source_directory)
    common = common_ancestry(local_chain, source_chain,
                             reviewed_translations=reviewed_translations)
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
            rows.append({**_summary(e, i, source_chain),
                         "disposition":"requires-review","commands":commands})
        if [e.digest for e in entries(source_directory)] != [e.digest for e in source_chain] or (
                [e.digest for e in entries(local_directory)] != [e.digest for e in local_chain]):
            raise JournalError("source or local history changed during inventory")
        return {"common_head":common,"common_digest":_tip(local_chain[:common]),
                "common_source_digest":_tip(source_chain[:common]),
                "common_transaction_id":_identity(local_chain, common),
                "local_head":len(local_chain),"local_digest":local.digest,
                "source_head":len(source_chain),"source_digest":_tip(source_chain),
                "local_suffix":[_summary(e, i, local_chain)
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
