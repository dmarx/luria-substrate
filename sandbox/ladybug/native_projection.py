"""Native history projection and bounded B/D comparison; disposable #175."""
from __future__ import annotations
import json, sys, time
from typing import Any
from sandbox.ladybug.contracts import material_selection
from pathlib import Path
import ladybug as lb
from luria_substrate import RealizationRecord
from luria_substrate.journal import Journal
from sandbox.ladybug.baseline import bulk, result_rows

def execute(c: lb.Connection, q: str, p: dict[str, Any] | None = None) -> list[tuple[Any, ...]]:
    return result_rows(c.execute(q,p) if p is not None else c.execute(q))

def snapshot(r: RealizationRecord) -> tuple[int, list[tuple[str, str]], list[tuple[str, int, int, str]], list[tuple[str, int]]]:
    with r.snapshot() as head:
        return head, sorted(r.facts("identity")), sorted(r.facts("revision")), sorted(r.facts("object_head"))

def project(r: RealizationRecord, path: Path) -> tuple[lb.Database, lb.Connection, dict[str, int | float]]:
    start=time.perf_counter()
    head,identities,revisions,heads=snapshot(r)
    read=time.perf_counter()
    db=lb.Database(str(path),buffer_pool_size=256*1024**2,max_num_threads=2)
    c=lb.Connection(db,num_threads=2)
    execute(c,"CREATE NODE TABLE Object(id STRING PRIMARY KEY, kind STRING, revision INT64, code STRING, type_id STRING, standing STRING, withdrawn BOOL)")
    execute(c,"CREATE NODE TABLE Revision(key STRING PRIMARY KEY, id STRING, number INT64, commit_number INT64, payload STRING)")
    execute(c,"CREATE REL TABLE HAS_REVISION(FROM Object TO Revision)")
    execute(c,"CREATE REL TABLE ASSERTS(FROM Object TO Object, assertion STRING, predicate STRING)")
    current=dict(heads); kinds=dict(identities)
    data={(oid,num):json.loads(raw) for oid,num,commit,raw in revisions}
    objects=[(oid,kind,current[oid],data[oid,current[oid]]) for oid,kind in identities]
    bulk(c,"Object",{"id":[x[0] for x in objects],"kind":[x[1] for x in objects],"revision":[x[2] for x in objects],"code":[x[3]["code"] or "" for x in objects],"type_id":[x[3]["type_id"] or "" for x in objects],"standing":[x[3]["standing"] or "" for x in objects],"withdrawn":[x[3]["withdrawn"] for x in objects]})
    keys=[f"{oid}@{num}" for oid,num,_,_ in revisions]
    bulk(c,"Revision",{"key":keys,"id":[x[0] for x in revisions],"number":[x[1] for x in revisions],"commit_number":[x[2] for x in revisions],"payload":[x[3] for x in revisions]})
    bulk(c,"HAS_REVISION",{"src":[x[0] for x in revisions],"dst":keys})
    edges=[(oid,*d["relation"]) for oid,kind,_,d in objects if kind=="relation" and not d["withdrawn"]]
    bulk(c,"ASSERTS",{"src":[x[1] for x in edges],"dst":[x[3] for x in edges],"assertion":[x[0] for x in edges],"predicate":[x[2] for x in edges]})
    built=time.perf_counter()
    assert sorted(execute(c,"MATCH (o:Object)-[:HAS_REVISION]->(v:Revision) RETURN o.id,v.number,v.commit_number,v.payload"))==revisions
    assert sorted(execute(c,"MATCH (o:Object) RETURN o.id,o.kind,o.revision"))==sorted((oid,kind,current[oid]) for oid,kind in identities)
    assert sorted(execute(c,"MATCH (a:Object)-[e:ASSERTS]->(b:Object) RETURN e.assertion,a.id,e.predicate,b.id"))==sorted(edges)
    stats={"head":head,"identities":len(identities),"revisions":len(revisions),"assertions":len(edges),"snapshot_ms":(read-start)*1000,"build_ms":(built-read)*1000,"verify_ms":(time.perf_counter()-built)*1000}
    return db,c,stats

