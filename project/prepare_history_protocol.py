"""Prepare the native history migration protocol before transforming any history."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal
from luria_substrate.project_record import check

root = Path(sys.argv[1])
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 86
    t = r.transaction(actor="ChatGPT", reason="Register owner-authorized history migration protocol before transformation")
    text = """\n## Historical transaction identity and timestamp migration

Purpose: introduce stable transaction identities and explicit parent identity without changing the historical knowledge or treating reconstructed metadata as contemporaneously recorded fact.

1. Commit this protocol before migration. Freeze the source Git commit, journal head and exact terminal digest; retain original bytes and an independently retrievable source reference. No force push or destructive replacement of the source.
2. Declare the new format version and compatibility rules. Assign deterministic legacy UUIDs from a fixed namespace and original entry digest, preserving identity across common prefixes. Preserve original parent identity; sequence numbers remain lineage-local. Reject reuse of an identity for different content. No multi-parent scheduling in this pilot.
3. Obtain per-entry Git provenance for the exact original bytes. Distinguish Git commit timestamp (an observed proxy) from native recording time (unknown for legacy entries). Shared publication batches do not establish within-batch times. Record provenance and precision; do not invent timestamps.
4. Produce the migration in a separate directory, retaining commands, actor, reason, order, expected head and embedded receipts exactly. Record old/new digest and identity crosswalks. Repeat migration independently and compare exact outputs.
5. Compare every historical state, including ordered commit events, native identities, revisions, query results, realization and capture manifests, across supported storage layouts. Exercise incompatible history, tampered bytes, stale leases, checkpoint and changeset behavior. Preserve original history and reject unexplained differences.
6. New transactions receive a UUID and UTC recording time once at preparation for publication; explicit replay preserves supplied metadata. Distinguish imported historical proxy timestamps. Replaying a transaction onto a different parent creates a new identity with explicit provenance, rather than modifying an original parent.
7. Record execution under this exact protocol revision and publish scoped evidence before integrating transformed history. Any unexplained divergence blocks integration. Counterfactual forks may omit or substitute an intervention at a stable identity, replay compatible descendants, and compare queries; this is not by itself causal evidence.

Authority: owner-approved reconstruction in issue #86, comments 7630969693 and 7631469512; stable identity and parent semantics in #87. This protocol does not assert migration success or authorize destruction of original bytes.
"""
    f = t.fragment(text, authors=["ChatGPT"])
    t.composition([Placement.slice(f,0,len(text))],code="PROTOCOL-HISTORY-MIGRATION",type_id=r.resolve("PROTOCOL"))
    j.append(t)
    assert not r.findings()
    print("NATIVE_HISTORY_PROTOCOL_87="+json.dumps((root/"000087.json").read_text()))
