"""Read-only onboarding investigation, not a policy store or competence score.

Survey live governing entries and goals/requirements, including proposals
as non-governing material. The supplied task terms are discovery aids, not
an exhaustive relevance classifier. Retain exact addresses and grounds.
"""
import argparse
import json
from pathlib import Path

from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve

KINDS=("PRINCIPLE","GUIDELINE","DECISION","GOAL","REQUIREMENT")
RELATIONS=("origin","evidence","depends-on","motivated-by-goal")


def survey(record):
    with record.snapshot() as head:
        entries=[]
        for kind in KINDS:
            typ=resolve(record,kind)
            for _,ident in record.lookup("type_members",(typ,)):
                v=record.revision(ident)
                if v.data["withdrawn"]:
                    continue
                links={}
                for pred in RELATIONS:
                    values=[]
                    for _,_,target in record.lookup("outgoing",(ident,resolve(record,pred))):
                        target_rev=record.revision(target)
                        values.append({"id":target,"code":target_rev.data["code"],
                            "revision":target_rev.number,"withdrawn":target_rev.data["withdrawn"]})
                    links[pred]=sorted(values,key=lambda x:(x["code"] or "",x["id"]))
                standing=v.data["standing"]
                entries.append({"id":ident,"code":v.data["code"],"revision":v.number,
                    "kind":kind,"standing":record.revision(standing).data["code"] if standing else None,
                    "text":record.realize(ident,v.number).text,
                    "criteria":v.data["properties"].get(resolve(record,"acceptance-criteria"),[]),
                    "relations":links})
        return {"head":head,"entries":sorted(entries,key=lambda e:e["code"])}


def retrieve(result,terms):
    """Transparent literal search over authored text/criteria, not semantic reliance."""
    terms=[term.casefold() for term in terms]
    hits=[]
    for e in result["entries"]:
        hay=" ".join([e["code"],e["text"],*e["criteria"]]).casefold()
        matched=[term for term in terms if term in hay]
        if matched:
            hits.append({"code":e["code"],"revision":e["revision"],
                         "standing":e["standing"],"matched":matched})
    return hits


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--journal",type=Path,default=Path("record/transactions"))
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--term",action="append",default=[])
    a=p.parse_args()
    with Journal(a.journal,validate=check) as j:
        s=survey(j.record)
        # Independent raw revision inventory, including all exact type members
        # in these five categories rather than trusting the selection index.
        types={resolve(j.record,k) for k in KINDS}
        expected={i for i,_ in j.record.facts("identity")
                  if (v:=j.record.revision(i)).data["type_id"] in types
                  and not v.data["withdrawn"]}
        assert {e["id"] for e in s["entries"]}==expected
        assert len(s["entries"])==len(expected)
        s["task_hits"]=retrieve(s,a.term)
        s["terms"]=a.term
        a.output.write_text(json.dumps(s,ensure_ascii=False,indent=2)+"\n")
        for e in s["entries"]:
            print("SURVEY_ENTRY",e["code"],e["revision"],e["standing"],e["text"].strip().splitlines()[0],flush=True)
        for e in s["entries"]:
            if e["kind"] in ("GOAL","REQUIREMENT"):
                print("COMMITMENT",json.dumps(e,ensure_ascii=False),flush=True)
        print("TASK_HITS",json.dumps(s["task_hits"]),flush=True)

if __name__=="__main__":
    main()