def main(out: Path) -> None:
    report={}
    with Journal("record/transactions") as j:
        db,c,stats=project(j.record,out/"native-self.lbug")
        try:
            # Exact native assertion witnesses on the complete self-record.
            # Use an existing native binding for commitment discovery.
            r=j.record
            root=r.resolve("COMMITMENT"); pred=r.resolve("conceptual-subtype-of")
            b=r.resolve("QUERY-COMMITMENTS")
            native = material_selection(r.query_result(b))
            expected: set[str] = set(native["members"])
            # Explicit iterative typed closure using Cypher adjacency.
            seen={root};pending=[root]
            while pending:
                target=pending.pop()
                for (oid,) in execute(c,"MATCH (a:Object)-[e:ASSERTS]->(b:Object) WHERE b.id=$target AND e.predicate=$pred AND a.kind='type' AND NOT a.withdrawn RETURN DISTINCT a.id",{"target":target,"pred":pred}):
                    if oid not in seen: seen.add(oid);pending.append(oid)
            actual={oid for typ in seen for (oid,) in execute(c,"MATCH (o:Object) WHERE o.type_id=$typ AND NOT o.withdrawn AND o.kind IN ['fragment','composition'] RETURN o.id",{"typ":typ})}
            assert actual==expected,(sorted(expected-actual),sorted(actual-expected))
            report["self"]={**stats,"commitment_count":len(actual)}
        finally:
            c.close();db.close()
    # Independent hand-authored fixture: exact historical inventory and
    # independent assertions, not an implementation of native migration policy.
    with RealizationRecord(out/"native-fixture.db") as r:
        t=r.transaction(actor="pilot",reason="initial scope and independent supports")
        q=t.define_type();claim=t.define_type();answers=t.define_predicate()
        parent=t.create(type_id=q,code="Q119");a=t.create(type_id=claim)
        e1=t.relate(a,answers,parent);e2=t.relate(a,answers,parent)
        t.commit()
        stages=[]
        for step in range(4):
            if step:
                t=r.transaction(actor="pilot",reason=f"fixture stage {step}")
                if step==1:t.withdraw(e1)
                elif step==2:t.withdraw(e2)
                else:
                    t.revise(parent,code="Q119-remainder")
                    child=t.create(type_id=q,code="Q609")
                    t.relate(a,answers,child)
                t.commit()
            db,c,stats=project(r,out/f"fixture-{step}.lbug")
            try:
                got=execute(c,"MATCH (a:Object)-[e:ASSERTS]->(q:Object) WHERE e.predicate=$p RETURN DISTINCT a.id,q.id",{"p":answers})
                want=[(a,parent)] if step<2 else ([] if step==2 else [(a,child)])
                assert got==want,(step,got,want)
                old=execute(c,"MATCH (v:Revision) WHERE v.id=$id AND v.number=1 RETURN v.payload",{"id":parent})
                assert json.loads(old[0][0])["code"]=="Q119"
                support=execute(c,"MATCH (a:Object)-[e:ASSERTS]->(q:Object) WHERE e.predicate=$p RETURN e.assertion",{"p":answers})
                assert len(support)==[2,1,0,1][step]
                stages.append({**stats,"step":step,"pairs":len(got),"supports":len(support)})
            finally:c.close();db.close()
        report["fixture"]=stages
    report["limitations"]=["full snapshot projection on every stage, not incremental synchronization","native self-record maintained binding comparison plus hand-authored fixture; no direct graph authoring or enforcement","native payload retained verbatim, no claim of graph-native text realization or migration review","no matched native latency comparison; build and verification timings diagnostic only"]
    (out/"native-report.json").write_text(json.dumps(report,indent=2))
    print("NATIVE_PROJECTION",json.dumps(report),flush=True)

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
