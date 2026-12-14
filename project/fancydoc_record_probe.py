"""Compare existing native project material against the opt-in adapter.

Run on the pinned source journal, without modifying it. Optional evidence
registration uses Journal.append on a disposable copy after verification.
"""
import argparse
import base64
import json
from pathlib import Path
from luria_substrate import Placement, Selection
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from project import fancydoc_pilot as pilot


def probe(journal):
    with Journal(journal,validate=check) as j:
        r=j.record
        assert r.head==127
        counts={"head":r.head,"fragment_revisions":0,"composition_revisions":0,
                "selection_checks":0,"characters":0,"source_spans":0}
        with r.snapshot():
            for oid,kind in sorted(r.facts("identity")):
                if kind not in ("fragment","composition"):
                    continue
                for rev in r.history(oid):
                    native=r.realize(oid,rev.number)
                    other=pilot.realize(r,oid,rev.number)
                    assert native==other,(oid,rev.number)
                    counts[kind+"_revisions"]+=1
                    counts["characters"]+=len(native.text)
                    counts["source_spans"]+=len(native.sources)
                    if native.text:
                        n=len(native.text)
                        intervals=((0,1),(n-1,n)) if n>1 else ((0,1),)
                        selection=Selection(oid,rev.number,intervals)
                        assert pilot.read_selection(r,selection)==r.read_selection(selection)
                        assert pilot.origins(r,selection)==native.origins(selection)
                        counts["selection_checks"]+=1
        assert counts["fragment_revisions"] and counts["composition_revisions"]
        print("FANCYDOC_PROBE",json.dumps(counts,sort_keys=True),flush=True)
        return counts


def register(journal,counts,pr,run):
    with Journal(journal,validate=check) as j:
        r=j.record
        assert r.head==counts["head"]==127
        def oid(c): return resolve(r,c)
        assert r.resolve("OBS-075") is None and r.resolve("SRC-FANCYDOC-PILOT") is None
        t=r.transaction(actor="ChatGPT",reason="Record bounded opt-in FancyDoc compatibility experiment, not dependency adoption or requirement satisfaction")
        s=t.create(code="SRC-FANCYDOC-PILOT",type_id=oid("SOURCE"),properties={
            oid("source-title"):"Pinned FancyDoc adapter comparison, native head 127; dedicated CI run and contribution",
            oid("source-locator"):f"https://github.com/dmarx/luria-substrate/actions/runs/{run}"})
        body=("\n## Addressable material operations can be delegated without changing native persistence\n\n"
              f"PR #{pr} tests a project-only adapter against FancyDoc {pilot.FANCYDOC_SOURCE}. "
              f"At native head 127 it compared all {counts['fragment_revisions']} fragment and "
              f"{counts['composition_revisions']} composition revisions, including "
              f"{counts['source_spans']} source spans and {counts['selection_checks']} nonempty selection checks, "
              "against existing native realization, selection and source-map results. "
              "The separate synthetic fixtures exercise exact reanchoring, delegated edit staging, native "
              "FTS and annotation behavior, rollback, stale leases, captures, and bounded transfer "
              "of native composition history to normalized SQLite. "
              "No runtime dependency, default evaluator, plan, journal encoding or authority changed. "
              "The comparison shares native persistence and does not establish independent replay correctness, "
              "corpus-scale performance, full FancyDoc compatibility or requirement fulfillment. "
              "Richer intermediate FancyDoc lineage is not serialized into the existing native flat placement format.\n")
        f=t.fragment(body,authors=["ChatGPT"])
        o=t.composition([Placement.slice(f,0,len(body))],code="OBS-075",
                        type_id=oid("OBSERVATION"),standing=oid("Active"))
        t.relate(o,oid("evidence"),s)
        j.append(t)
        assert r.head==128 and not r.findings() and not r.obligations()
    with Journal(journal,validate=check) as j:
        assert j.record.head==128 and j.record.resolve("OBS-075")
    raw=(journal/"000128.json").read_bytes()
    encoded=base64.b64encode(raw).decode("ascii")
    for i in range(0,len(encoded),1800):
        print("FD_TX_CHUNK",i//1800,encoded[i:i+1800],flush=True)
    print("FD_TX_COMPLETE",len(encoded),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    p.add_argument("--review-pr",type=int)
    p.add_argument("--run",type=int)
    a=p.parse_args()
    counts=probe(a.journal)
    if a.review_pr and a.run:
        register(a.journal,counts,a.review_pr,a.run)
