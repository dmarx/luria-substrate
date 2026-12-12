"""Register a protocol for the bounded historical lineage pilot before execution."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal, entries
from luria_substrate.project_record import check

root = Path(sys.argv[1])
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 93
    tx = r.transaction(actor="ChatGPT", reason="Register owner-directed lineage pilot protocol before execution")
    source = tx.create(code="SRC-LINEAGE-PILOT-AUTHORITY", type_id=r.resolve("SOURCE"), properties={
        r.resolve("source-locator"): "https://github.com/dmarx/luria-substrate/issues/87#issuecomment-7631468665",
        r.resolve("source-title"): "Owner direction for stable transaction identity and counterfactual lineages"})
    text = """\n## Historical fork and multi-transaction reconciliation pilot

Register before conducting the new lineage experiment. The earlier real #72 reconciliation is evidence of a bounded manual recovery, not a generic engine.

1. Freeze validated source and destination heads/digests; identify common ancestry by exact digest or independently reviewed representation mapping plus semantic equality (actor, reason, commands, parent identity, native time). Reject counterfeit UUID reuse; no timestamp ordering.
2. Fork at a stable identity and reviewed representation digest into a new directory, preserving exact prefix bytes. Replay before publication. Retain both sources.
3. For each incoming transaction, reconstruct its actual source parent; compare affected revisions and references with the current candidate destination. Review sequentially as destination advances, with exact destination leases. Record all command dispositions, omissions, blockages, replacement rationale, original bytes, source identity/time and new integration identity/time. Do not use ordinal equality as identity.
4. Initially fail closed on unsupported revision/commit-bearing payloads (captures, annotations, protocol pins and opaque properties) unless a typed, explicitly reviewed translation preserves meaning. Preserve historical captures in source rather than silently repinning. No automatic last-writer-wins.
5. Exercise multiple sequential source commits, incoming creation dependencies, conflicting revisions and codes, timestamp inversions, counterfeit IDs, stale plans, duplicate receipts, and rejected pins. Dry-run on a fresh destination. Verify all accounted source entries, exact replay/reopen, unchanged sources, and candidate policy. Counterfactual fork: explicitly omit or substitute an intervention, review compatible descendants, compare declared outcomes without causal inference.
6. Separate protocol, execution, observation and adoption. Do not promote partial inventory or synthetic evidence into a general merge guarantee. Keep ordinal SQLite APIs and no DAG scheduler. Scope real-history evidence to the #93 pilot unless a separate audit is executed.
"""
    fragment = tx.fragment(text, authors=["ChatGPT"])
    protocol = tx.composition([Placement.slice(fragment, 0, len(text))],
        code="PROTOCOL-LINEAGE-RECONCILIATION", type_id=r.resolve("PROTOCOL"))
    j.append(tx)
    print("NATIVE_LINEAGE_PROTOCOL=" + json.dumps((root / "000094.json").read_text()), flush=True)
