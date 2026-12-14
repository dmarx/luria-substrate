"""Native review-inbox query comparison, with explicit independent oracle."""
from __future__ import annotations
import json
import statistics
import sys
import time
from pathlib import Path
from luria_substrate.journal import Journal
from project.review_inbox_trial import oracle, codes
from sandbox.ladybug.native_projection import project, execute

EVIDENCE = """MATCH (d:Object)
WHERE d.type_id=$decision AND NOT d.withdrawn AND d.standing IN $provisional
AND NOT EXISTS { MATCH (d)-[e:ASSERTS]->(s:Object)
 WHERE e.predicate=$evidence AND s.type_id=$source AND NOT s.withdrawn }
RETURN d.id ORDER BY d.code,d.id"""
PREMISE = """MATCH (d:Object)-[e:ASSERTS]->(p:Object)
WHERE d.type_id=$decision AND NOT d.withdrawn AND d.standing IN $provisional
AND e.predicate=$depends AND p.type_id=$decision AND NOT p.withdrawn AND p.standing<>$active
RETURN DISTINCT d.id,p.id,d.code,p.code ORDER BY d.code,p.code,d.id,p.id"""

def main(out: Path) -> None:
    with Journal("record/transactions") as j:
        r=j.record
        ids=codes(r)
        expected=oracle(r)
        # Stage the same bounded query definitions as the existing native
        # review trial, without changing the source journal.
        t=r.transaction(actor="pilot",reason="Disposable review comparison")
        provisional=["or",["standing","p"],["standing","f"]]
        q=t.define_relational_query(version=8,variables={"decision":"d"},
            parameters={"d":"type","s":"type","e":"predicate","p":"term","f":"term"},
            edges=[],filters=[["decision",provisional]],project=["decision"],
            absent=[{"anchor":"decision","predicate":"e","direction":"outgoing","type":"s","filters":[]}])
        ev=t.bind(q,{"d":ids["DECISION"],"s":ids["SOURCE"],"e":ids["evidence"],"p":ids["Proposed"],"f":ids["Deferred"]})
        q=t.define_relational_query(version=8,variables={"decision":"d","premise":"d"},
            parameters={"d":"type","dep":"predicate","p":"term","f":"term","a":"term"},
            edges=[["decision","dep","premise"]],filters=[["decision",provisional],["premise",["not",["standing","a"]]]],project=["decision","premise"])
        pr=t.bind(q,{"d":ids["DECISION"],"dep":ids["depends-on"],"p":ids["Proposed"],"f":ids["Deferred"],"a":ids["Active"]})
        t.commit()
        db,c,stats=project(r,out/"review-self.lbug")
        try:
            params={"decision":ids["DECISION"],"source":ids["SOURCE"],"evidence":ids["evidence"],"provisional":[ids["Proposed"],ids["Deferred"]]}
            pp={"decision":ids["DECISION"],"depends":ids["depends-on"],"active":ids["Active"],"provisional":params["provisional"]}
            samples=[]
            # Compare selection only. Native maintained reads include revision
            # pins; graph returns IDs, then separately check their current pins.
            for name,query,p,binding,n in (("evidence",EVIDENCE,params,ev,1),("premise",PREMISE,pp,pr,2)):
                for k in range(21):
                    start=time.perf_counter_ns()
                    rows=execute(c,query,p)
                    actual=[tuple(row[:n]) for row in rows]
                    graph_ns=time.perf_counter_ns()-start
                    start=time.perf_counter_ns()
                    native=r.query_result(binding)
                    native_ns=time.perf_counter_ns()-start
                    native_rows=[tuple(cell["id"] for cell in row) for row in native["rows"]]
                    assert actual==expected[name],(name,actual,expected[name])
                    assert sorted(native_rows)==sorted(expected[name]),name
                    for row in native["rows"]:
                        for cell in row:
                            got=execute(c,"MATCH (o:Object)-[:HAS_REVISION]->(v:Revision) WHERE o.id=$id AND o.revision=v.number RETURN v.number,v.commit_number",{"id":cell["id"]})
                            assert got==[(cell["revision"],cell["commit"])]
                    samples.append({"name":name,"round":k,"graph_ns":graph_ns,"native_ns":native_ns,"count":len(actual)})
            report={"projection":stats,"samples":samples,"median_ms":{name:{key:statistics.median(x[key] for x in samples if x["name"]==name and x["round"]>0)/1e6 for key in ("graph_ns","native_ns")} for name in ("evidence","premise")},"limits":["native maintained read vs fresh graph selection, not matched end-to-end costs","native result includes pins, graph pin checks outside timer","no mutation or synchronization timing","empty result is valid; blocked binding semantics not compared"]}
            (out/"review-comparison.json").write_text(json.dumps(report,indent=2))
            print("REVIEW_COMPARISON",json.dumps({k:v for k,v in report.items() if k!="samples"}),flush=True)
        finally:
            c.close();db.close()

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
