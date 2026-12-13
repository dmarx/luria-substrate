"""Paired #127 maintenance measurements on bounded synthetic native graphs.

Fresh processes and SQLite files per arm. Oracle and instrumentation run
outside timed commits. Results do not establish native corpus performance.
"""
import argparse
from dataclasses import asdict
from hashlib import sha256
from itertools import count
import json
from pathlib import Path
import platform
import resource
import sqlite3
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from luria_substrate import RealizationRecord
from project.composed_adjacency import ArgumentGraph, argument_plan
from project.reachability_pilot import require, transaction, uid


def oracle(record, spec):
    live = {oid: json.loads(payload) for oid, _, _, _, payload in record.facts("current")
            if not json.loads(payload)["withdrawn"]}
    claims = {oid for oid, data in live.items() if data["type_id"] == spec.claim}
    args = {oid for oid, data in live.items() if data["type_id"] == spec.argument
            and data["standing"] != spec.rejected}
    edges = {tuple(data["relation"]) for data in live.values() if data.get("relation")}
    witnesses = {(c, g, p) for g, e, c in edges for h, f, p in edges
                 if g == h and g in args and e == spec.concludes and f == spec.rests
                 and c in claims and p in claims}
    pairs = {(a, b) for a, e, b in edges if e == spec.rests and a in claims and b in claims}
    pairs |= {(c, p) for c, _, p in witnesses}
    reach = set(pairs)
    while True:
        expanded = reach | {(a, d) for a, b in reach for c, d in pairs if b == c}
        if expanded == reach:
            break
        reach = expanded
    return witnesses, pairs, {(a,b) for a,b in reach if a != b}


def digest(rows):
    return sha256(json.dumps(sorted(rows), separators=(",", ":")).encode()).hexdigest()


def state(record, mode):
    # Read-only physical instrumentation, outside the timed sections.
    # Report logical row/dependency counts rather than equating bytes with
    # memory use. Physical DB bytes are collected after close.
    store = record._store
    return {name: dict(zip(("partitions","dependencies","contributions"),
                          (store.db.execute(f"SELECT count(*) FROM {table} WHERE op=?",
                                            (store._symbol(name),)).fetchone()[0]
                           for table in ("partition","dependency","contribution"))))
            for name in (("ag_status","ag_reach","ag_pair","ag_witness") if mode=="split" else ("ag_status","ag_reach"))}


