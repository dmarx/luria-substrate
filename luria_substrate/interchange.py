"""Portable journal changesets and checkpoints for trusted local review."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import tempfile
from uuid import NAMESPACE_URL, UUID, uuid5

from .journal import (
    Journal, JournalError, _decode_entry, _hash, _stage, _unique, entries, legacy_identity, stage_entry,
)
from .kernel import FORMATS, StaleHead
from .native import InvalidMutation, canonical
from .realization import RealizationRecord


def _seal(data):
    return {**data, "sha256": _hash(canonical(data).encode("ascii"))}


def _open_bundle(bundle, kind, fields):
    if type(bundle) is not dict or set(bundle) != {"format", "kind", "sha256", *fields}:
        raise JournalError(f"invalid {kind} envelope")
    clean = {key: value for key, value in bundle.items() if key != "sha256"}
    if (type(clean["format"]) is not int or clean["format"] != 1 or clean["kind"] != kind
            or _seal(clean)["sha256"] != bundle["sha256"]):
        raise JournalError(f"invalid {kind} version or checksum")


def _entry_bytes(entry):
    raw = entry.path.read_bytes()
    if _hash(raw) != entry.digest:
        raise StaleHead("journal changed during export")
    return raw.decode("utf-8")


def export_changeset(directory, revision):
    """Export one published transaction, anchored to its original parent."""
    chain = entries(directory)
    if type(revision) is not int or not 1 <= revision <= len(chain):
        raise JournalError("unknown source revision")
    entry = chain[revision - 1]
    return _seal({"format": 1, "kind": "changeset", "base_head": revision - 1,
                  "base_digest": entry.data["parent"], "entry": _entry_bytes(entry)})


def export_checkpoint(directory, *, head=None):
    """Export a full journal prefix including the original entry bytes."""
    chain = entries(directory)
    if head is None:
        head = len(chain)
    if type(head) is not int or not 0 <= head <= len(chain):
        raise JournalError("unknown checkpoint head")
    prefix = chain[:head]
    return _seal({"format": 1, "kind": "checkpoint", "head": head,
                  "digest": prefix[-1].digest if prefix else None,
                  "entries": [_entry_bytes(entry) for entry in prefix]})


def materialize_checkpoint(bundle, destination, *, storage="json", validate=None):
    """Verify each link and replay into a fresh SQLite snapshot."""
    _open_bundle(bundle, "checkpoint", {"head", "digest", "entries"})
    data = bundle["entries"]
    if type(data) is not list or type(bundle["head"]) is not int or len(data) != bundle["head"]:
        raise JournalError("invalid checkpoint head or entries")
    with tempfile.TemporaryDirectory(prefix="luria-checkpoint-") as tmp:
        path = Path(tmp)
        parent = parent_id = None
        for head, entry in enumerate(data):
            if type(entry) is not str:
                raise JournalError("invalid checkpoint entry")
            raw = entry.encode("utf-8")
            decoded = _decode_entry(raw, head, parent, parent_id)
            parent = _hash(raw)
            parent_id = decoded.get("transaction_id", legacy_identity(parent))
            (path / f"{head + 1:06}.json").write_bytes(raw)
        if bundle["digest"] != parent:
            raise JournalError("invalid checkpoint tip digest")
        with Journal(path, storage=storage, validate=validate) as journal:
            journal.materialize(destination)


@dataclass(frozen=True, order=True)
class Conflict:
    command: str
    kind: str
    subject: str
    base_revision: int | None = None
    local_revision: int | None = None


@dataclass(frozen=True)
class Review:
    changeset: str
    base_head: int
    base_digest: str | None
    target_head: int
    target_digest: str | None
    conflicts: tuple[Conflict, ...]
    already_applied: bool


def _revision(revision):
    return revision.number if revision else None


def _identities(value):
    """Conservatively detect whole UUID strings, including property keys."""
    if isinstance(value, str) and len(value) == 36:
        try:
            if str(UUID(value)) == value:
                yield value
        except ValueError:
            pass
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _identities(key)
            yield from _identities(item)
    elif isinstance(value, list):
        for item in value:
            yield from _identities(item)


def _source_entry(journal, bundle):
    _open_bundle(bundle, "changeset", {"base_head", "base_digest", "entry"})
    head = bundle["base_head"]
    if journal.record.head != len(journal._entries):
        raise StaleHead("working record is not at journal head")
    if type(head) is not int or not 0 <= head <= journal.record.head:
        raise JournalError("changeset base head is unavailable")
    if (journal._entries[head - 1].digest if head else None) != bundle["base_digest"]:
        raise JournalError("changeset does not share the destination's base")
    if type(bundle["entry"]) is not str:
        raise JournalError("invalid changeset transaction")
    raw = bundle["entry"].encode("utf-8")
    parent = journal._entries[head - 1] if head else None
    data = _decode_entry(raw, head, bundle["base_digest"],
                         parent.transaction_id if parent else None)
    if parent and parent.data["format"] == 2 and data["format"] == 1:
        raise JournalError("transaction format downgrade")
    digest = _hash(raw)
    identity = data.get("transaction_id", legacy_identity(digest))
    for existing in journal._entries:
        if existing.transaction_id == identity and existing.digest != digest:
            raise JournalError("conflicting transaction identity")
    return data


def _receipt_id(digest):
    return str(uuid5(NAMESPACE_URL, f"luria-interchange-receipt:{digest}"))


def _already_applied(record, bundle):
    receipt = record.get(_receipt_id(bundle["sha256"]))
    if not receipt:
        return False
    try:
        payload = json.loads(receipt.data["text"]["content"])
    except (TypeError, KeyError, ValueError) as exc:
        raise JournalError("interchange receipt identity is occupied") from exc
    if (receipt.kind != "fragment" or type(payload) is not dict
            or payload.get("changeset") != bundle["sha256"]
            or payload.get("source_entry") != bundle["entry"]):
        raise JournalError("interchange receipt identity is occupied")
    return True


def _conflicts(journal, source, data):
    target = journal.record
    head = data["expected_head"]
    commands = data["commands"]
    affected = {command["id"] for command in commands}
    results = set()
    for command in commands:
        oid = command["id"]
        before = target.at(oid, head)
        local = target.get(oid)
        incoming = source.get(oid)
        if before != local:
            kind = "identity-collision" if before is None else (
                "withdrawn-object" if local.data["withdrawn"] else
                "ontology-edit" if "ontology" in before.data or "ontology" in incoming.data else
                "same-object")
            results.add(Conflict(oid, kind, oid, _revision(before), _revision(local)))
        code = incoming.data["code"]
        if code:
            owner = target.resolve(code)
            if owner and owner != oid and owner not in affected:
                results.add(Conflict(oid, "code-collision", owner, None, target.get(owner).number))
            elif owner and owner != oid and target.at(owner, head) != target.get(owner):
                results.add(Conflict(oid, "code-collision", owner,
                                     _revision(target.at(owner, head)), target.get(owner).number))
        if incoming.kind == "composition" and "realization" in incoming.data and head != target.head:
            results.add(Conflict(oid, "capture-base", incoming.data["realization"]["view"]))
        for reference in set(_identities(incoming.data)) - {oid}:
            base_ref = target.at(reference, head)
            current_ref = target.get(reference)
            if base_ref is not None and base_ref != current_ref:
                kind = "withdrawn-reference" if current_ref.data["withdrawn"] else "changed-reference"
                results.add(Conflict(oid, kind, reference, base_ref.number, current_ref.number))
    return tuple(sorted(results))


def review_changeset(journal, bundle):
    """Compare base, local revisions and a separately replayed incoming candidate."""
    data = _source_entry(journal, bundle)
    head = bundle["base_head"]
    already = (head < len(journal._entries)
               and journal._entries[head].digest == _hash(bundle["entry"].encode("utf-8")))
    already = already or _already_applied(journal.record, bundle)
    conflicts = ()
    if not already:
        with RealizationRecord() as source:
            for entry in journal._entries[:bundle["base_head"]]:
                stage_entry(source, entry.data).commit()
            stage_entry(source, data).commit()
            conflicts = _conflicts(journal, source, data)
    return Review(bundle["sha256"], bundle["base_head"], bundle["base_digest"],
                  journal.record.head, journal.digest, conflicts, already)


def apply_changeset(journal, bundle, *, expected_head, expected_digest, actor, resolutions=None):
    """Publish reviewed intent, plus an immutable receipt, as one journal append."""
    if (type(expected_head) is not int or expected_head != journal.record.head
            or expected_digest != journal.digest):
        raise StaleHead("destination changed since interchange review")
    review = review_changeset(journal, bundle)
    if review.already_applied:
        return review
    data = _source_entry(journal, bundle)
    resolutions = {} if resolutions is None else resolutions
    required = {conflict.command for conflict in review.conflicts}
    if type(resolutions) is not dict or set(resolutions) != required:
        raise JournalError(f"explicit resolutions required for exactly {sorted(required)}")
    commands = []
    omitted = set()
    for original in data["commands"]:
        oid = original["id"]
        if oid not in resolutions:
            commands.append(original)
            continue
        decision = resolutions[oid]
        if (type(decision) is not dict or not isinstance(decision.get("reason"), str)
                or not decision["reason"].strip()):
            raise JournalError(f"resolution requires a reason: {oid}")
        if set(decision) == {"action", "reason"} and decision["action"] == "keep-local":
            if original["operation"] == "create":
                omitted.add(oid)
        elif (set(decision) == {"action", "reason", "command"} and decision["action"] == "replace"
              and isinstance(decision["command"], dict) and decision["command"].get("id") == oid):
            commands.append(decision["command"])
            if original["operation"] == "create" and decision["command"].get("operation") != "create":
                omitted.add(oid)
        else:
            raise JournalError(f"invalid resolution: {oid}")
    if any(omitted.intersection(_identities(command.get("data"))) for command in commands):
        raise JournalError("retained command references an omitted incoming creation")

    tx = journal.record.transaction(actor=actor, reason=f"Apply reviewed changeset {review.changeset}",
                                    expected_head=expected_head)
    for command in commands:
        _stage(tx, command)
    receipt = {
        **asdict(review), "conflicts": [asdict(conflict) for conflict in review.conflicts],
        "source_actor": data["actor"], "source_reason": data["reason"],
        "source_entry_sha256": _hash(bundle["entry"].encode("utf-8")),
        "source_entry": bundle["entry"],
        "reviewer": actor, "resolutions": resolutions,
    }
    tx.fragment(canonical(receipt), object_id=_receipt_id(review.changeset))
    journal.append(tx)
    return review


def _load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=_unique)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export")
    export.add_argument("journal", type=Path)
    export.add_argument("revision", type=int)
    checkpoint = sub.add_parser("checkpoint")
    checkpoint.add_argument("journal", type=Path)
    checkpoint.add_argument("--head", type=int)
    restore = sub.add_parser("materialize")
    restore.add_argument("bundle", type=Path)
    restore.add_argument("destination", type=Path)
    restore.add_argument("--storage", choices=FORMATS, default="json")
    restore.add_argument("--project-policy", action="store_true")
    for action in ("review", "apply"):
        command = sub.add_parser(action)
        command.add_argument("journal", type=Path)
        command.add_argument("bundle", type=Path)
        command.add_argument("--project-policy", action="store_true")
        if action == "apply":
            command.add_argument("--actor", required=True)
            command.add_argument("--expected-head", type=int, required=True)
            command.add_argument("--expected-digest", required=True, help="reviewed digest or 'none'")
            command.add_argument("--resolutions", type=Path)
    args = parser.parse_args(argv)
    validate = None
    if getattr(args, "project_policy", False):
        from .project_record import check
        validate = check
    if args.command == "export":
        result = export_changeset(args.journal, args.revision)
    elif args.command == "checkpoint":
        result = export_checkpoint(args.journal, head=args.head)
    elif args.command == "materialize":
        materialize_checkpoint(_load(args.bundle), args.destination, storage=args.storage, validate=validate)
        return
    else:
        bundle = _load(args.bundle)
        with Journal(args.journal, validate=validate) as journal:
            if args.command == "review":
                result = asdict(review_changeset(journal, bundle))
            else:
                result = asdict(apply_changeset(
                    journal, bundle, actor=args.actor, expected_head=args.expected_head,
                    expected_digest=None if args.expected_digest == "none" else args.expected_digest,
                    resolutions=_load(args.resolutions) if args.resolutions else None,
                ))
                result["published_head"] = journal.record.head
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
