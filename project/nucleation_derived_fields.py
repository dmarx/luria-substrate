"""Independent authored-frontmatter derivation comparison with pinned upstream.

Scope: the five effective rules on THEORY and NOTE, not every scheme.
Raw YAML and upstream Adr.meta are independently read. Exact typed
values and absence are compared; source bytes and rule pins retained.
"""
import argparse
from datetime import date, datetime
import json
from pathlib import Path

from project.nucleation_query_workloads import SOURCE_REF, SCHEMES, read_source, require

READER_REF="6a9d836918445dae08bdeeaad90b2daa9b8c6bb8"
RULES={
    "THEORY":{"primary_topic":("tags",0,None,None),"published":("published",None,"source",0)},
    "NOTE":{"published":("published",None,"paper",None),"primary_topic":("tags",0,"paper",None),
            "tags":("tags",None,"paper",None)},
}
MISSING=object()


def normalize(value):
    if isinstance(value,(date,datetime)):
        return value.isoformat()
    if isinstance(value,list):
        return [normalize(v) for v in value]
    if isinstance(value,dict):
        return {k:normalize(v) for k,v in value.items()}
    return value


def read_value(doc,rule,docs):
    field,index,follow,follow_index=rule
    source=doc
    if follow is not None:
        target=doc.get(follow)
        if follow_index is not None:
            if not isinstance(target,list):
                target=[target] if target else []
            target=target[follow_index] if follow_index<len(target) else None
        elif isinstance(target,list):
            target=None
        if not isinstance(target,str) or target.strip() not in docs:
            return MISSING
        source=docs[target.strip()]
    value=source.get(field,MISSING)
    if index is not None:
        if not isinstance(value,(list,str)) or index>=len(value):
            return MISSING
        value=value[index]
    return MISSING if value in (None,"") else normalize(value)


def cell(value):
    return {"present":False} if value is MISSING else {"present":True,"value":normalize(value)}


def run(root):
    from luria.config import current, rooted
    from luria.adr_index import Adr
    docs,hashes=read_source(root)
    rows=[]
    with rooted(root):
        cfg=current()
        for scheme,rules in RULES.items():
            declared={r.field:r for r in cfg.schemes[scheme].derived}
            for out,(field,index,follow,follow_index) in rules.items():
                expected="{"+field+(f"[{index}]" if index is not None else "")+"}"
                rule=declared[out]
                require(rule.template==expected and
                        (None if rule.follow is None else (rule.follow.field,rule.follow.index))==
                        (None if follow is None else (follow,follow_index)),
                        f"pinned derivation changed {scheme}.{out}")
            for code,authored in sorted(docs.items()):
                if not code.startswith(scheme+"-"):
                    continue
                path=root/"record"/SCHEMES[scheme]/(code+".md")
                effective=Adr(path,cfg.schemes[scheme]).meta
                for out,rule in rules.items():
                    rows.append({"code":code,"field":out,"source_sha256":hashes[str(path.relative_to(root))],
                                 "authored":cell(authored.get(out,MISSING)),
                                 "independent":cell(read_value(authored,rule,docs)),
                                 "upstream":cell(effective.get(out,MISSING))})
    mismatches=[r for r in rows if r["independent"]!=r["upstream"]]
    return {"source":SOURCE_REF,"reader":READER_REF,"config_sha256":hashes["luria.yaml"],
            "rules":RULES,"rows":rows,"mismatches":mismatches}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    result=run(a.source.resolve())
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print("DERIVATION_COMPARISON",json.dumps({
        "rows":len(result["rows"]),"mismatches":len(result["mismatches"]),
        "present":sum(r["independent"]["present"] for r in result["rows"]),
        "by_field":{s:{f:sum(r["code"].startswith(s+"-") and r["field"]==f for r in result["rows"])
                      for f in rules} for s,rules in RULES.items()},
        "examples":[r for r in result["rows"] if r["code"] in ("THEORY-1005","NOTE-1174")],
        "first_mismatches":result["mismatches"][:10]}))
    require(not result["mismatches"],"derived field comparison disagrees")
