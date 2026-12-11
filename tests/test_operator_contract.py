"""Exercise the harness against graph and native operator plans."""
from dataclasses import replace
import unittest

from luria_substrate import Record, Store
from luria_substrate.graph import COLLECTIONS, PATHS, OPERATORS
from operator_contract import Batch, verify_plan


def graph_factory(path, storage):
    return Store(path, COLLECTIONS, PATHS, OPERATORS, storage=storage)


def graph_oracle(state):
    types = {row for name, row in state if name == "type"}
    rejected = {a for name, (a, v) in
                ((n, r) for n, r in state if n == "standing") if v == "Rejected"}
    edges = {row for name, row in state if name == "edge"}
    # Enumerate pairs of edges rather than use Reader, indexes or graph helpers.
    witnesses = {(c, p, a) for a, rel, c in edges for b, other, p in edges
                 if a == b and rel == "concludes" and other == "rests_on"
                 and (a, "ARG") in types and a not in rejected
                 and (c, "CLAIM") in types and (p, "CLAIM") in types}
    return {"argument_support": witnesses,
            "argued_from": {(c, p) for c, p, _ in witnesses}}


def graph_batches(rng):
    initial = {("type", ("c", "CLAIM"))}
    for a in ("a", "b"):
        initial.update({("type", (a, "ARG")), ("edge", (a, "concludes", "c")),
                        ("edge", (a, "rests_on", "p"))})
    premise = ("type", ("p", "CLAIM"))
    ra, rb = (("standing", (a, "Rejected")) for a in ("a", "b"))
    yield Batch(frozenset(initial), reopen=True)
    yield Batch(frozenset({premise}), veto=True, reopen=True)
    yield Batch(frozenset({premise}))
    yield Batch(frozenset({ra}))
    yield Batch(frozenset({rb}), frozenset({ra}))
    yield Batch(removed=frozenset({("type", ("a", "ARG"))}), reopen=True)
    state = initial | {premise, rb}
    state.remove(("type", ("a", "ARG")))
    universe = sorted(initial | {premise, ra, rb}, key=repr)
    for i in range(12):
        changed = set(rng.sample(universe, rng.randint(1, 3)))
        added, removed = changed - state, changed & state
        veto = i % 5 == 0
        yield Batch(frozenset(added), frozenset(removed), veto, i % 4 == 0)
        if not veto:
            state ^= changed


class OperatorContractTests(unittest.TestCase):
    def test_graph(self):
        verify_plan(graph_factory, graph_batches, graph_oracle, seeds=(19, 41),
                    formats=("json", "compact", "interned"))

    def test_independent_oracle_rejects_shared_wrong_evaluator(self):
        def counterfeit(path, storage):
            ops = tuple(replace(op, evaluate=lambda key, reader: set())
                        if op.name == "argued_from" else op for op in OPERATORS)
            return Store(path, COLLECTIONS, PATHS, ops, storage=storage)
        with self.assertRaisesRegex(AssertionError, r"seed=19.*oracle/argued_from"):
            verify_plan(counterfeit, graph_batches, graph_oracle, seeds=(19,))

    def test_native_authoring_deltas(self):
        # Obtain valid authoritative batches through public authoring. Replay
        # the resolved logical deltas against the native Store plan, not
        # handcrafted revision payloads. Oracle uses the authored fixture.
        from luria_substrate.native import COLLECTIONS as nc, PATHS as np, OPERATORS as no
        from uuid import UUID
        ids = [str(UUID(int=i)) for i in range(1, 6)]
        a, b, p, r1, r2 = ids
        with Record() as record:
            tx = record.transaction(actor="test", reason="create")
            tx.create(object_id=a)
            tx.create(object_id=b)
            tx.create("predicate", object_id=p)
            tx.relate(a, p, b, object_id=r1)
            tx.relate(a, p, b, object_id=r2)
            tx.commit()
            for operation, rid in (("withdraw", r1), ("withdraw", r2), ("restore", r1)):
                tx = record.transaction(actor="test", reason=operation)
                getattr(tx, operation)(rid)
                tx.commit()
            stream = []
            previous = frozenset()
            for revision in range(1, record.head + 1):
                state = record._store.base_at(revision)
                stream.append(Batch(state - previous, previous - state, reopen=True))
                previous = state
        # Independent expected results tied to the exact committed base states.
        expected = {}
        state = set()
        for batch, live in zip(stream, ({r1, r2}, {r2}, set(), {r1})):
            state.difference_update(batch.removed)
            state.update(batch.added)
            expected[frozenset(state)] = {
                "asserted_relation": {(a, p, b, r) for r in live},
                "asserted_edge": {(a, p, b)} if live else set(),
            }
        verify_plan(lambda path, storage: Store(path, nc, np, no, storage=storage),
                    lambda rng: iter(stream), expected.__getitem__,
                    formats=("json", "compact", "interned"))


if __name__ == "__main__":
    unittest.main()