def trial(path, mode, shared, depth):
    spec = ArgumentGraph(*(uid(i) for i in range(1,6)))
    ids = count(100)
    def identity():
        return uid(next(ids))
    start = perf_counter_ns()
    with RealizationRecord(path, **argument_plan(spec,mode)) as record:
        t = transaction(record,"construct identical paired graph")
        claim=t.define_type(object_id=spec.claim)
        arg=t.define_type(object_id=spec.argument)
        rests=t.define_predicate(object_id=spec.rests)
        concludes=t.define_predicate(object_id=spec.concludes)
        rejected=t.create("term",object_id=spec.rejected)
        def node(typ=claim):
            return t.create(type_id=typ, object_id=identity())
        def edge(a,p,b):
            return t.relate(a,p,b,object_id=identity())
        roots=[node() for _ in range(shared)]
        a,b=node(),node()
        for root in roots:
            edge(root,rests,a)
        g,h=node(arg),node(arg)
        for witness in (g,h):
            edge(witness,concludes,a)
            edge(witness,rests,b)
        tail=b
        for _ in range(depth):
            nxt=node()
            edge(tail,rests,nxt)
            tail=nxt
        # Independent component: all roots are maintained, but only those
        # reaching the changed adjacency should be invalidated.
        control,other=node(),node()
        edge(control,rests,other)
        unrelated=node(arg)
        t.commit()
        setup=perf_counter_ns()-start
        def verify():
            witnesses,pairs,reach=oracle(record,spec)
            require(record.facts("ag_reach"),reach,"exact reachability")
            if mode=="split":
                require(record.facts("ag_witness"),witnesses,"exact witnesses")
                require(record.facts("ag_pair"),pairs,"exact adjacency")
            return digest(reach),len(reach)
        initial=verify()
        steps=[]
        def apply(name,t):
            before=perf_counter_ns()
            commit=t.commit()
            committed=perf_counter_ns()
            selected=tuple(sorted(record.lookup("ag_reach_of",(roots[0],))))
            first=perf_counter_ns()
            all_rows=tuple(sorted(record.facts("ag_reach")))
            read=perf_counter_ns()
            fingerprint,n=verify()
            require(digest(all_rows),fingerprint,"full read")
            require(selected,tuple(row for row in all_rows if row[0]==roots[0]),"keyed read")
            steps.append(dict(edit=name,commit_ns=committed-before,keyed_read_ns=first-committed,
                              full_read_ns=read-first,reach_digest=fingerprint,reach_rows=n,
                              operators={k:asdict(v) for k,v in commit.operators.items() if k.startswith("ag_")},
                              state=state(record,mode)))
        initial_state=state(record,mode)
        t=transaction(record,"reject one redundant witness")
        t.revise(g,standing=rejected); apply("redundant_reject",t)
        require(steps[-1]["reach_digest"],initial[0],"surviving pair")
        t=transaction(record,"reject last witness")
        t.revise(h,standing=rejected); apply("last_reject",t)
        t=transaction(record,"restore one witness")
        t.revise(g,standing=None); apply("restore_witness",t)
        t=transaction(record,"topology extension")
        new=node()
        link=edge(tail,rests,new); apply("extend_tail",t)
        t=transaction(record,"topology retraction")
        t.withdraw(link); apply("retract_tail",t)
        t=transaction(record,"unrelated argument status")
        t.revise(unrelated,standing=rejected); apply("unrelated",t)
        require(steps[-1]["reach_digest"],initial[0],"final reachability")
        result=dict(mode=mode,shared=shared,depth=depth,setup_ns=setup,
                    initial_state=initial_state,steps=steps)
    result["db_bytes"]=path.stat().st_size
    result["peak_rss_kib"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return result


def summarize(samples):
    rows=[]
    for shared,depth in sorted({(s["shared"],s["depth"]) for s in samples}):
        subset=[s for s in samples if s["shared"]==shared and s["depth"]==depth and s["round"]>=0]
        for edit in [x["edit"] for x in subset[0]["steps"]]:
            arms={m:[next(x for x in s["steps"] if x["edit"]==edit)
                     for s in subset if s["mode"]==m] for m in ("direct","split")}
            direct,split=arms["direct"],arms["split"]
            ratios=[b["commit_ns"]/a["commit_ns"] for a,b in zip(direct,split,strict=True)]
            rows.append(dict(shared=shared,depth=depth,edit=edit,
                             direct_commit_ms=median(x["commit_ns"] for x in direct)/1e6,
                             split_commit_ms=median(x["commit_ns"] for x in split)/1e6,
                             paired_split_direct=median(ratios),
                             min_ratio=min(ratios),max_ratio=max(ratios),
                             direct_closures=median(x["operators"]["ag_reach"].get("evaluated",0) for x in direct),
                             split_closures=median(x["operators"]["ag_reach"].get("evaluated",0) for x in split)))
    return rows


def benchmark(rounds, output):
    samples=[]
    for shared,depth in ((1,4),(8,4),(32,4),(32,12)):
        for block in range(-1,rounds):
            arms=("direct","split") if block%2==0 else ("split","direct")
            paired=[]
            for position,mode in enumerate(arms):
                cmd=[sys.executable,"-m","project.composed_adjacency_benchmark","trial",
                     mode,str(shared),str(depth)]
                sample=json.loads(subprocess.check_output(cmd))
                sample.update(round=block,position=position)
                samples.append(sample)
                paired.append(sample)
            require([x["reach_digest"] for x in paired[0]["steps"]],
                    [x["reach_digest"] for x in paired[1]["steps"]],"paired identities")
    report=dict(python=platform.python_version(),sqlite=sqlite3.sqlite_version,
                system=platform.platform(),rounds=rounds,
                plan_sha256=sha256(Path("project/composed_adjacency.py").read_bytes()).hexdigest(),
                samples=samples,summary=summarize(samples))
    output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report["summary"],indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    actions=parser.add_subparsers(dest="action",required=True)
    measure=actions.add_parser("measure")
    measure.add_argument("rounds",type=int)
    measure.add_argument("output",type=Path)
    worker=actions.add_parser("trial")
    worker.add_argument("mode",choices=("direct","split"))
    worker.add_argument("shared",type=int)
    worker.add_argument("depth",type=int)
    args=parser.parse_args()
    if args.action=="measure":
        if args.rounds<1: parser.error("positive rounds required")
        benchmark(args.rounds,args.output)
    else:
        if args.shared<1 or args.depth<0: parser.error("invalid graph size")
        with TemporaryDirectory() as tmp:
            print(json.dumps(trial(Path(tmp)/"trial.db",args.mode,args.shared,args.depth)))
