"""Experimental dependency set differences must preserve full logical state."""
from pathlib import Path
import tempfile
import unittest

from luria_substrate import Store
from luria_substrate.graph import COLLECTIONS, PATHS, OPERATORS
from luria_substrate.kernel_baseline import COLLECTIONS as BC, PATHS as BP, plan
from operator_contract import verify_plan, _snapshot
from test_operator_contract import graph_batches, graph_oracle
from random import Random


class DependencyDifferenceTests(unittest.TestCase):
    def test_independent_graph_oracle(self):
        verify_plan(lambda p, s: Store(p, COLLECTIONS, PATHS, OPERATORS,
                                       storage=s, dependency_difference=True),
                    graph_batches, graph_oracle, seeds=(19, 41),
                    formats=("json", "compact", "interned"))

    def test_control_parity_and_strategy_switch(self):
        for storage in ("json", "compact", "interned"):
            with self.subTest(storage=storage), tempfile.TemporaryDirectory() as tmp:
                a, b = Path(tmp) / "control.db", Path(tmp) / "candidate.db"
                for i, batch in enumerate(graph_batches(Random(19))):
                    results = []
                    for path, diff in ((a, False), (b, i % 3 != 0)):
                        with Store(path, COLLECTIONS, PATHS, OPERATORS,
                                   storage=storage, dependency_difference=diff) as db:
                            old = _snapshot(db)
                            head = db.head
                            class Veto(Exception):
                                pass
                            def reject(_):
                                raise Veto()
                            def apply():
                                return db.apply(added=batch.added, removed=batch.removed,
                                                actor="test", reason=str(i), expected_head=head,
                                                validate=reject if batch.veto else None,
                                                trace_limit=10000)
                            if batch.veto:
                                with self.assertRaises(Veto):
                                    apply()
                                self.assertEqual(_snapshot(db), old)
                                self.assertEqual(db.head, head)
                                commit = None
                            else:
                                commit = apply()
                            results.append((_snapshot(db), commit,
                                            tuple(db.db.execute("SELECT * FROM commits ORDER BY revision")),
                                            db.logical_manifest))
                    self.assertEqual(results[0], results[1], f"step {i}")

    def test_stable_reads_and_switching_empty_reads(self):
        for storage in ("json", "compact", "interned"):
            with self.subTest(storage=storage):
                with Store(":memory:", BC, BP, plan(4), storage=storage,
                           dependency_difference=True) as db:
                    def apply(added=(), removed=()):
                        return db.apply(added=added, removed=removed,
                                        actor="test", reason="dependency fixture")
                    apply({("member",(0,0)), ("value",(0,1)), ("shared",(0,))})
                    before = _snapshot(db)["dependencies"]
                    statements = []
                    db.db.set_trace_callback(statements.append)
                    try:
                        apply({("value",(0,2))}, {("value",(0,1))})
                    finally:
                        db.db.set_trace_callback(None)
                    self.assertEqual(_snapshot(db)["dependencies"], before)
                    self.assertFalse(any(s.startswith(("DELETE FROM dependency","INSERT INTO dependency"))
                                         for s in statements))
                    apply({("switch",(0,1))})
                    after = _snapshot(db)["dependencies"]
                    self.assertEqual(len(before - after), 4)
                    self.assertEqual(len(after - before), 4)
                    self.assertEqual(db.facts("out"), {(0,0,0)})
                    # Old branch no longer invalidates; empty current branch does.
                    self.assertEqual(apply({("value",(0,3))}).operators["out"].evaluated, 0)
                    self.assertEqual(apply({("value",(4,7))}).operators["out"].evaluated, 1)
                    self.assertEqual(db.facts("out"), {(0,7,0)})


if __name__ == "__main__":
    unittest.main()
