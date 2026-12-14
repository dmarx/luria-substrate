"""Read-only full normalized document/edge baseline, #175 arm A."""
from __future__ import annotations
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import random
import sqlite3
import sys
import time
import statistics
from collections import defaultdict

import ladybug as lb
import pyarrow as pa
from project.nucleation_query_workloads import (
    read_source, argument_rows, rank_backlog, outline_rows, backlog_page,
)

# Arrow staging avoids CSV multiline/escaping ambiguity for body/frontmatter.
# Typed relationship tables are used for these actual consumers.
RELATIONS = ("concludes", "rests_on", "undercuts")
QUERIES = {
    "argued_for": (
        "MATCH (a:Document)-[:concludes]->(c:Document) WHERE a.scheme='ARG' AND c.scheme='CLAIM' RETURN DISTINCT c.code,a.code",
        "SELECT DISTINCT c.code,a.code FROM documents a JOIN edges e ON e.source=a.code AND e.relation='concludes' JOIN documents c ON c.code=e.target WHERE a.scheme='ARG' AND c.scheme='CLAIM'",
    ),
    "argued_from": (
        "MATCH (c:Document)<-[:concludes]-(a:Document)-[:rests_on]->(p:Document) WHERE a.scheme='ARG' AND c.scheme='CLAIM' AND p.scheme='CLAIM' AND a.status<>'Rejected' RETURN DISTINCT c.code,a.code,p.code",
        "SELECT DISTINCT c.code,a.code,p.code FROM documents a JOIN edges e ON e.source=a.code AND e.relation='concludes' JOIN documents c ON c.code=e.target JOIN edges f ON f.source=a.code AND f.relation='rests_on' JOIN documents p ON p.code=f.target WHERE a.scheme='ARG' AND c.scheme='CLAIM' AND p.scheme='CLAIM' AND a.status<>'Rejected'",
    ),
    "argued_for_undercut": (
        "MATCH (c:Document)<-[:concludes]-(a:Document)<-[:undercuts]-(u:Document) WHERE a.scheme='ARG' AND c.scheme='CLAIM' AND u.scheme='CLAIM' RETURN DISTINCT c.code,a.code,u.code",
        "SELECT DISTINCT c.code,a.code,u.code FROM documents a JOIN edges e ON e.source=a.code AND e.relation='concludes' JOIN documents c ON c.code=e.target JOIN edges f ON f.target=a.code AND f.relation='undercuts' JOIN documents u ON u.code=f.source WHERE a.scheme='ARG' AND c.scheme='CLAIM' AND u.scheme='CLAIM'",
    ),
    "backlog": (
        "MATCH (d:Document) WHERE d.scheme='LEAD' AND d.status='Open' AND d.delegation='agent' RETURN d.priority,d.urgency,d.code ORDER BY d.priority,d.urgency,d.code",
        "SELECT CASE WHEN json_type(frontmatter,'$.priority') IN ('integer','real','true','false') THEN CAST(json_extract(frontmatter,'$.priority') AS REAL) ELSE 50 END AS priority, CASE json_extract(frontmatter,'$.urgency') WHEN 'high' THEN 0 WHEN 'medium' THEN 1 WHEN 'low' THEN 2 ELSE 3 END AS urgency,code FROM documents WHERE scheme='LEAD' AND status='Open' AND json_extract(frontmatter,'$.delegation')='agent' ORDER BY priority,urgency,code",
    ),
}

def digest(rows):
    # Canonicalize numeric priority across SQL REAL and source integer values.
    rows=[tuple(float(v) if isinstance(v,(int,float)) else v for v in row) for row in rows]
    return hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def result_rows(result):
    try:
        return [tuple(row) for row in result]
    finally:
        result.close()

def bulk(conn, name, columns):
    # COPY looks up the local Arrow table by variable name.
    arrow_input = pa.table(columns)
    if len(arrow_input):
        result_rows(conn.execute(f"COPY {name} FROM arrow_input"))

