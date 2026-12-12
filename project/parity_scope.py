"""Project-owned registry for tests that require optional upstream Luria.

The dependency-free audit detects unittest skip decorators naming Luria or
Clingo. New upstream-dependent tests must follow that convention and register
their module here. Full pytest remains scheduled/manual to detect wider
environment-dependent interactions.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

UPSTREAM_MODULES = (
    "test_benchmark",
    "test_import_field_coverage",
    "test_luria_adapter",
    "test_native_import",
    "test_source_cache",
)


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def upstream_skipped(tests):
    """Find dependency skips on TestCase classes or individual methods."""
    result = []
    for test in tests:
        for obj in (type(test), getattr(test, test._testMethodName)):
            if (getattr(obj, "__unittest_skip__", False)
                    and any(name in getattr(obj, "__unittest_skip_why__", "").lower()
                            for name in ("luria", "clingo"))):
                result.append((type(test).__module__, test.id()))
                break
    return sorted(set(result))


def audit(tests, modules=UPSTREAM_MODULES):
    tests = list(tests)
    actual = {type(t).__module__ for t in tests}
    modules = set(modules)
    unknown = modules - actual
    if unknown:
        raise ValueError("registered parity modules not discovered: " + ", ".join(sorted(unknown)))
    skipped = upstream_skipped(tests)
    if not skipped:
        raise ValueError("no upstream skips discovered; run audit without optional upstream dependencies")
    outside = [(module, test) for module, test in skipped if module not in modules]
    if outside:
        raise ValueError("upstream-dependent tests missing from parity registry: " +
                         ", ".join(test for _, test in outside))
    return {"registered_modules": sorted(modules),
            "upstream_skipped_test_ids": [test for _, test in skipped],
            "discovered_tests": len(tests)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("audit", "run"))
    p.add_argument("--junitxml", type=Path)
    args = p.parse_args()
    if args.action == "audit":
        if any(importlib.util.find_spec(name) is not None for name in ("luria", "clingo")):
            p.error("audit requires standalone environment without Luria or Clingo")
        loader = unittest.TestLoader()
        tests = list(flatten(loader.discover("tests")))
        if loader.errors:
            raise RuntimeError("\n".join(loader.errors))
        print(json.dumps(audit(tests), sort_keys=True))
        return 0
    if any(importlib.util.find_spec(name) is None for name in ("luria", "clingo")):
        p.error("targeted parity requires installed Luria and Clingo")
    command = [sys.executable, "-m", "pytest", "-q", "--durations=20"]
    if args.junitxml:
        command += ["--junitxml", str(args.junitxml)]
    command += [str(Path("tests") / (module + ".py")) for module in UPSTREAM_MODULES]
    print("PARITY_SCOPE=" + json.dumps(UPSTREAM_MODULES), flush=True)
    return subprocess.call(command)


if __name__ == "__main__":
    raise SystemExit(main())
