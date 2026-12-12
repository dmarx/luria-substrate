"""Read-only inventory and bounded reviewed sequential reconciliation.

Inventory compares against an unchanged destination. Sequential review compares
against the advancing candidate, using each actual source parent. The first
application subset is deliberately limited to plain entities and code edits.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile
from uuid import NAMESPACE_URL, uuid5

from .journal import Journal, JournalError, entries, stage_entry, _stage, legacy_identity
from .interchange import _identities, _entry_bytes, _seal
from .native import canonical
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



# A receipt's address depends on the original transaction identity, not its
# representation digest or local ordinal. No automatic receipt translation.
def _lineage_receipt_id(transaction_id):
    return str(uuid5(NAMESPACE_URL, "luria-lineage-receipt:" + transaction_id))


def _plain_entity(revision):
    if revision is None:
        return True
    d = revision.data
    return (revision.kind == "entity"
            and set(d) == {"code", "type_id", "standing", "properties",
                          "relation", "withdrawn", "successors"}
            and d["type_id"] is None and d["standing"] is None
            and d["properties"] == {} and d["relation"] is None
            and not d["withdrawn"] and d["successors"] == [])


def _supported(command, before, after):
    # Do not infer the meaning of arbitrary JSON, revision pins, captures,
    # annotations, type edits or references from UUID spelling.
    return (_plain_entity(before) and _plain_entity(after)
            and (command["operation"] == "create" and command["kind"] == "entity"
                 or command["operation"] == "revise" and set(command["data"]) == {"code"}))


def _valid_disposition(original, disposition):
    if (type(disposition) is not dict
            or set(disposition) != {"id", "action", "reason", "command", "conflicts"}
            or disposition["id"] != original["id"]
            or type(disposition["reason"]) is not str or not disposition["reason"].strip()
            or type(disposition["conflicts"]) is not list
            or any(type(x) is not str for x in disposition["conflicts"])):
        return False
    action, command = disposition["action"], disposition["command"]
    if action == "omit":
        return command is None
    if action == "apply":
        return command == original and not disposition["conflicts"]
    if action == "replace" and type(command) is dict and type(command.get("data")) is dict:
        return (original["operation"] in ("create", "revise")
                and "code" in command["data"]
                and command == {**original, "data": {**original["data"],
                                                    "code": command["data"]["code"]}})
    return False


def _receipt(journal, entry):
    oid = _lineage_receipt_id(entry.transaction_id)
    rev = journal.record.get(oid)
    if rev is None:
        return None
    try:
        payload = json.loads(rev.data["text"]["content"])
        integration = journal._entries[rev.commit - 1]
        commands = integration.data["commands"]
        receipt_command = next(c for c in commands if c["id"] == oid)
        original = entry.data["commands"]
        dispositions = payload["dispositions"]
        retained = [d["command"] for d in dispositions if d["command"] is not None]
        source = entry.data
        parent_id = (source.get("parent_id") if source["format"] == 2 else
                     legacy_identity(source["parent"]) if source["parent"] else None)
        review = payload["review_snapshot"]
        sealed = _seal({k: v for k, v in review.items() if k != "sha256"})
        if (rev.kind != "fragment" or rev.number != 1 or rev.data["withdrawn"]
                or payload["format"] != 1 or payload["source_id"] != entry.transaction_id
                or payload["source_digest"] != entry.digest
                or payload["source_entry"] != _entry_bytes(entry)
                or payload["source_revision"] != source["expected_head"] + 1
                or payload["source_parent_id"] != parent_id
                or payload["source_recorded_at"] != source.get("recorded_at")
                or payload["source_actor"] != source["actor"]
                or payload["source_reason"] != source["reason"]
                or review != sealed or payload["review"] != review["sha256"]
                or review["kind"] != "lineage-review" or review["format"] != 1
                or review["disposition"] != "requires-review" or review["receipt"] is not None
                or review["source"]["digest"] != entry.digest
                or review["source"]["transaction_id"] != entry.transaction_id
                or review["source"]["revision"] != payload["source_revision"]
                or review["target_head"] != payload["target_head"]
                or review["target_digest"] != payload["target_digest"]
                or review["target_id"] != _identity(journal._entries, rev.commit - 1)
                or [c["id"] for c in review["commands"]] != [c["id"] for c in original]
                or any(d["conflicts"] != report["conflicts"]
                       or (d["action"] == "replace" and not report["can_replace"])
                       for d, report in zip(dispositions, review["commands"]))
                or payload["reviewer"] != integration.data["actor"]
                or payload["target_head"] != rev.commit - 1
                or payload["target_digest"] != integration.data["parent"]
                or receipt_command["operation"] != "create"
                or receipt_command["kind"] != "fragment"
                or [d["id"] for d in dispositions] != [c["id"] for c in original]
                or not all(_valid_disposition(c, d) for c, d in zip(original, dispositions))
                or retained != [c for c in commands if c["id"] != oid]):
            raise ValueError("receipt binding differs")
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, AttributeError) as exc:
        raise JournalError("lineage receipt identity is occupied or conflicts with source representation") from exc
    return {"source_id": entry.transaction_id, "source_digest": entry.digest,
            "destination_revision": rev.commit, "destination_id": integration.transaction_id,
            "destination_digest": integration.digest,
            "destination_recorded_at": integration.data.get("recorded_at"),
            "dispositions": dispositions}


def _lease(journal):
    chain = entries(journal.directory)
    if (journal.record.head != len(journal._entries)
            or [e.digest for e in chain] != [e.digest for e in journal._entries]):
        raise StaleHead("destination changed; reopen and review")
    return chain


def review_transaction(journal, source_directory, revision, *, reviewed_translations=()):
    """Return a deterministic sealed review for one source transaction.

    Previous source suffix entries must have receipts. The source is replayed
    independently at its actual parent; destination is the current candidate.
    No writes. A review is not authorization or a full-lineage atomic plan.
    """
    local = _lease(journal)
    chain = entries(source_directory)
    if type(revision) is not int or not 1 <= revision <= len(chain):
        raise JournalError("unknown source revision")
    common = common_ancestry(local, chain, reviewed_translations=reviewed_translations)
    entry = chain[revision - 1]
    review = {"format": 1, "kind": "lineage-review",
              "source_head": len(chain), "source_tip": _tip(chain),
              "source": _summary(entry, revision, chain), "common_head": common,
              "target_head": len(local), "target_digest": _tip(local),
              "target_id": _identity(local, len(local)), "commands": [], "receipt": None,
              "disposition": "requires-review"}
    # Validate the entire source, not merely a syntactically valid prefix.
    with Journal(source_directory) as source:
        if source.digest != _tip(chain):
            raise StaleHead("source changed during review")
        omitted_creations = set()
        reviewed_destination_revision = common
        for i, prior in enumerate(chain[common:revision - 1], common + 1):
            receipt = _receipt(journal, prior)
            if receipt is None:
                raise JournalError(f"source transaction {i} has no reviewed disposition")
            if receipt["destination_revision"] <= reviewed_destination_revision:
                raise JournalError("source receipts out of integration order")
            reviewed_destination_revision = receipt["destination_revision"]
            for original, d in zip(prior.data["commands"], receipt["dispositions"]):
                if original["operation"] == "create" and d["action"] == "omit":
                    omitted_creations.add(original["id"])
        if revision <= common:
            review["disposition"] = "already-represented"
        elif (receipt := _receipt(journal, entry)) is not None:
            if receipt["destination_revision"] <= reviewed_destination_revision:
                raise JournalError("source receipts out of integration order")
            review["disposition"] = "already-accounted"
            review["receipt"] = receipt
        else:
            for command in entry.data["commands"]:
                oid = command["id"]
                before = source.record.at(oid, revision - 1)
                after = source.record.at(oid, revision)
                target = journal.record.get(oid)
                conflicts = []
                supported = _supported(command, before, after)
                if not supported:
                    conflicts.append("unsupported-payload")
                if oid in omitted_creations:
                    conflicts.append("omitted-source-creation")
                if _changed(before, target) or (before and target and before.number != target.number):
                    conflicts.append("identity-collision" if before is None else
                                     "missing-local-object" if target is None else "changed-object")
                code = after.data["code"]
                owner = journal.record.resolve(code) if code else None
                if owner is not None and owner != oid:
                    conflicts.append("code-collision")
                if not _plain_entity(target):
                    conflicts.append("unsupported-target")
                review["commands"].append({"id": oid, "operation": command["operation"],
                    "source_before": before.number if before else None,
                    "source_after": after.number, "local_revision": target.number if target else None,
                    "conflicts": conflicts,
                    "can_replace": supported and _plain_entity(target) and oid not in omitted_creations
                        and ((command["operation"] == "create" and target is None)
                             or (command["operation"] == "revise" and target is not None))})
    if [e.digest for e in entries(source_directory)] != [e.digest for e in chain]:
        raise StaleHead("source changed during review")
    _lease(journal)
    return _seal(review)


def apply_transaction(journal, source_directory, review, *, actor, resolutions=None,
                      reviewed_translations=(), recorded_at=None):
    """Apply one explicitly reviewed step, with an immutable source receipt.

    Clean plain-entity commands are retained; conflicts require an omission
    rationale or a replacement code where supported. Other payloads can only
    be omitted in this bounded pilot. Use a disposable candidate journal.
    """
    _lease(journal)
    if (type(review) is not dict or review.get("target_head") != journal.record.head
            or review.get("target_digest") != journal.digest):
        raise StaleHead("destination changed since lineage review")
    revision = review["source"]["revision"]
    current = review_transaction(journal, source_directory, revision,
                                 reviewed_translations=reviewed_translations)
    if review != current:
        raise StaleHead("source or reviewed disposition changed")
    resolutions = {} if resolutions is None else resolutions
    if current["disposition"] != "requires-review":
        if resolutions:
            raise JournalError("already accounted transaction cannot be resolved again")
        return current
    if type(resolutions) is not dict:
        raise JournalError("resolutions must map command IDs")
    reports = {c["id"]: c for c in current["commands"]}
    required = {oid for oid, c in reports.items() if c["conflicts"]}
    if not required <= resolutions.keys() or not resolutions.keys() <= reports.keys():
        raise JournalError("explicit resolutions required for every conflict")
    chain = entries(source_directory)
    entry = chain[revision - 1]
    if _tip(chain) != current["source_tip"] or entry.digest != current["source"]["digest"]:
        raise StaleHead("source changed since lineage review")
    dispositions = []
    tx = journal.record.transaction(actor=actor, reason="Apply reviewed lineage transaction " + entry.transaction_id,
                                    expected_head=current["target_head"])
    for original in entry.data["commands"]:
        oid = original["id"]
        report = reports[oid]
        decision = resolutions.get(oid)
        command = original
        action = "apply"
        reason = "Reviewed unchanged plain-entity command"
        if decision is not None:
            if (type(decision) is not dict or type(decision.get("reason")) is not str
                    or not decision["reason"].strip()):
                raise JournalError("resolution needs attributable reason")
            reason = decision["reason"]
            if set(decision) == {"action", "reason"} and decision["action"] == "omit":
                action, command = "omit", None
            elif (set(decision) == {"action", "reason", "code"} and decision["action"] == "replace-code"
                  and report["can_replace"]):
                action = "replace"
                command = {**original, "data": {**original["data"], "code": decision["code"]}}
            else:
                raise JournalError("unsupported lineage resolution")
        elif report["conflicts"]:
            raise JournalError("unresolved lineage conflict")
        if command is not None:
            _stage(tx, command)
        dispositions.append({"id": oid, "action": action, "reason": reason,
                             "command": command, "conflicts": report["conflicts"]})
    payload = {"format": 1, "source_id": entry.transaction_id, "source_digest": entry.digest,
               "source_entry": _entry_bytes(entry), "source_revision": revision,
               "source_parent_id": current["source"]["parent_id"],
               "source_recorded_at": current["source"]["recorded_at"],
               "source_actor": entry.data["actor"], "source_reason": entry.data["reason"],
               "reviewer": actor, "target_head": current["target_head"],
               "target_digest": current["target_digest"], "review": current["sha256"],
               "review_snapshot": current,
               "dispositions": dispositions}
    tx.fragment(canonical(payload), object_id=_lineage_receipt_id(entry.transaction_id))
    if [e.digest for e in entries(source_directory)] != [e.digest for e in chain]:
        raise StaleHead("source changed before application")
    journal.append(tx, recorded_at=recorded_at)
    return _receipt(journal, entry)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("local")
    p.add_argument("source")
    args=p.parse_args()
    print(json.dumps(inventory(args.local,args.source),indent=2,sort_keys=True))


if __name__ == "__main__":
    main()
