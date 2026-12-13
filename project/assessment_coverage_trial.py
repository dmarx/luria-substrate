"""Review candidates, not fulfillment judgments (#58, DP-005, DP-009).
An Active REQUIREMENT without a live typed discovery assertion is a
coverage candidate; this does not imply unsatisfied or inadequate evidence.
Run against a disposable journal, preserving the authoritative bytes.
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile

from luria_substrate import Placement, Selection
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.structured_selection import capture_selection
from luria_substrate.publication_profiles import select
from luria_substrate.publication import verify_bundle
from project.publication import publish

ROOT = Path(__file__).resolve().parents[1] / "record" / "transactions"


def run(source=ROOT):
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in source.glob("*.json")}
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "journal"
        shutil.copytree(source, copy)
        with Journal(copy, validate=check) as j:
            r = j.record
            source_head = r.head
            def oid(code):
                return resolve(r, code)
            def tx(reason):
                return r.transaction(actor="coverage-trial", reason=reason)
            t = tx("Select active requirements lacking live assessment discovery links")
            q = t.define_relational_query(version=8, variables={"requirement":"r"},
                parameters={"r":"type","a":"type","p":"predicate","s":"term"},
                edges=[], filters=[["requirement",["standing","s"]]], project=["requirement"],
                absent=[{"anchor":"requirement","predicate":"p","direction":"incoming",
                         "type":"a","filters":[]}], code="TRIAL-COVERAGE-QUERY")
            binding = t.bind(q, {"r":oid("REQUIREMENT"),"a":oid("REQUIREMENT-ASSESSMENT"),
                                 "p":oid("assesses-requirement"),"s":oid("Active")},
                             code="TRIAL-COVERAGE-BINDING")
            profile = t.create(type_id=oid("PUBLICATION-SPECIFICATION"),
                code="PUB-TRIAL-ASSESSMENT-COVERAGE",
                properties={oid("publication-definition"):{
                    "version":2,"scope":"rows",
                    "purpose":"Active requirements lacking live assessment discovery links",
                    "sections":[{"title":"Coverage candidates (not fulfillment judgments)",
                                 "binding":binding,"passages":{"requirement":None}}],
                    "renderers":["row-text-v1","row-html-v1"],
                    "defaults":["row-text-v1","row-html-v1"]}})
            j.append(t)

            def compare(r):
                def oid(code):
                    return resolve(r, code)
                raw = {i:r.revision(i) for i,_ in r.facts("identity")}
                live = {i:v for i,v in raw.items() if not v.data["withdrawn"]}
                candidates = {i for i,v in live.items()
                              if v.data["type_id"] == oid("REQUIREMENT")
                              and v.data["standing"] == oid("Active")}
                assessments = {i for i,v in live.items()
                               if v.data["type_id"] == oid("REQUIREMENT-ASSESSMENT")}
                covered = {v.data["relation"][2] for v in live.values()
                           if v.kind == "relation"
                           and v.data["relation"][0] in assessments
                           and v.data["relation"][1] == oid("assesses-requirement")}
                expected = candidates - covered
                cap = capture_selection(r,binding,{"requirement":None})
                selected = select(r,profile)
                assert selected.metadata["sections"][0]["selection"] == cap["selection"]
                rows = cap["selection"]["result"]["rows"]
                assert {row[0]["id"] for row in rows} == expected
                assert len(rows) == len(expected)
                for row, occurrence in zip(rows,cap["selection"]["occurrences"],strict=True):
                    cell = row[0]
                    rev = live[cell["id"]]
                    assert (cell["revision"],cell["commit"]) == (rev.number,rev.commit)
                    assert occurrence["identity"] == cell
                    assert occurrence["text"] == "".join(
                        r.revision(s["fragment"],1).data["text"]["content"][s["start"]:s["end"]]
                        for s in occurrence["sources"])
                return expected

            baseline = compare(r)
            print("BASELINE",json.dumps({"head":source_head,
                "codes":sorted(r.revision(i).data["code"] for i in baseline)}))
            destination = Path(tmp) / "publication"
            # Publish after closing the reader below; retain exact baseline
            # selection for comparison with the delivered manifest.
            baseline_selection = select(r,profile).metadata
            publish(copy,"PUB-TRIAL-ASSESSMENT-COVERAGE",destination=destination)
            manifest = verify_bundle(destination)
            assert manifest["profile"] == baseline_selection
            assert (destination / "view.md").read_text() == select(r,profile).text
            from html import escape
            assert escape(select(r,profile).text,quote=True) in (destination / "index.html").read_text()
            # Independent positive control even if the actual baseline is empty.
            t = tx("Create disposable Active requirement")
            body = "\n## Coverage fixture\n\nNot an actual commitment.\n"
            f = t.fragment(body)
            req = t.composition([Placement.slice(f,0,len(body))],code="TRIAL-COVERAGE-REQ",
                type_id=oid("REQUIREMENT"),standing=oid("Active"),
                properties={oid("acceptance-criteria"):["Fixture only"]})
            t.relate(req,oid("motivated-by-goal"),oid("GOAL-001"))
            j.append(t)
            assert req in compare(r)
            t = tx("Add explicit hypothetical assessment and discovery link")
            evidence = oid("OBS-057")
            a = t.annotate(Selection(req,1,((0,len(body)),)),oid("requirement-assessment-layer"),
                {"rationale":"Fixture only; not an assessment of actual fulfillment.",
                 "reasons":[[evidence,r.revision(evidence).number]]},
                type_id=oid("REQUIREMENT-ASSESSMENT"),code="TRIAL-COVERAGE-ASSESSMENT",
                properties={oid("assessment-outcome"):oid("assessment-partial")})
            link = t.relate(a,oid("assesses-requirement"),req)
            support = t.relate(a,oid("assessment-evidence"),evidence)
            j.append(t)
            assert req not in compare(r)
            t = tx("Withdraw assessment and independent assertions")
            for i in (a,link,support):
                t.withdraw(i)
            j.append(t)
            assert req in compare(r)
            t = tx("Change fixture standing without changing text")
            t.revise(req,standing=oid("Proposed"))
            j.append(t)
            assert req not in compare(r)
        with Journal(copy,validate=check) as j:
            assert req not in compare(j.record)
    assert hashes == {p.name:sha256(p.read_bytes()).hexdigest() for p in source.glob("*.json")}
    print("COVERAGE_TRIAL passed; source bytes unchanged")


if __name__ == "__main__":
    run()