def graph_build(conn, sql, out):
    t=time.perf_counter()
    result_rows(conn.execute("CREATE NODE TABLE Document(code STRING PRIMARY KEY, scheme STRING, status STRING, title STRING, version INT64, path STRING, frontmatter STRING, body STRING, priority DOUBLE, urgency INT64, delegation STRING)"))
    rows=sql.execute("SELECT code,scheme,status,title,version,path,frontmatter,body FROM documents ORDER BY code").fetchall()
    codes={r[0] for r in rows}
    cols=defaultdict(list)
    for row in rows:
        m=json.loads(row[6])
        p=m.get("priority")
        extra=(float(p) if isinstance(p,(int,float)) else 50.0,{"high":0,"medium":1,"low":2}.get(m.get("urgency"),3),m.get("delegation") if isinstance(m.get("delegation"),str) else "")
        for name,value in zip(("code","scheme","status","title","version","path","frontmatter","body","priority","urgency","delegation"),row+extra):
            cols[name].append(value)
    bulk(conn,"Document",cols)
    # Preserve every exported edge, including unresolved endpoints, as an
    # independent raw record. Local typed projections are a separate layout.
    result_rows(conn.execute("CREATE NODE TABLE RawEdge(id INT64 PRIMARY KEY, source STRING, relation STRING, target STRING, because STRING)"))
    result_rows(conn.execute("CREATE REL TABLE Edge(FROM Document TO Document, relation STRING, because STRING)"))
    for name in RELATIONS:
        result_rows(conn.execute(f"CREATE REL TABLE {name}(FROM Document TO Document, because STRING)"))
    edges=sql.execute("SELECT source,relation,target,because FROM edges ORDER BY source,relation,target,because").fetchall()
    bulk(conn,"RawEdge",{"id":list(range(len(edges))),"source":[e[0] for e in edges],"relation":[e[1] for e in edges],"target":[e[2] for e in edges],"because":[e[3] for e in edges]})
    local=[e for e in edges if e[0] in codes and e[2] in codes]
    bulk(conn,"Edge",{"src":[e[0] for e in local],"dst":[e[2] for e in local],"relation":[e[1] for e in local],"because":[e[3] for e in local]})
    for name in RELATIONS:
        subset=[e for e in local if e[1]==name]
        bulk(conn,name,{"src":[e[0] for e in subset],"dst":[e[2] for e in subset],"because":[e[3] for e in subset]})
    fields=sql.execute("SELECT code,field,position,value FROM fields ORDER BY code,field,position,value").fetchall()
    result_rows(conn.execute("CREATE NODE TABLE Field(id INT64 PRIMARY KEY, field STRING, position INT64, value STRING)"))
    result_rows(conn.execute("CREATE REL TABLE HAS_FIELD(FROM Document TO Field)"))
    bulk(conn,"Field",{"id":list(range(len(fields))),"field":[f[1] for f in fields],"position":[f[2] for f in fields],"value":[f[3] for f in fields]})
    bulk(conn,"HAS_FIELD",{"src":[f[0] for f in fields],"dst":list(range(len(fields)))})
    observed={"documents":result_rows(conn.execute("MATCH (d:Document) RETURN count(d)"))[0][0],
              "raw_edges":result_rows(conn.execute("MATCH (e:RawEdge) RETURN count(e)"))[0][0],
              "local_edges":result_rows(conn.execute("MATCH ()-[e:Edge]->() RETURN count(e)"))[0][0],
              "fields":result_rows(conn.execute("MATCH (f:Field) RETURN count(f)"))[0][0]}
    expected={"documents":len(rows),"raw_edges":len(edges),"local_edges":len(local),"fields":len(fields)}
    assert observed==expected,(observed,expected)
    # Exact local edge multiset and complete source document/field identities,
    # not just the count. Body/frontmatter equality included.
    actual=result_rows(conn.execute("MATCH (s:Document)-[e:Edge]->(t:Document) RETURN s.code,e.relation,t.code,e.because"))
    assert sorted(actual)==sorted(local),"local edge rows differ"
    assert sorted(result_rows(conn.execute("MATCH (d:Document) RETURN d.code,d.scheme,d.status,d.title,d.version,d.path,d.frontmatter,d.body")))==rows,"document rows differ"
    assert sorted(result_rows(conn.execute("MATCH (d:Document)-[:HAS_FIELD]->(f:Field) RETURN d.code,f.field,f.position,f.value")))==fields,"field rows differ"
    assert sorted(result_rows(conn.execute("MATCH (e:RawEdge) RETURN e.source,e.relation,e.target,e.because")))==edges,"raw edge rows differ"
    return {"counts":observed,"external_or_unresolved_edge_rows":len(edges)-len(local),"build_and_verify_seconds":time.perf_counter()-t}

