"""Scoped review inbox trial over a disposable copy of the native journal.

No new generic execution machinery or policy: authored row bindings select
candidate rows; the existing structured-selection adapter realizes exact
passages. The source journal is never modified.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile

from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate import Placement, BlockedView
from project.structured_selection import capture_selection, render, stage_capture, read_capture, freshness


def codes(r):
    return {name:resolve(r,name) for name in (
        "DECISION","SOURCE","Active","Proposed","Deferred","evidence","depends-on",
        "origin","source-title","source-locator","promotion-condition")}


def author(j):
    r=j.record
    ids=codes(r)
    t=r.transaction(actor="review-inbox-fixture",reason="Author scoped review-candidate selections in disposable journal")
    p={"d":"type","s":"type","e":"predicate","p":"term","f":"term"}
    provisional=["or",["standing","p"],["standing","f"]]
    q=t.define_relational_query(version=8,variables={"decision":"d"},parameters=p,edges=[],
        filters=[["decision",provisional]],project=["decision"],
        absent=[{"anchor":"decision","predicate":"e","direction":"outgoing","type":"s","filters":[]}],
        code="TRIAL-INBOX-EVIDENCE-DEFINITION")
    evidence=t.bind(q,{"d":ids["DECISION"],"s":ids["SOURCE"],"e":ids["evidence"],
                      "p":ids["Proposed"],"f":ids["Deferred"]},code="TRIAL-INBOX-EVIDENCE")
    p={"d":"type","dep":"predicate","p":"term","f":"term","a":"term"}
    q=t.define_relational_query(version=8,variables={"decision":"d","premise":"d"},parameters=p,
        edges=[["decision","dep","premise"]],
        filters=[["decision",provisional],["premise",["not",["standing","a"]]]],
        project=["decision","premise"],code="TRIAL-INBOX-PREMISE-DEFINITION")
    premise=t.bind(q,{"d":ids["DECISION"],"dep":ids["depends-on"],"p":ids["Proposed"],
                     "f":ids["Deferred"],"a":ids["Active"]},code="TRIAL-INBOX-PREMISE")
    # Native explicit ordering, not presentation-side selection.
    bindings={}
    for label,source,cols in (("evidence",evidence,["decision"]),("premise",premise,["decision","premise"])):
        expr=["input","src",[[col,"d"] for col in cols]]
        names=[col+"_code" for col in cols]
        expr=["extend",expr,[[name,["text"],["as","text",["code",col]]]
                             for name,col in zip(names,cols,strict=True)]]
        expr=["order",expr,[[name,"asc"] for name in names]]
        q=t.define_composition_query(version=11,parameters={"src":"query_binding","d":"type"},
            expression=expr,code="TRIAL-INBOX-"+label.upper()+"-ORDER-DEFINITION")
        bindings[label]=t.bind(q,{"src":source,"d":ids["DECISION"]},
            code="TRIAL-INBOX-"+label.upper()+"-ORDER")
    j.append(t)
    return bindings


def oracle(r):
    """Independent raw revision scan: exact pairs, not query or derived access paths."""
    ids=codes(r)
    raw={oid:r.revision(oid) for oid,_ in r.facts("identity")}
    live={oid:v for oid,v in raw.items() if not v.data["withdrawn"]}
    provisional={oid for oid,v in live.items() if v.data["type_id"]==ids["DECISION"]
                 and v.data["standing"] in (ids["Proposed"],ids["Deferred"])}
    premises={oid for oid,v in live.items() if v.data["type_id"]==ids["DECISION"]
              and v.data["standing"]!=ids["Active"]}
    sources={oid for oid,v in live.items() if v.data["type_id"]==ids["SOURCE"]}
    edges={tuple(v.data["relation"]) for v in live.values() if v.kind=="relation"}
    evidenced={a for a,p,b in edges if p==ids["evidence"] and b in sources}
    pair={(a,b) for a,p,b in edges if p==ids["depends-on"] and a in provisional and b in premises}
    def key(row):
        return tuple(live[oid].data["code"] for oid in row)+row
    return {"evidence":sorted(((a,) for a in provisional-evidenced),key=key),
            "premise":sorted(pair,key=key)}


HEADINGS={"evidence":"Provisional decisions without a live SOURCE evidence link (scoped review candidates)",
          "premise":"Provisional decisions depending on a non-Active DECISION (scoped review candidates)"}
PASSAGES={"evidence":{"decision":None},"premise":{"decision":None,"premise":None}}


def select_inbox(r,bindings):
    expected=oracle(r)
    out={}
    with r.snapshot():
        for label,binding in bindings.items():
            capture=capture_selection(r,binding,PASSAGES[label])
            data=capture["selection"]
            n=len(PASSAGES[label])
            rows=data["result"]["rows"]
            actual=[tuple(cell["id"] for cell in row[:n]) for row in rows]
            if actual!=expected[label]:
                raise AssertionError(f"{label}: exact ordered row mismatch")
            for i,row in enumerate(rows):
                for k,cell in enumerate(row[:n]):
                    v=r.revision(cell["id"])
                    if (cell["revision"],cell["commit"],row[n+k])!=(v.number,v.commit,v.data["code"]):
                        raise AssertionError("incorrect source revision or code")
            for occurrence in data["occurrences"]:
                row_index,col=occurrence["path"]
                ident=rows[row_index][list(PASSAGES[label]).index(col)]
                if ident!=occurrence["identity"]:
                    raise AssertionError("wrong occurrence")
                source_text="".join(r.revision(s["fragment"],1).data["text"]["content"][s["start"]:s["end"]]
                                    for s in occurrence["sources"])
                if source_text!=occurrence["text"]:
                    raise AssertionError("wrong attributed source")
            outputs=render(capture,heading=HEADINGS[label])
            for span,entry in zip(outputs["manifest"]["occurrences"],data["occurrences"],strict=True):
                if outputs["text"][span["start"]:span["end"]]!=entry["text"]:
                    raise AssertionError("wrong rendered passage")
            out[label]={"capture":capture,"render":outputs}
    return out


def experiment(source,destination):
    destination.mkdir(parents=True,exist_ok=True)
    source_hashes={p.name:sha256(p.read_bytes()).hexdigest() for p in source.glob("*.json")}
    with tempfile.TemporaryDirectory() as tmp:
        copy=Path(tmp)/"transactions"
        shutil.copytree(source,copy)
        with Journal(copy,validate=check) as j:
            r=j.record
            original_head,original_digest=r.head,j.digest
            bindings=author(j)
            baseline=select_inbox(r,bindings)
            for label,value in baseline.items():
                for kind,ext in (("text","md"),("json","json")):
                    (destination/(label+"."+ext)).write_text(value["render"][kind],encoding="utf-8")
                (destination/(label+"-manifest.json")).write_text(json.dumps(value["render"]["manifest"],indent=2)+"\n")
            ids=codes(r)
            # Introduce one attributable proposed decision relying on a
            # non-Active proposed premise, with origin but no SOURCE evidence.
            t=r.transaction(actor="review-inbox-fixture",reason="Add discriminating provisional decision and premise")
            origin=t.create(code="TRIAL-INBOX-SOURCE",type_id=ids["SOURCE"],
                properties={ids["source-title"]:"Disposable review inbox source",
                            ids["source-locator"]:"https://github.com/dmarx/luria-substrate/issues/58"})
            def entry(code):
                body=f"\n## {code}\n\nDisposable trial only.\n"
                f=t.fragment(body)
                d=t.composition([Placement.slice(f,0,len(body))],code=code,type_id=ids["DECISION"],
                    standing=ids["Proposed"],properties={ids["promotion-condition"]:"Fixture only, not a promotion proposal"})
                t.relate(d,ids["origin"],origin)
                return d
            decision,premise=entry("TRIAL-INBOX-FIXTURE-DECISION"),entry("TRIAL-INBOX-FIXTURE-PREMISE")
            t.relate(decision,ids["depends-on"],premise)
            j.append(t)
            selected=select_inbox(r,bindings)
            expected=oracle(r)
            assert (decision,) in expected["evidence"] and (decision,premise) in expected["premise"]
            t=r.transaction(actor="review-inbox-fixture",reason="Capture exact trial selection")
            captures={label:stage_capture(t,binding,PASSAGES[label]) for label,binding in bindings.items()}
            j.append(t)
            frozen={label:read_capture(r,oid) for label,oid in captures.items()}
            assert all(freshness(r,value)=="fresh" for value in frozen.values())
            t=r.transaction(actor="review-inbox-fixture",reason="Add explicit evidence and promote only the fixture premise")
            edge=t.relate(decision,ids["evidence"],origin)
            t.revise(premise,standing=ids["Active"])
            j.append(t)
            select_inbox(r,bindings)
            expected=oracle(r)
            assert (decision,) not in expected["evidence"] and (decision,premise) not in expected["premise"]
            assert all(freshness(r,value)=="stale" for value in frozen.values())
            t=r.transaction(actor="review-inbox-fixture",reason="Withdraw only evidence, restoring review candidate")
            t.withdraw(edge)
            j.append(t)
            select_inbox(r,bindings)
            assert (decision,) in oracle(r)["evidence"]
            t=r.transaction(actor="review-inbox-fixture",reason="Withdraw selection binding to distinguish blocked from empty")
            t.withdraw(bindings["evidence"])
            j.append(t)
            assert freshness(r,frozen["evidence"])=="blocked"
            t=r.transaction(actor="review-inbox-fixture",reason="Restore selection binding")
            t.restore(bindings["evidence"])
            j.append(t)
            select_inbox(r,bindings)
        with Journal(copy,validate=check) as j:
            select_inbox(j.record,bindings)
            for label,oid in captures.items():
                assert read_capture(j.record,oid)==frozen[label]
        result={"source_head":original_head,"source_digest":original_digest,
            "baseline":{label:{"rows":len(value["capture"]["selection"]["result"]["rows"]),
                "codes":[row[len(PASSAGES[label]):] for row in value["capture"]["selection"]["result"]["rows"]]}
                for label,value in baseline.items()},
            "mutation_oracle":"passed","source_unchanged":True}
    assert source_hashes=={p.name:sha256(p.read_bytes()).hexdigest() for p in source.glob("*.json")}
    (destination/"summary.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print("REVIEW_INBOX_TRIAL",json.dumps(result,sort_keys=True))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("destination",type=Path)
    a=p.parse_args()
    experiment(a.source.resolve(),a.destination.resolve())
