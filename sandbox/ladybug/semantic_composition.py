"""Can declarative queries construct and compose semantic relations in-engine?"""
from __future__ import annotations
import json
from pathlib import Path
import sqlite3
import sys
import time
import ladybug as lb
from sandbox.ladybug.baseline import result_rows
from sandbox.ladybug.dialectic import ROUTES, oracle, reachable
from collections import defaultdict

# Authored Cypher, not an AST interpreter or text-to-query compiler.
BUILD = [
"""MATCH (p:Document)<-[e:Edge]-(r:Document)
WHERE p.scheme='CLAIM' AND r.scheme='CLAIM' AND e.relation='objects_to'
WITH DISTINCT p,r CREATE (p)-[:SemanticReply {role:'objection',witness:''}]->(r)""",
"""MATCH (p:Document)<-[e:Edge]-(w:Document)<-[f:Edge]-(r:Document)
WHERE p.scheme='CLAIM' AND w.scheme='ARG' AND r.scheme='CLAIM'
AND e.relation='concludes' AND f.relation='undercuts'
WITH DISTINCT p,r,w CREATE (p)-[:SemanticReply {role:'undercut',witness:w.code}]->(r)""",
"""MATCH (p:Document)-[e:Edge]->(w:Document)<-[f:Edge]-(r:Document)
WHERE p.scheme='CLAIM' AND w.scheme='THEORY' AND r.scheme='CLAIM'
AND e.relation='grounds' AND f.relation='denies'
WITH DISTINCT p,r,w CREATE (p)-[:SemanticReply {role:'denial-ground',witness:w.code}]->(r)""",
"""MATCH (p:Document)-[e:Edge]->(w:Document)<-[f:Edge]-(r:Document)
WHERE p.scheme='CLAIM' AND w.scheme='THEORY' AND r.scheme='CLAIM'
AND e.relation='corroborated_by' AND f.relation='denies'
WITH DISTINCT p,r,w CREATE (p)-[:SemanticReply {role:'denial-corroboration',witness:w.code}]->(r)""",
]
READ="MATCH (p:Document)-[e:SemanticReply]->(r:Document) RETURN p.code,r.code,e.role,e.witness"
REACH="MATCH (p:Document)-[:SemanticReply*1..8]->(r:Document) WHERE p.code=$root AND r.code<>$root RETURN DISTINCT r.code"

def exercise(c: lb.Connection, expected: set[tuple[str,str,str,str]], label: str) -> dict:
    def run(q,params=None):
        return result_rows(c.execute(q,params) if params is not None else c.execute(q))
    run("CREATE REL TABLE SemanticReply(FROM Document TO Document, role STRING,witness STRING)")
    start=time.perf_counter_ns()
    run("BEGIN TRANSACTION")
    try:
        for q in BUILD:run(q)
        run("COMMIT")
    except Exception:
        run("ROLLBACK")
        raise
    build_ms=(time.perf_counter_ns()-start)/1e6
    actual=run(READ)
    assert len(actual)==len(expected) and set(actual)==expected,(label, sorted(expected-set(actual))[:10], sorted(set(actual)-expected)[:10])
    adj=defaultdict(set)
    for p,r,_,_ in expected:adj[p].add(r)
    roots=sorted(adj,key=lambda x:(-len(reachable(adj,x,8)),x))[:5]
    if label=="synthetic":roots+=["C21","C24"]
    for root in roots:
        assert {x[0] for x in run(REACH,{"root":root})}==reachable(adj,root,8),root
    # Query consumer using the named relation, with witness multiplicity
    # and aggregate semantics retained in Cypher.
    actual_counts={r:(pairs,witnesses) for r,pairs,witnesses in run("MATCH (p:Document)-[e:SemanticReply]->(r:Document) RETURN r.code,count(DISTINCT p),count(e)")}
    expected_counts={r:(len({p for p,b,_,_ in expected if b==r}),sum(b==r for _,b,_,_ in expected)) for r in {b for _,b,_,_ in expected}}
    assert actual_counts==expected_counts
    # Rebuild with no host-side tuple transfer. Rollback must preserve old graph.
    run("BEGIN TRANSACTION")
    run("MATCH ()-[e:SemanticReply]->() DELETE e")
    assert run(READ)==[]
    run("ROLLBACK")
    assert set(run(READ))==expected
    run("BEGIN TRANSACTION")
    run("MATCH ()-[e:SemanticReply]->() DELETE e")
    for q in BUILD:run(q)
    run("COMMIT")
    assert len(run(READ))==len(expected) and set(run(READ))==expected
    return {"label":label,"rows":len(expected),"roots":roots,"build_ms":build_ms,"aggregate_rows":len(actual_counts),"rollback_rebuild":"passed"}

def main(out: Path) -> None:
    report=[]
    for filename,label in (("graph.lbug","real"),("dialectic-fixture.lbug","synthetic")):
        db=lb.Database(str(out/filename),buffer_pool_size=256*1024**2,max_num_threads=2)
        c=lb.Connection(db,num_threads=2)
        try:
            # Independent Python oracle only for verification, not construction.
            kinds=dict(result_rows(c.execute("MATCH (d:Document) RETURN d.code,d.scheme")))
            edges=result_rows(c.execute("MATCH (a:Document)-[e:Edge]->(b:Document) RETURN a.code,e.relation,b.code"))
            report.append(exercise(c,oracle(edges,kinds),label))
        finally:c.close();db.close()
    evidence={"results":report,"build":BUILD,"read":READ,"reach":REACH,"limits":["explicit materialization, not virtual relational query composition","whole semantic relation rebuild; no automatic dependency invalidation","no native definition/binding revision integration","no upstream template parity or attributed rendering"]}
    (out/"semantic-composition.json").write_text(json.dumps(evidence,indent=2))
    print("SEMANTIC_COMPOSITION",json.dumps(evidence),flush=True)

if __name__=="__main__":main(Path(sys.argv[1]).resolve())