def timed(engine, conn, query):
    start=time.perf_counter_ns()
    if engine=="graph":
        result=conn.execute(query)
        ready=time.perf_counter_ns()
        try:
            first=tuple(result.get_next()) if result.has_next() else None
            first_ns=time.perf_counter_ns()
            rows=[] if first is None else [first]
            while result.has_next():
                rows.append(tuple(result.get_next()))
        finally:
            result.close()
    else:
        result=conn.execute(query)
        ready=time.perf_counter_ns()
        first=result.fetchone()
        first_ns=time.perf_counter_ns()
        rows=[] if first is None else [tuple(first),*map(tuple,result.fetchall())]
        result.close()
    return rows,{"execute_ns":ready-start,"first_row_ns":first_ns-start,"full_ns":time.perf_counter_ns()-start}

def main(root,out):
    out.mkdir(exist_ok=True)
    docs,hashes=read_source(root)
    expected={k:sorted(v) for k,v in argument_rows(docs).items()}
    expected["backlog"]=rank_backlog(docs,delegation="agent")
    published=outline_rows((root/"docs/arguments-by-conclusion.md").read_text())
    for k,v in published.items(): assert set(expected[k])==v,k
    count,top=backlog_page((root/"docs/backlog/README.md").read_text())
    assert count==len(expected["backlog"]) and top==[r[2] for r in expected["backlog"][:15]]
    (out/"expected.json").write_text(json.dumps({"hashes":hashes,"rows":expected},indent=2))
    dbpath=out/"graph.lbug"
    assert not dbpath.exists()
    sql=sqlite3.connect((out/"source.sqlite").resolve().as_uri()+"?mode=ro",uri=True)
    db=lb.Database(str(dbpath),buffer_pool_size=512*1024**2,max_num_threads=2)
    conn=lb.Connection(db,num_threads=2)
    report={"runtime":platform.platform(),"python":sys.version,"ladybug":importlib.metadata.version("ladybug"),"sqlite":sqlite3.sqlite_version,"source_ref":"8c02008f6044ffd7e10cb9337726b4428e4ce72a","queries":QUERIES,"limitations":["all exported scheme documents, fields and raw edges; citations and journal tables not projected","local typed edge projections use exported edges, not a new converse/held normalizer","SQL control uses unmodified exported indexes, not tuned SQL","first-row latency includes engine execute; not proof of streaming","one initial import, warm paired queries; no native authoring or incremental maintenance comparison"]}
    try:
        report.update(graph_build(conn,sql,out))
        print("GRAPH_IMPORTED",report["counts"],flush=True)
        # Warm-up and measured order balanced within query, randomized by round.
        failures=[]
        with (out/"measurements.jsonl").open("w") as log:
            for round_id in range(-1,10):
                names=list(QUERIES)
                random.Random(175+round_id).shuffle(names)
                for i,name in enumerate(names):
                    order=("graph","sql") if (round_id+i)%2==0 else ("sql","graph")
                    for engine in order:
                        query=QUERIES[name][0 if engine=="graph" else 1]
                        rows,stats=timed(engine,conn if engine=="graph" else sql,query)
                        actual=rows if name=="backlog" else sorted(rows)
                        wanted=expected[name]
                        ok=actual==wanted
                        item={"query":name,"engine":engine,"round":round_id,"equal":ok,"count":len(actual),"expected_count":len(wanted),"digest":digest(actual),**stats}
                        if not ok:
                            item.update(missing=sorted(set(wanted)-set(actual)),extra=sorted(set(actual)-set(wanted)))
                            failures.append((name,engine))
                        log.write(json.dumps(item)+"\n");log.flush()
                        if round_id==-1: print(item,flush=True)
            report["failures"]=failures
        samples=[json.loads(line) for line in (out/"measurements.jsonl").read_text().splitlines()]
        report["warm_median_ms"]={name:{engine:statistics.median(x["full_ns"] for x in samples if x["query"]==name and x["engine"]==engine and x["round"]>=0)/1e6 for engine in ("graph","sql")} for name in QUERIES}
        print("WARM_MEDIANS",json.dumps(report["warm_median_ms"]),flush=True)
        assert not failures,failures
    finally:
        conn.close();db.close();sql.close()
        report["graph_bytes"]=sum(p.stat().st_size for p in ([dbpath] if dbpath.is_file() else dbpath.rglob("*")) if p.is_file())
        report["source_sqlite_bytes"]=(out/"source.sqlite").stat().st_size
        (out/"report.json").write_text(json.dumps(report,indent=2))
    print("BASELINE_COMPLETE",flush=True)

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
