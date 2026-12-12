# Targeted upstream parity CI pilot (#97)

The native governance parity requirement (ADR-008) is unchanged. The
standalone prototype matrix still discovers all unittest modules on each
supported Python version. PR and main parity jobs install the same pinned
upstream Luria and Clingo, run the registered upstream-sensitive modules,
and retain the real sample import, reopen assertions and artifacts.
Nightly and manual parity jobs still run the full pytest suite with the
upstream dependency installed.

The registry in `project/parity_scope.py` covers the five modules identified
by inspecting all existing test files. New dependency-sensitive unittest
tests must use a skip reason identifying Luria or Clingo when the dependency
is absent and register the containing module. Standalone discovery checks
this convention and fails if a skipped upstream test escapes the registry
or a registered module disappears. The audit cannot infer arbitrary
conditional runtime behavior or pytest-only tests; the full scheduled and
manual run is the backstop for interactions outside the registered subset.
No runtime dependency is added to the standalone package.

For local validation:

```sh
# Without the optional dependencies:
python -m project.parity_scope audit
# With pinned Luria/Clingo and the test extra installed:
python -m project.parity_scope run
```

Baseline: PR #106 parity run 48948050671 took 268 seconds elapsed,
265 seconds job time and 244 seconds in its full pytest step (178 passed,
3 skipped). The real sample import and reopen were both below the
one-second step timestamp resolution. Prototype CI took 184 seconds
elapsed. These are historical single-run observations, not a controlled
causal estimate. A same-revision full-suite control and targeted result
should be compared using test counts and separate execution/job/workflow
times. This CI-only change does not append a competing native journal
transaction while #87 is in progress.
