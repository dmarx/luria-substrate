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
    # A minimal concept scheme: definitions are attributed compositions,
    # not executable type contracts. Labels are not identity.
    desc=resolve(r,"description")
    concept=t.define_type(code="CONCEPT",closed=True,properties={desc:"Independently addressable conceptual definition; preferred label in its heading, not a structural constraint."})
    refers=t.define_predicate(code="concept-reference",target_types=[concept],properties={desc:"Explicit reference to a conceptual definition, not an assertion of satisfaction or structural classification."})
    terms=source("SRC-ADDRESSABILITY-DISCUSSION","https://github.com/dmarx/luria-substrate/issues/95#issuecomment-7636782436","Owner-directed terminology discussion")
    def composition(code,body,typ,**kwargs):
        body="\n## "+body+"\n"
        f=t.fragment(body,authors=["ChatGPT"])
        return t.composition([Placement.slice(f,0,len(body))],code=code,type_id=typ,**kwargs)
    a=composition("CONCEPT-ADDRESSABILITY","Addressability\n\nCapability of explicit reference through a resolvable address. An address is a reference value interpreted in a resolution context; it need not encode storage location or ordering.",concept)
    ia=composition("CONCEPT-INDEPENDENT-ADDRESSABILITY","Independent addressability\n\nCapability of reference as a distinct subject in its own right. A revision, occurrence or span may suffice; a separate UUID is not universally required. A positional index denotes a position in an ordered collection; a lookup index facilitates retrieval. Neither is required by addressability.",concept)
    t.relate(ia,refers,a)
    t.relate(resolve(r,"DP-014"),refers,ia)
    t.relate(resolve(r,"REQ-001"),refers,ia)
    ds=source("SRC-RUNTIME-INDEPENDENCE","https://github.com/dmarx/luria-substrate/issues/97#issuecomment-7636711739","Owner-directed independently addressed dependency commitment; existing README no runtime dependencies")
    rd=composition("CONCEPT-RUNTIME-INDEPENDENCE","Runtime dependency independence\n\nCore execution requires no third-party Python packages beyond supported Python and its standard library, including SQLite support. This does not exclude optional integrations, development or test tools.",concept)
    goal=composition("GOAL-002","Preserve operational independence\n\nMinimize unnecessary coupling and external prerequisites for using, maintaining and evolving the substrate.",resolve(r,"GOAL"),standing=resolve(r,"Active"))
    req=composition("REQ-002","Preserve core runtime dependency independence\n\nThe core substrate must be usable without third-party Python runtime packages. Optional integrations and development, testing and publication dependencies are distinct.",resolve(r,"REQUIREMENT"),standing=resolve(r,"Active"),properties={resolve(r,"acceptance-criteria"):["Core package metadata has no required third-party runtime dependencies.","Core import, journal replay and representative native operations pass in a clean supported Python environment without optional packages."]})
    t.relate(req,resolve(r,"motivated-by-goal"),goal)
    t.relate(req,refers,rd)
    reuse=composition("GL-017","Prefer reuse over unnecessary reinvention\n\nUse mature external tools when they adequately serve the purpose and reduce maintenance burden. Evaluate scope, reliability, portability, replacement cost and the commitments at stake. Distinguish runtime dependencies from test, development and optional publication dependencies. Do not maintain bespoke infrastructure solely to avoid a test-only dependency.",resolve(r,"GUIDELINE"),standing=resolve(r,"Active"),properties={resolve(r,"style-guide"):True})
    t.relate(reuse,resolve(r,"origin"),ds)
    t.relate(reuse,resolve(r,"depends-on"),g)
    # The existing depends-on predicate is scoped to governing entries.
    # Give the requirement reliance its own explicitly typed predicate.
    grounds=t.define_predicate(code="grounded-in-requirement",source_types=[resolve(r,"GUIDELINE")],target_types=[resolve(r,"REQUIREMENT")],properties={desc:"Guideline motivated by an explicit requirement; not evidence of satisfaction."})
    t.relate(reuse,grounds,req)
    t.relate(reuse,refers,rd)
    j.append(t)
    print("NATIVE_PREP_83="+json.dumps((Path(sys.argv[1])/"000083.json").read_text()))
