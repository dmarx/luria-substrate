"""Differential tests against pinned upstream Luria, not a local rule copy."""
import importlib.util
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate import IncompatiblePlan

from luria_substrate.luria_adapter import (
    Snapshot, open_record, read_project, sync, results, reference, ParityError,
)

HAS_LURIA = importlib.util.find_spec("luria") is not None


@unittest.skipUnless(HAS_LURIA, "install the optional Luria integration dependency")
class ParityTests(unittest.TestCase):
    def patterns(self):
        from luria.patterns import parse
        sources = {
            "argued_from": "(c:CLAIM)<-[:concludes]-(g:ARG)-[:rests_on]->(p:CLAIM) WHERE NOT (g {status: 'Rejected'})",
            "inverted": "(c:CLAIM {status: 'Active'})-[:rests_on]->(p:CLAIM {status: 'Proposed'})",
            "walk": "(c:CLAIM)-[:rests_on*2..]->(p:CLAIM)",
            "bounded": "(c:CLAIM)-[:rests_on*1..3]->(p:CLAIM)",
            "cycle": "(c:CLAIM)-[:rests_on]->(p:CLAIM)-[:rests_on]->(c)",
            "no_objection": "(c:CLAIM) WHERE NOT (c)<-[:rests_on]-(p:CLAIM)",
            "present": "(c:CLAIM WHERE c.status <> 'Rejected')",
            "field": "(c:CLAIM WHERE NOT c.topic IN ['X', 'Y'])",
        }
        return {name: parse(name, source) for name, source in sources.items()}

    def base(self):
        return {
            ("ref_target", ("CLAIM", "rests_on", "CLAIM")),
            ("ref_target", ("CLAIM", "supports", "CLAIM")),
            ("ref_converse", ("CLAIM", "rests_on", "supports")),
            ("ref_converse", ("CLAIM", "supports", "rests_on")),
            ("ref_target", ("ARG", "concludes", "CLAIM")),
            ("ref_target", ("ARG", "rests_on", "CLAIM")),
            ("ref_invariant", ("CLAIM", "rests_on", "line")),
            ("chain", ("argument", "CLAIM")),
            ("chain_relation", ("argument", "rests_on", 0)),
            ("chain_relation", ("argument", "argued_from", 1)),
            ("chain_invariant", ("argument", "line")),
        }

    def mutate(self, db, facts, patterns):
        return sync(db, Snapshot(frozenset(facts), patterns),
                    actor="test", reason="parity fixture", compare=True)

    def test_mixed_transactions_and_restart(self):
        patterns = self.patterns()
        base = self.base()
        universe = (
            [("doc", (c, "CLAIM")) for c in "abc"]
            + [("doc", (c, "ARG")) for c in "xy"]
            + [("status", (c, s)) for c in "abcxy" for s in ("Active", "Proposed", "Rejected")]
            + [("ref_value", (c, f, p)) for c in "abc" for f in ("rests_on", "supports") for p in "abc"]
            + [("ref_value", (c, f, p)) for c in "xy" for f in ("rests_on", "concludes") for p in "abc"]
            + [("holds", (c, "line", v)) for c in "abc" for v in ("L", "R")]
            + [("value", (c, "topic", 0, v)) for c in "abc" for v in ("X", "Z")]
            + list(base)
        )
        state = base | {("doc", ("a", "CLAIM")), ("doc", ("b", "CLAIM")),
                        ("doc", ("x", "ARG")), ("ref_value", ("x", "concludes", "a")),
                        ("ref_value", ("x", "rests_on", "b"))}
        rng = random.Random(401)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.db"
            for epoch in range(3):
                with open_record(path, patterns) as db:
                    self.mutate(db, state, patterns)
                    for _ in range(30):
                        state ^= set(rng.sample(universe, rng.randint(1, 5)))
                        self.mutate(db, state, patterns)

    def test_converse_and_missing_reference(self):
        patterns = self.patterns()
        facts = self.base() | {
            ("doc", ("a", "CLAIM")), ("doc", ("b", "CLAIM")),
            ("doc", ("x", "ARG")), ("ref_value", ("b", "supports", "a")),
            ("ref_value", ("x", "concludes", "a")), ("ref_value", ("x", "rests_on", "c")),
        }
        with open_record(":memory:", patterns) as db:
            self.mutate(db, facts, patterns)
            self.assertIn(("CLAIM", "rests_on", "a", "b"), db.facts("held"))
            self.assertNotIn(("ARG", "rests_on", "x", "c"), db.facts("held"))
            facts.add(("doc", ("c", "CLAIM")))
            self.mutate(db, facts, patterns)
            self.assertIn(("argued_from", "a", "c"), results(db, patterns)["pattern_edge"])
            facts.add(("status", ("x", "Rejected")))
            self.mutate(db, facts, patterns)
            self.assertNotIn(("argued_from", "a", "c"), results(db, patterns)["pattern_edge"])

    def test_plan_mismatch_and_parity_failure_are_atomic(self):
        patterns = self.patterns()
        facts = self.base() | {("doc", ("a", "CLAIM"))}
        with open_record(":memory:", patterns) as db:
            self.mutate(db, facts, patterns)
            before = db.base_at(1)
            with self.assertRaises(IncompatiblePlan):
                self.mutate(db, facts, {})
            new = facts | {("doc", ("b", "CLAIM"))}
            # Simulate an erroneous oracle result; candidate must not publish.
            wrong = reference(Snapshot(frozenset(new), patterns))
            wrong["held"] = {("CLAIM", "rests_on", "a", "b")}
            with patch("luria_substrate.luria_adapter.reference", return_value=wrong):
                with self.assertRaises(ParityError):
                    self.mutate(db, new, patterns)
            self.assertEqual(db.head, 1)
            self.assertEqual(db.base_at(1), before)
            self.assertNotIn(("b", "CLAIM"), db.facts("doc"))
            with patch.object(db, "base_at", side_effect=AssertionError("history replay")):
                self.mutate(db, new, patterns)
            self.assertEqual(db.head, 2)

    def test_import_real_markdown_and_reconcile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "luria.yaml").write_text("""
issue_url: https://example.test/issues/{n}
schemes:
  CLAIM:
    dir: record/claims.d
    output: docs/claims
    references:
      rests_on: {scheme: CLAIM, many: true, required: false, converse: supports}
      supports: {scheme: CLAIM, many: true, required: false, converse: rests_on}
patterns:
  inverted:
    match: "(c:CLAIM {status: 'Active'})-[:rests_on]->(p:CLAIM {status: 'Proposed'})"
chains:
  argument:
    scheme: CLAIM
    relation: rests_on
    invariant: status
    output: docs/argument.md
""")
            folder = root / "record/claims.d"
            folder.mkdir(parents=True)
            def doc(code, status, extra=""):
                (folder / f"{code}.md").write_text(
                    f"---\nstatus: {status}\ntitle: {code}\ndate: '2026-01-01'\n"
                    f"{extra}---\n\n# {code}: {code}\n\nBody.\n")
            doc("CLAIM-001", "Active", "rests_on:\n- CLAIM-002\n")
            doc("CLAIM-002", "Proposed")
            first = read_project(root)
            self.assertIn(("doc", ("CLAIM-001", "CLAIM")), first.facts)
            with open_record(root / "index.db", first.patterns) as db:
                sync(db, first, actor="test", reason="initial", compare=True)
                self.assertIn(("inverted", "CLAIM-001", "CLAIM-002"),
                              results(db, first.patterns)["pattern_edge"])
                doc("CLAIM-002", "Active")
                second = read_project(root)
                update = sync(db, second, actor="test", reason="promote", compare=True)
                self.assertEqual(update.base_inserted, 2)  # status and invariant holds
                self.assertEqual(update.base_retracted, 2)
                self.assertNotIn(("inverted", "CLAIM-001", "CLAIM-002"),
                                 results(db, second.patterns)["pattern_edge"])
                self.assertEqual(update.operators["direct"].evaluated, 0)


if __name__ == "__main__":
    unittest.main()
