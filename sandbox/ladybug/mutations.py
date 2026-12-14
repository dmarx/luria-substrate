"""Matched graph/SQL mutation control; not native authoring or maintenance."""
import json, sqlite3, sys, time, statistics, random
from pathlib import Path
import ladybug as lb
from sandbox.ladybug.baseline import QUERIES, timed, result_rows, digest

def main(out):
    # Baseline graph is disposable; SQLite copy keeps original input intact.
    src=sqlite3.connect(out/"source.sqlite")
    sql=sqlite3.connect(out/"mutations.sqlite")
    src.backup(sql);src.close()
    sql.executescript("""
      CREATE INDEX IF NOT EXISTS pilot_edge_source ON edges(source,relation,target);
      CREATE INDEX IF NOT EXISTS pilot_edge_target ON edges(target,relation,source);
      CREATE INDEX IF NOT EXISTS pilot_doc_scope ON documents(scheme,status);
    """)
    sql.commit()
    db=lb.Database(str(out/"graph.lbug"),buffer_pool_size=512*1024**2,max_num_threads=2)
    graph=lb.Connection(db,num_threads=2)
    expected=json.loads((out/"expected.json").read_text())["rows"]
    expected={k:[tuple(x) for x in v] for k,v in expected.items()}
    # Real witness triple and a real agent backlog lead. Status-only edit
    # leaves outline intact while changing the premise witness result.
    c,a,p=expected["argued_from"][0]
    lead=expected["backlog"][0][2]
    original_arg=sql.execute("SELECT status FROM documents WHERE code=?",(a,)).fetchone()[0]
    original_lead=sql.execute("SELECT status FROM documents WHERE code=?",(lead,)).fetchone()[0]
    assert original_arg!="Rejected" and original_lead=="Open"
    def change(engine,code,status,rollback=False):
        start=time.perf_counter_ns()
        if engine=="graph":
            result_rows(graph.execute("BEGIN TRANSACTION"))
            result_rows(graph.execute("MATCH (d:Document) WHERE d.code=$code SET d.status=$status",{"code":code,"status":status}))
            result_rows(graph.execute("ROLLBACK" if rollback else "COMMIT"))
        else:
            sql.execute("BEGIN")
            sql.execute("UPDATE documents SET status=? WHERE code=?",(status,code))
            sql.rollback() if rollback else sql.commit()
        return time.perf_counter_ns()-start
    trace=[("reject-argument",a,"Rejected",False),("restore-argument",a,original_arg,False),
           ("close-lead",lead,"Done",False),("restore-lead",lead,original_lead,False),
           ("veto-argument",a,"Rejected",True)]
    samples=[]
    try:
        # Indexed SQL vs typed graph, same visible state and full result
        # consumption. No claim about dependency invalidation from this trace.
        for round_id in range(8):
            for step,code,status,rollback in trace:
                want=dict(expected)
                if step=="reject-argument":
                    want["argued_from"]=[r for r in expected["argued_from"] if r[1]!=a]
                elif step=="close-lead":
                    want["backlog"]=[r for r in expected["backlog"] if r[2]!=lead]
                engines=("sql","graph") if round_id%2 else ("graph","sql")
                for engine in engines:
                    edit=change(engine,code,status,rollback)
                    totals={}
                    for name in QUERIES:
                        rows,stats=timed(engine,graph if engine=="graph" else sql,QUERIES[name][0 if engine=="graph" else 1])
                        actual=rows if name=="backlog" else sorted(rows)
                        assert actual==want[name],(engine,step,name)
                        totals[name]=stats["full_ns"]
                    samples.append({"round":round_id,"step":step,"engine":engine,"edit_ns":edit,"queries_ns":totals})
                    (out/"mutation-samples.jsonl").write_text("".join(json.dumps(x)+"\n" for x in samples))
        # Reopen both after rollback and final restoration.
        graph.close();db.close();sql.close()
        db=lb.Database(str(out/"graph.lbug"),buffer_pool_size=512*1024**2,max_num_threads=2)
        graph=lb.Connection(db,num_threads=2)
        sql=sqlite3.connect(out/"mutations.sqlite")
        for engine in ("graph","sql"):
            for name in QUERIES:
                rows,_=timed(engine,graph if engine=="graph" else sql,QUERIES[name][0 if engine=="graph" else 1])
                assert (rows if name=="backlog" else sorted(rows))==expected[name]
        summary={}
        for engine in ("graph","sql"):
            for step,*_ in trace:
                rows=[x for x in samples if x["engine"]==engine and x["step"]==step]
                summary[engine+"/"+step]={"edit_ms":statistics.median(x["edit_ns"] for x in rows)/1e6,"all_views_ms":statistics.median(sum(x["queries_ns"].values()) for x in rows)/1e6,"sparse_ms":statistics.median(x["queries_ns"]["argued_from" if "argument" in step else "backlog"] for x in rows)/1e6}
        (out/"mutation-report.json").write_text(json.dumps({"argument":a,"lead":lead,"summary":summary,"limitations":["status fields only; not full semantic edits or native authoring","sparse cost extracted from full-consumption sequence, not independently timed sparse trace","no fine-grained invalidation, no concurrency or projection synchronization","indexed SQL control; graph includes additional raw/field projections"]},indent=2))
        print("MUTATION_MEDIANS",json.dumps(summary),flush=True)
    finally:
        graph.close();db.close();sql.close()

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
