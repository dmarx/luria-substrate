# Positive report-pattern controls (#132)

Follow-up to #152's clean-corpus baseline, which matched nine empty
sets over 13,778 documents. This experiment adds synthetic controls to
a disposable checkout of the exact same pinned source. It never changes
the source ontology or existing files and removes its generated documents
in finally. Each stage invokes a separate upstream evaluator process.

For each reported pattern: one positive typed edge and one wrong-standing
near miss. Add a second proposed premise for the same Active claim, and
an Open question with an Active answer written solely as answered_by.
The expected upstream match set is ten direct positive pairs plus one
converse-only pair; the independent authored-reference scan must omit
only the latter. Compare exact path-ordered pairs and diagnostic strings,
not just counts. A first-subject pattern-ok directive should disposition
both premise matches without changing either match set; changing the
anchor standing should retire both and make that directive stale.

The upstream interpreted held relation may differ from the direct
authored scan; the converse-only case explicitly tests that boundary.
If the upstream reader does not interpret this case as expected, retain
the intermediate artifact and investigate rather than rewriting the
oracle to pass. No new authored Nucleation claims, lint policy or native
commitment standing. Verification pending. Stacked on #152.

## Failed first control run

[Run 49079192662](https://github.com/dmarx/luria-substrate/actions/runs/49079192662)
failed; [retained artifact](https://github.com/dmarx/luria-substrate/actions/runs/49079192662/artifacts/16661667435).
Direct authored scan found ten seeded matches; upstream found none.
The fixture used six-digit numbers while pinned reader contract.py's
_REF_CODE_RE recognizes numbered references with one to four digits.
That makes the fixture outside the reference grammar (the document
listing itself tolerates more digits). Change to collision-checked
9901–9999 codes, retain the exact positive and converse expectations,
and rerun. The failed comparison does not establish a native matcher
bug or genuine held-relation mismatch. Corrected [run 49079681789](https://github.com/dmarx/luria-substrate/actions/runs/49079681789)
passed all exact pair and disposition assertions; [full three-stage artifact](https://github.com/dmarx/luria-substrate/actions/runs/49079681789/artifacts/16661563781).

| Stage | Direct authored pairs | Upstream interpreted pairs | Acknowledged matches | Stale directives |
|---|---:|---:|---:|---:|
| Positive | 10 | 11 | 0 | 0 |
| Acknowledged | 10 | 11 | 2 | 0 |
| Anchor standing changed | 8 | 9 | 0 | 1 |

The only interpreted-only pair throughout is
(QUESTION-9929, CLAIM-9930), the seeded converse-only answer.
All nine wrong-standing controls remain absent. Exact expected
unacknowledged diagnostic strings also agree. This is evidence for
a distinction between authored and interpreted relations, not license
to materialize a converse as an authored assertion. The fixture
was removed and the checkout returned to clean state.

This experiment verifies upstream positive controls; the native
synthetic nine-pattern fixture (#152) is independently checked.
It does not establish full native import, held-relation interpretation,
or persisted acknowledgement provenance parity.
