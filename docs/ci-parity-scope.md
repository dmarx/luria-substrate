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

## Measured comparison and adoption disposition

Both arms used commit `c91a3f87985f39f1c3e7b7c95448acaa23b58b92`, Python 3.12,
and upstream Luria `6a9d836918445dae08bdeeaad90b2daa9b8c6bb8`.
The targeted PR job also performed the real sample import and reopen, while
the branch-only control measured the original full pytest invocation.

| Arm | Workflow | Job | Test step | Passed | Skipped |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full control | 374 s | 371 s | 354 s | 175 | 3 |
| Targeted | 34 s | 31 s | 10 s | 24 | 0 |

- [Full control run 48948861877](https://github.com/dmarx/luria-substrate/actions/runs/48948861877), job 150551046887, JUnit artifact 16606077093; pytest reported 353.62 s.
- [Targeted run 48948877920](https://github.com/dmarx/luria-substrate/actions/runs/48948877920), job 150551097640, sample and JUnit artifact 16606041122; pytest reported 9.16 s. Real upstream sample import and reopen both passed.
- [Prototype run 48948877924](https://github.com/dmarx/luria-substrate/actions/runs/48948877924): standalone discovery found 178 tests, including 22 upstream-dependent unittest skips, all in the five registered modules. Full sharded matrix passed in 181 s elapsed. Human and columnar publication also passed.

The measured test-step reduction is 97.2% and job-time reduction 91.6%
relative to the same-commit control. Relative to the previous full parity
workflow (268 s), targeted parity elapsed time decreased 87.3% in these
observations. The ordinary PR critical path shifted to the prototype matrix
(181 s). These are one run per arm on separate hosted runners with different
orchestration and contention, not a statistical performance estimate.
Counts and module registry were verified from logs; no independent exact
JUnit case-by-case comparison was performed. The artifact IDs retain the
original reports subject to Actions artifact retention.

Adopt the bounded scope on PR/main after final CI. Keep the complete
nightly/manual run to catch integration-environment interactions beyond
the explicit skip convention. Remove the branch-only measurement workflow
so it cannot become a permanent duplicate. Native evidence should be
registered with the next coordinated journal update; no competing native
head is authored here. The branch-protection API was unavailable to the
integration; existing parity job name is retained.
