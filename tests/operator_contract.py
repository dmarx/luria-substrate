"""Bounded test-only reconciliation harness for Store plans.

Fresh evaluation checks maintenance equivalence, not semantic correctness.
An independent oracle is required for the latter. No runtime dependencies.
"""
from dataclasses import dataclass
import random
from pathlib import Path
import tempfile



@dataclass(frozen=True)
class Batch:
    added: frozenset = frozenset()
    removed: frozenset = frozenset()
    veto: bool = False
    reopen: bool = False


class _Veto(Exception):
    pass


def _reject(_):
    raise _Veto("deliberate candidate veto")


def _snapshot(store):
    """Decoded logical maintenance state, excluding physical handles."""
    db = store.db
    symbols = {store._symbol(name): name for name in
               set(store.collections) | set(store.paths) |
               {op.name for op in store.operators}}
    decode = store._decode_token
    return {
        "facts": {name: store.facts(name) for name in store.collections},
        "partitions": {(symbols[o], decode(k)) for o, k in
                       db.execute("SELECT op,key FROM partition")},
        "dependencies": {(symbols[o], decode(k), symbols[p], decode(r))
                         for o, k, p, r in db.execute(
                             "SELECT op,partition_key,path,read_key FROM dependency")},
        "contributions": {(symbols[o], decode(k), decode(r)) for o, k, r in
                          db.execute("SELECT op,partition_key,row FROM contribution")},
    }


def _equal(actual, expected, context):
    if actual != expected:
        if isinstance(actual, (set, frozenset)) and isinstance(expected, (set, frozenset)):
            detail = (f"missing={sorted(expected - actual, key=repr)[:5]!r}; "
                      f"unexpected={sorted(actual - expected, key=repr)[:5]!r}")
        else:
            detail = f"actual={repr(actual)[:500]}; expected={repr(expected)[:500]}"
        raise AssertionError(f"{context}: {detail}")


def _compare(actual, expected, context):
    for name in sorted(expected):
        if name == "facts":
            for collection in sorted(expected[name]):
                _equal(actual[name][collection], expected[name][collection],
                       f"{context} facts/{collection}")
        else:
            _equal(actual[name], expected[name], f"{context} {name}")


def verify_plan(factory, batches, oracle, *, seeds=(0,), formats=("json",),
                max_batches=100):
    """Exercise a plan using deterministic, bounded mutation streams.

    factory(path, storage) returns an open Store; batches(rng) yields Batch
    objects. oracle(frozenset(base facts)) returns independently computed
    expected sets for selected named derived collections. It must cover at
    least one collection; fresh evaluation checks all collections plus
    dependency and contribution sets. Failure messages include seed, format,
    step and batch. The caller owns fixture size and per-step time bounds.
    """
    if max_batches < 1:
        raise ValueError("max_batches must be positive")
    for seed in seeds:
        # Generate once per seed so every physical format sees the same input.
        stream = []
        for batch in batches(random.Random(seed)):
            if len(stream) == max_batches:
                raise ValueError("mutation stream exceeds max_batches")
            stream.append(batch)
        for storage in formats:
            state = set()
            history = []
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "incremental.db"
                store = factory(path, storage)
                try:
                    for step, batch in enumerate(stream, 1):
                        context = (f"seed={seed} storage={storage} step={step} "
                                   f"added={sorted(batch.added, key=repr)!r} "
                                   f"removed={sorted(batch.removed, key=repr)!r} veto={batch.veto}")
                        before = _snapshot(store)
                        old_head = store.head
                        try:
                            store.apply(added=batch.added, removed=batch.removed,
                                        actor="harness", reason=f"step {step}",
                                        expected_head=old_head,
                                        validate=_reject if batch.veto else None)
                        except _Veto:
                            if not batch.veto:
                                raise
                            _equal(store.head, old_head, context + " veto head")
                            _compare(_snapshot(store), before, context + " veto state")
                        else:
                            if batch.veto:
                                raise AssertionError(context + " veto was ignored")
                            state.difference_update(batch.removed)
                            state.update(batch.added)
                            history.append(frozenset(state))
                            _equal(store.head, old_head + 1, context + " head")
                        if batch.reopen:
                            store.close()
                            store = factory(path, storage)
                        _equal(store.head, len(history), context + " reopened head")
                        for revision, expected in enumerate(history, 1):
                            _equal(store.base_at(revision), expected, context + f" history/{revision}")
                        actual = _snapshot(store)
                        expected_oracle = oracle(frozenset(state))
                        if not expected_oracle or not expected_oracle.keys() <= store.outputs:
                            raise ValueError("oracle must name at least one derived collection")
                        for name, rows in sorted(expected_oracle.items()):
                            _equal(actual["facts"][name], rows, context + f" oracle/{name}")
                        with factory(":memory:", storage) as fresh:
                            if history:
                                fresh.apply(added=state, actor="harness", reason="fresh")
                            _compare(actual, _snapshot(fresh), context + " fresh")
                finally:
                    store.close()
