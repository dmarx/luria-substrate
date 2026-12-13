"""Prepare descriptions and observation registration after metadata support."""
import argparse
import json
from pathlib import Path

from luria_substrate import Placement
from luria_substrate.documentation import inspect, review_document
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.publication_profiles import select

DESCRIPTIONS = {
    "UNDERTAKING-SUBSTRATE": "The overarching Substrate project. Explicit applicability is distinct from legacy unrepresented scope.",
    "UNDERTAKING-ONBOARDING": "Establishing and investigating a collaborator's operational familiarity with the project.",
    "QUERY-PROCEDURE-REQUIREMENTS": "Select requirements a supplied procedure intends to address. Does not establish applicability or fulfillment.",
    "ONBOARDING-PROCEDURE-REQUIREMENTS": "Requirements addressed by the registered onboarding protocol.",
    "QUERY-CONTEXT-REQUIREMENTS": "Select requirements with an explicit applicability assertion to the supplied context; no inferred inheritance.",
    "ONBOARDING-CONTEXT-REQUIREMENTS": "Requirements explicitly applicable to the onboarding undertaking.",
    "ONBOARDING-PROTOCOL-REQUIREMENTS": "Requirements explicitly applicable to the particular onboarding protocol.",
    "QUERY-CONTEXT-COMMITMENTS": "Select explicitly applicable commitments using the dynamic conceptual commitment hierarchy; no inference from motivation or standing.",
    "SUBSTRATE-CONTEXT-COMMITMENTS": "Commitments explicitly applicable to the overarching Substrate undertaking.",
    "QUERY-UNSCOPED-COMMITMENTS": "Select commitments with no live authored applicability edge. Missing scope is not universal scope.",
    "UNSCOPED-COMMITMENTS": "The current unclassified applicability inventory, not a count of governance deficiencies.",
    "VIEW-ONBOARDING-REQUIREMENTS": "Live selection of requirements addressed by the onboarding protocol.",
    "VIEW-ONBOARDING-CONTEXT": "Live selection of requirements scoped to onboarding as an undertaking.",
    "VIEW-ONBOARDING-PROTOCOL-SCOPE": "Live selection of requirements specifically scoped to the registered protocol.",
    "VIEW-SUBSTRATE-CONTEXT": "Live project-scoped commitment selection.",
    "VIEW-UNSCOPED-COMMITMENTS": "Live selection of commitments with unrepresented applicability.",
    "VIEW-ONBOARDING-PROTOCOL": "Ordered registered experimental procedure, not a record of execution.",
    "VIEW-ONBOARDING-COMMITMENTS": "Complete dynamically discovered commitment inventory, independent of applicability and standing."
}

def prepare(root):
    with Journal(root, validate=check) as j:
        r=j.record
        assert r.head==120
        def oid(code): return resolve(r,code)
        desc=oid("description")
        before={c:r.query_result(oid(c)) for c in DESCRIPTIONS if r.get(oid(c)).kind=="query_binding"}
        t=r.transaction(actor="ChatGPT",reason="Describe onboarding definitions using merged native metadata support; register preparation observations")
        for code,description in DESCRIPTIONS.items():
            v=r.get(oid(code))
            t.revise(v.id,properties={**v.data["properties"],desc:description})
        def source(code,title,url):
            return t.create(code=code,type_id=oid("SOURCE"),properties={oid("source-title"):title,oid("source-locator"):url})
        metadata=source("SRC-REALIZATION-DESCRIPTION","Merged realization metadata support and tests","https://github.com/dmarx/luria-substrate/pull/164")
        review=source("SRC-ONBOARDING-HANDOFF-DIALOGUE","Participant report of owner correction on actionable handoff; PR tracks implementation","https://github.com/dmarx/luria-substrate/pull/163")
        timing=source("SRC-CI-MAIN-TIMINGS","Main regression workflow measured test timings","https://github.com/dmarx/luria-substrate/actions/runs/49139303114")
        for code,title,body,evidence in [
            ("OBS-067","Realization metadata capability was narrower than addressability",
             "Owner asked why named queries had no descriptions. The prior realization envelope rejected nonempty properties, despite the ordinary description field already existing. PR 164 permits optional native properties for queries, bindings and views and passed comprehensive verification. Description-only changes preserve selected members in the test fixture, but revision-pinned manifests and freshness can change. This does not establish a universal description obligation or unrestricted metadata mutation on immutable historical objects.",metadata),
            ("OBS-068","Local progress reports obscured an actionable merge dependency",
             "During preparation of PRs 163 and 164 the collaborator repeatedly reported no owner action required while serializing progress around owner review and merge. The owner explicitly challenged that contradiction. PR 164 was promoted and merged; PR 163 then integrated its library support. This participant-reported failure concerns actionable handoff under GL-019, not a measured general limitation of agents. Distinguish independently executable next steps from decisions requiring owner intervention; do not use draft status to conceal an actual dependency.",review),
            ("OBS-069","Full regression iteration latency and stale scheduling weights",
             "Main run 49139303114 took 318 seconds. Python 3.11 emitted 233 test timings; shard execution estimates reconstructed from them were 184.116, 256.773, 125.398 and 184.904 seconds. Reweighting the existing module-preserving algorithm predicts 187.604, 187.607, 187.602 and 188.377 seconds, a 26.6 percent reduction in the slowest execution estimate, not a measured wall-clock improvement. Runner allocation delays reached 90 seconds across the matrix. PR 165 preserves coverage and investigates this scheduling intervention. Repeated full-journal reconstruction is a hypothesis requiring profiling.",timing)]:
            text="\n## "+title+"\n\n"+body+"\n"
            f=t.fragment(text,authors=["ChatGPT"])
            o=t.composition([Placement.slice(f,0,len(text))],code=code,type_id=oid("OBSERVATION"),standing=oid("Active"))
            t.relate(o,oid("evidence"),evidence)
        j.append(t)
        for code,old in before.items():
            new=r.query_result(oid(code))
            assert old["members"]==new["members"],code
        assert not r.findings() and not r.obligations()
        # The authored metadata is exposed through the existing generic
        # descriptive publication selector, without special field semantics.
        from luria_substrate.ontology_publication import ontology_selection
        text,sections,inputs=ontology_selection(r,{"kinds":["query","query_binding","view"],"description_field":desc,"include_withdrawn":False,"purpose":"Realization descriptions"})
        by_id={e["id"]:e for s in sections for e in s["members"]}
        for code,d in DESCRIPTIONS.items():
            v=r.get(oid(code))
            assert v.data["properties"][desc]==d
            if v.kind in {"query","query_binding","view"}:
                assert by_id[v.id]["description"]==d
        print("DESCRIBED",len(DESCRIPTIONS),"UNCHANGED_BINDINGS",len(before),flush=True)
        for code in ("PASS-AUTHORITY","PASS-REALIZATION","PASS-ACCEPTANCE","DOC-REQUIREMENTS","DOC-ROADMAP","DOC-STYLE-GUIDE","DOC-HANDOFF"):
            info=inspect(r,oid(code))
            print("REVIEW_STATE",code,info.status,json.dumps(info.changes),flush=True)
            if code=="DOC-HANDOFF":
                assert info.status=="stale"
                assert all(c["status"]=="fresh" for c in info.children) and not info.blockers
                # Exact changed inputs may include revision-pinned metadata;
                # inspect them before acknowledging in a separate transaction.
        assert select(r,oid("PUB-ONBOARDING")).text
    print("METADATA_ENTRY="+json.dumps((root/"000121.json").read_text()),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    prepare(p.parse_args().journal)
