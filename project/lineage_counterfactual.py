"""Bounded counterfactual lineage experiment; all journals are disposable copies.

Outcome questions are declared before either alternative is authored. A blocked
descendant is not evidence of a valid alternate outcome.
"""
import argparse
import json
from pathlib import Path

from luria_substrate.journal import Journal, JournalError, entries
from luria_substrate.reconciliation import fork_history, review_transaction, apply_transaction

OUTCOMES = ("baseline", "intervention", "independent")
ASSUMPTIONS = [
    "Only plain untyped entities and code revisions are interpreted.",
    "The source intervention creates an entity; its dependent edit requires that entity.",
    "The independent creation is retained only after earlier dispositions are recorded.",
    "Outcomes are object existence and current code, not causal or predictive claims.",
]


def snapshot(directory):
    return [e.path.read_bytes() for e in entries(directory)]


def outcome(journal, ids):
    result = {}
    for name in OUTCOMES:
        rev = journal.record.get(ids[name])
        result[name] = {"exists": rev is not None,
                        "code": rev.data["code"] if rev is not None else None}
    return result


def require(condition, reason):
    if not condition:
        raise AssertionError(reason)


def run(root):
    root = Path(root)
    root.mkdir()
    original = root / "original"
    original.mkdir()
    ids = {}
    with Journal(original) as j:
        tx = j.record.transaction(actor="fixture", reason="baseline")
        ids["baseline"] = tx.create(code="BASELINE")
        j.append(tx, recorded_at="2026-12-11T12:00:00Z")
        tx = j.record.transaction(actor="fixture", reason="intervention")
        ids["intervention"] = tx.create(code="INTERVENTION")
        j.append(tx, recorded_at="2026-12-11T13:00:00Z")
        tx = j.record.transaction(actor="fixture", reason="dependent descendant")
        tx.revise(ids["intervention"], code="DEPENDENT-OUTCOME")
        j.append(tx, recorded_at="2026-12-11T11:00:00Z")
        tx = j.record.transaction(actor="fixture", reason="independent descendant")
        ids["independent"] = tx.create(code="INDEPENDENT")
        j.append(tx, recorded_at="2026-12-11T14:00:00Z")
        observed = outcome(j, ids)
    source = entries(original)
    frozen = snapshot(original)
    fork = source[0]
    arms = {}
    for arm in ("omission", "substitution"):
        dest = root / arm
        fork_history(original, dest, transaction_id=fork.transaction_id,
                     expected_digest=fork.digest)
        receipts = []
        with Journal(dest) as j:
            intervention = review_transaction(j, original, 2)
            choice = ({"action": "omit", "reason": "counterfactual exclusion"}
                      if arm == "omission" else
                      {"action": "replace-code", "code": "ALTERNATIVE",
                       "reason": "counterfactual substitute code"})
            receipts.append(apply_transaction(j, original, intervention, actor="fixture reviewer",
                resolutions={ids["intervention"]: choice}))
            descendant = review_transaction(j, original, 3)
            report, = descendant["commands"]
            require(bool(report["conflicts"]), "descendant must be reviewed")
            before = snapshot(dest)
            try:
                apply_transaction(j, original, descendant, actor="fixture reviewer")
            except JournalError as exc:
                blocked = str(exc)
            else:
                raise AssertionError("unreviewed descendant applied")
            require(before == snapshot(dest), "blocked application changed journal")
            # An unaccounted descendant also gates independent later work.
            try:
                review_transaction(j, original, 4)
            except JournalError:
                pass
            else:
                raise AssertionError("later review bypassed blocked source step")
            interim = {"status": "blocked", "source_id": descendant["source"]["transaction_id"],
                       "conflicts": report["conflicts"], "reason": blocked,
                       "partial_outcome": outcome(j, ids), "complete_outcome": False}
            if arm == "omission":
                require("omitted-source-creation" in report["conflicts"], "missing creation not recognized")
                require(not report["can_replace"], "missing entity must not be silently created")
                resolution = {"action": "omit", "reason": "dependent on excluded creation; preserve in original"}
            else:
                require("changed-object" in report["conflicts"], "substitution not recognized")
                require(report["can_replace"], "reviewed code revision expected")
                resolution = {"action": "replace-code", "code": "ALTERNATIVE-OUTCOME",
                              "reason": "explicitly adapt dependent edit to substitution"}
            receipts.append(apply_transaction(j, original, descendant, actor="fixture reviewer",
                resolutions={ids["intervention"]: resolution}))
            independent = review_transaction(j, original, 4)
            require(not independent["commands"][0]["conflicts"], "independent edit unexpectedly conflicted")
            receipts.append(apply_transaction(j, original, independent, actor="fixture reviewer"))
            actual = outcome(j, ids)
            require(actual["baseline"] == observed["baseline"], "baseline changed")
            require(actual["independent"] == observed["independent"], "independent outcome differs")
            expected = ({"exists": False, "code": None} if arm == "omission"
                        else {"exists": True, "code": "ALTERNATIVE-OUTCOME"})
            require(actual["intervention"] == expected, "unexpected intervention outcome")
            require(all(x["source_id"] != x["destination_id"] for x in receipts), "source identity reused")
            final = j.digest
            facts = j.record.facts("revision")
        with Journal(dest) as j:
            require(j.digest == final and j.record.facts("revision") == facts, "reopen differs")
            require(outcome(j, ids) == actual, "reopened outcome differs")
            for n in range(2, 5):
                require(review_transaction(j, original, n)["disposition"] == "already-accounted",
                        "missing receipt")
        require(snapshot(dest)[0] == frozen[0], "fork bytes changed")
        arms[arm] = {"status": "accounted-with-reviewed-omissions" if arm == "omission"
                     else "accounted-with-reviewed-substitutions",
                     "blocked_intermediate": interim, "outcome": actual, "tip": final,
                     "receipts": receipts}
    require(snapshot(original) == frozen, "original lineage changed")
    return {"format": 1, "experiment": "bounded-counterfactual-lineage",
            "assumptions": ASSUMPTIONS, "outcome_queries": list(OUTCOMES),
            "original": {"head": len(source), "tip": source[-1].digest, "outcome": observed,
                         "source_transactions": [e.transaction_id for e in source]},
            "fork": {"id": fork.transaction_id, "digest": fork.digest},
            "alternatives": arms, "source_unchanged": True,
            "causal_inference": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    report = run(args.destination)
    (args.destination / "outcomes.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("LINEAGE_OUTCOMES=" + json.dumps(report, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
