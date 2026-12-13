"""Pinned Nucleation raw report-pattern inventory and upstream comparison.

No substrate evaluator in this source-side oracle. The independent raw
frontmatter scan deliberately does not assume asserted fields equal
upstream interpreted held relations; differences remain explicit.
"""
import argparse
import json
from pathlib import Path

from project.nucleation_query_workloads import SOURCE_REF, read_source, refs, require

READER_REF="6a9d836918445dae08bdeeaad90b2daa9b8c6bb8"
# first scheme/status, second scheme/status, predicate, arrow leaves first
PATTERNS={
    "current_account_on_superseded_claim":("SYNTHESIS","Current","CLAIM","Superseded","integrates",True),
    "current_account_on_superseded_account":("SYNTHESIS","Current","SYNTHESIS","Superseded","integrates",True),
    "inverted_premise":("CLAIM","Active","CLAIM","Proposed","rests_on",True),
    "inverted_ground":("CLAIM","Active","THEORY","Proposed","grounds",True),
    "answered_but_open":("QUESTION","Open","CLAIM","Active","answers",False),
    "answered_but_open_reading":("QUESTION","Open","THEORY","Active","answers",False),
    "read_but_unreached":("NOTE","Read","LIT","Unavailable","paper",True),
    "read_but_unfetched":("NOTE","Read","LIT","Unfetched","paper",True),
    "read_but_unreviewed":("NOTE","Read","LIT","Deferred","paper",True),
}


def raw_matches(docs):
    result={}
    for name,(s,ss,t,ts,p,right) in PATTERNS.items():
        first={c for c,d in docs.items() if c.startswith(s+"-") and d.get("status")==ss}
        last={c for c,d in docs.items() if c.startswith(t+"-") and d.get("status")==ts}
        result[name]=({(c,v) for c in first for v in refs(docs[c],p) if v in last} if right else
                      {(v,c) for c in last for v in refs(docs[c],p) if v in first})
    return result


def run(root):
    import yaml
    from luria.config import current, rooted
    from luria import pattern_rules, pattern_report
    docs,hashes=read_source(root)
    config=yaml.safe_load((root/"luria.yaml").read_text())
    declared={n:p for n,p in config["patterns"].items() if p.get("report") is True}
    require(declared.keys()==PATTERNS.keys(),"reported pattern inventory changed")
    with rooted(root):
        cfg=current()
        for name,(s,ss,t,ts,p,right) in PATTERNS.items():
            parsed=cfg.patterns[name].parsed
            nodes=parsed.path.nodes
            hops=parsed.path.hops
            require(len(nodes)==2 and len(hops)==1 and not parsed.negations
                    and [(n.label,dict(n.props)) for n in nodes]==[(s,{"status":ss}),(t,{"status":ts})]
                    and hops[0].fields==(p,) and hops[0].right==right
                    and not hops[0].variable and all(n.test is None for n in nodes),
                    "pattern shape changed: "+name)
        upstream=pattern_rules.reported(cfg)
        disposition=pattern_report.findings()
    raw=raw_matches(docs)
    rows=[]
    for name in PATTERNS:
        expected=set(map(tuple,upstream.get(name,[])))
        rows.append({"name":name,"raw_count":len(raw[name]),"upstream_count":len(expected),
                     "raw_rows":sorted(raw[name]),"upstream_rows":sorted(expected),
                     "raw_only":sorted(raw[name]-expected),"upstream_only":sorted(expected-raw[name]),
                     "unacknowledged_diagnostics":disposition.rows.get(name,[])})
    return {"source":SOURCE_REF,"reader":READER_REF,"documents":len(docs),
            "config_sha256":hashes["luria.yaml"],"rows":rows,
            "acknowledged":disposition.acknowledged,"stale":disposition.stale,
            "fail_on":config["lint"]["fail_on"],
            "all_raw_matches_equal":all(not x["raw_only"] and not x["upstream_only"] for x in rows)}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    result=run(a.source.resolve())
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({**{k:v for k,v in result.items() if k!="rows"},
                      "rows":[{k:v for k,v in row.items() if k not in ("raw_rows","upstream_rows")}
                              for row in result["rows"]]},indent=2))
