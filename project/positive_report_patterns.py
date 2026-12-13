"""Counterfeit/positive controls for the pinned Nucleation pattern comparison.

Operate on a fresh disposable checkout only. Never write the source
configuration or an existing document. Each stage invokes the upstream
reader in a fresh process, preserving the pinned HEAD and avoiding caches.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from project.nucleation_query_workloads import SCHEMES, SOURCE_REF, require
from project.nucleation_report_patterns import PATTERNS


def controls():
    docs, expected = {}, {name:set() for name in PATTERNS}
    serial=9900
    def new(scheme,status,**fields):
        nonlocal serial
        serial+=1
        require(serial<=9999,"control reference exceeds upstream numbered-code grammar")
        code=f"{scheme}-{serial}"
        docs[code]={"status":status,"title":"Disposable pattern control "+code,
                    "date":"2026-01-01",**fields}
        return code
    def link(first,last,p,right):
        src,dst=(first,last) if right else (last,first)
        # NOTE.paper is single-valued; all other seeded predicates use lists.
        if p=="paper":
            docs[src][p]=dst
        else:
            docs[src].setdefault(p,[]).append(dst)
    for name,(s,ss,t,ts,p,right) in PATTERNS.items():
        first,last=new(s,ss),new(t,ts)
        link(first,last,p,right)
        expected[name].add((first,last))
        # Keep the edge and both structural types, change only one status.
        wrong=new(s,"Skimmed" if s=="NOTE" else
                  "Answered" if s=="QUESTION" else
                  "Proposed" if s in ("CLAIM","SYNTHESIS") else "Deferred")
        link(wrong,last,p,right)
    # One first-node acknowledgement must answer for two independent rows.
    first,last=next(iter(expected["inverted_premise"]))
    extra=new("CLAIM","Proposed")
    link(first,extra,"rests_on",True)
    expected["inverted_premise"].add((first,extra))
    # The converse-only answer tests the interpreted held relation boundary.
    question,claim=new("QUESTION","Open"),new("CLAIM","Active")
    docs[question]["answered_by"]=[claim]
    return docs,expected,first,(question,claim)


def experiment(root,output):
    import yaml
    head=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    require(head==SOURCE_REF,"wrong source head")
    dirty=subprocess.check_output(["git","-C",str(root),"status","--porcelain","--untracked-files=all"],text=True)
    require(not dirty,"requires clean disposable checkout")
    docs,expected,anchor,converse=controls()
    paths={code:root/"record"/SCHEMES[code.split("-")[0]]/(code+".md") for code in docs}
    require(not any(p.exists() or p.is_symlink() for p in paths.values()),"control code collision")
    created=[]
    results={}
    def write(code,ack=False):
        path=paths[code]
        text="---\n"+yaml.safe_dump(docs[code],sort_keys=False)+"---\n\n# "+code+"\n\nDisposable test material.\n"
        if ack:
            text+="\n<!-- pattern-ok: inverted_premise — deliberate disposable control -->\n"
        if path not in created:
            # Exclusive creation protects the source material even on collision.
            with path.open("x",encoding="utf-8") as f:f.write(text)
            created.append(path)
        else:
            path.write_text(text,encoding="utf-8")
    def run(stage):
        target=output.parent/(stage+".json")
        subprocess.run([sys.executable,"-m","project.nucleation_report_patterns",str(root),str(target)],check=True)
        result=json.loads(target.read_text())
        results[stage]=result
        output.write_text(json.dumps({"source":SOURCE_REF,"controls":docs,
            "converse_only":list(converse),"ack_anchor":anchor,"stages":results},indent=2,sort_keys=True)+"\n")
        return result
    def verify(result,wanted,ack_count,stale_count):
        by_name={r["name"]:r for r in result["rows"]}
        for name,rows in wanted.items():
            actual=set(map(tuple,by_name[name]["upstream_rows"]))
            require(actual==rows,f"{name}: upstream mismatch {sorted(actual^rows)}")
            raw_expected=rows-({converse} if name=="answered_but_open" else set())
            actual_raw=set(map(tuple,by_name[name]["raw_rows"]))
            require(actual_raw==raw_expected,f"{name}: authored mismatch {sorted(actual_raw^raw_expected)}")
            wanted_diagnostics=rows
            if name=="inverted_premise" and ack_count:
                wanted_diagnostics={row for row in rows if row[0]!=anchor}
            diagnostic_rows={f"record/{SCHEMES[a.split('-')[0]]}/{a}.md: {a} — with {b}"
                             for a,b in wanted_diagnostics}
            require(set(by_name[name]["unacknowledged_diagnostics"])==diagnostic_rows,
                    "disposition mismatch: "+name)
        require(result["acknowledged"]==ack_count,"wrong acknowledgement count")
        require(len(result["stale"])==stale_count,"wrong stale count")
    try:
        for code in docs:
            write(code)
        wanted={n:set(rows) for n,rows in expected.items()}
        wanted["answered_but_open"].add(converse)
        verify(run("positive"),wanted,0,0)
        write(anchor,ack=True)
        verify(run("acknowledged"),wanted,2,0)
        # Remove both matched premises by changing only the first status.
        docs[anchor]["status"]="Proposed"
        write(anchor,ack=True)
        wanted["inverted_premise"]={row for row in wanted["inverted_premise"] if row[0]!=anchor}
        verify(run("stale"),wanted,0,1)
        print("CONTROL_PARITY_OK",json.dumps({"positive":sum(map(len,expected.values()))+1,
            "acknowledged":2,"stale":1,"converse_only":list(converse)}))
    finally:
        for path in created:
            path.unlink()
        require(not subprocess.check_output(["git","-C",str(root),"status","--porcelain","--untracked-files=all"],text=True),
                "disposable checkout did not return to clean state")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    a=parser.parse_args()
    experiment(a.source.resolve(),a.output.resolve())
