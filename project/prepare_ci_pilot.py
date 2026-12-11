"""Author native commitments before the CI pilot; use a disposable journal."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve

GUIDELINE = """\n## Preserve the ability to iterate quickly

Maintain short, reliable feedback cycles for consequential changes. Treat growing
development friction, including slow verification, cumbersome authoring, expensive
setup and delayed review, as maintenance signals. When feedback latency becomes
a significant bottleneck, prioritize proportionate improvements. Measure their
effects and preserve verification quality rather than purchasing speed through
reduced confidence. CI latency is a worked example, not a universal threshold.
"""

PROTOCOL = """\n## Measure CI feedback latency while preserving verification coverage

Compare pinned baseline and candidate at the same semantic test content, Python
versions, optional dependencies and runner class. Record elapsed workflow time,
queue/setup time, test execution time, and aggregate runner minutes separately.
Discover the complete unittest suite; partition by module to preserve fixtures.
Verify exact test-ID union and disjointness, including skips, failures and import
errors. Use deterministic allocation with recorded duration weights; collect
per-test timings and identify imbalance. Initially retain the complete parity
suite. Compare serial and parallel execution; distinguish scheduler noise,
runner contention and fixture overhead from genuine speedup. Do not infer
equivalence from green status alone. Evaluate redundant workflow triggers,
dependency-specific coverage and replay reuse separately. Record departures,
limitations and observations, pin execution provenance, and adopt changes only
after independent coverage and verification checks. Target 2–4 minute feedback,
not a universal acceptance threshold.
"""

with Journal(Path(sys.argv[1]), validate=check) as j:
    r=j.record
    assert r.head==82
    t=r.transaction(actor="ChatGPT",reason="Owner-endorsed iteration guideline and prospective CI latency protocol (#97)")
    def source(code,url,title):
        return t.create(code=code,type_id=resolve(r,"SOURCE"),properties={
            resolve(r,"source-locator"):url,resolve(r,"source-title"):title})
    s=source("SRC-ITERATION-CAPABILITY","https://github.com/dmarx/luria-substrate/issues/97#issuecomment-7636351481","Owner-endorsed iteration capability guideline")
    f=t.fragment(GUIDELINE,authors=["ChatGPT"])
    g=t.composition([Placement.slice(f,0,len(GUIDELINE))],code="GL-016",
        type_id=resolve(r,"GUIDELINE"),standing=resolve(r,"Active"),
        properties={resolve(r,"style-guide"):True})
    t.relate(g,resolve(r,"origin"),s)
    t.relate(g,resolve(r,"depends-on"),resolve(r,"GL-015"))
    f=t.fragment(PROTOCOL,authors=["ChatGPT"])
    p=t.composition([Placement.slice(f,0,len(PROTOCOL))],code="PROTOCOL-CI-LATENCY",
        type_id=resolve(r,"PROTOCOL"))
    j.append(t)
    print("NATIVE_PREP_83="+json.dumps((Path(sys.argv[1])/"000083.json").read_text()))
