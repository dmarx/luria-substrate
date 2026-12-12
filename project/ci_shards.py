"""Run a complete unittest suite in disjoint module-preserving shards."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import unittest


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def partition(tests, count, weights):
    groups = {}
    seen = set()
    for test in tests:
        name = test.id()
        if name in seen:
            raise ValueError(f"duplicate test ID: {name}")
        seen.add(name)
        groups.setdefault(type(test).__module__, []).append(test)
    shards = [[] for _ in range(count)]
    loads = [0.0] * count
    # Keep module/class setup and teardown intact. Largest estimated cost first.
    costs = {m: sum(weights.get(t.id(), 1.0) for t in ts)
             for m, ts in groups.items()}
    for m in sorted(groups, key=lambda m: (-costs[m], m)):
        i = min(range(count), key=lambda i: (loads[i], i))
        shards[i].extend(groups[m])
        loads[i] += costs[m]
    assigned = [t.id() for shard in shards for t in shard]
    if len(assigned) != len(seen) or set(assigned) != seen:
        raise ValueError("incomplete or overlapping shard assignment")
    return shards


class TimedResult(unittest.TextTestResult):
    def startTest(self, test):
        self.started = time.monotonic()
        super().startTest(test)

    def stopTest(self, test):
        print("TEST_TIMING", json.dumps({"id": test.id(),
                    "seconds": time.monotonic() - self.started}), flush=True)
        super().stopTest(test)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--weights", type=Path)
    p.add_argument("--manifest", type=Path, required=True)
    a = p.parse_args()
    if not 0 <= a.index < a.count:
        p.error("invalid shard index/count")
    weights = json.loads(a.weights.read_text()) if a.weights else {}
    discovered = list(flatten(unittest.defaultTestLoader.discover("tests")))
    if not discovered:
        raise RuntimeError("empty discovery")
    shards = partition(discovered, a.count, weights)
    manifest = {"all": sorted(t.id() for t in discovered),
                "shards": [sorted(t.id() for t in s) for s in shards]}
    a.manifest.write_text(json.dumps(manifest, sort_keys=True))
    print("SHARD_PLAN", hashlib.sha256(a.manifest.read_bytes()).hexdigest(),
          "index", a.index, "tests", len(shards[a.index]), flush=True)
    runner = unittest.TextTestRunner(verbosity=2, resultclass=TimedResult)
    result = runner.run(unittest.TestSuite(shards[a.index]))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
