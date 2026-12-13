"""Prepare a scoped native review inbox on a disposable journal (#58).

Generate an append through Journal, never hand-edit a transaction.
The caller must review the generated transaction before proposing it.
"""
import argparse
import json
from pathlib import Path

from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.publication_profiles import select
from luria_substrate.publication import verify_bundle
from project.publication import publish
from project.review_inbox_trial import oracle


def prepare(root, expected_head):
    with Journal(root,validate=check) as j:
        r=j.record
        assert r.head == expected_head, (r.head,expected_head)
        def oid(code):
            return resolve(r,code)
        t=r.transaction(actor="ChatGPT",reason="Propose scoped review candidate publication under issue #58; no fulfillment or adequacy judgment")
        sections=[]
        def section(label,title,variables,parameters,edges,filters,project,absent,values,passages):
            q=t.define_relational_query(version=8,variables=variables,parameters=parameters,
                edges=edges,filters=filters,project=project,absent=absent,code="QUERY-INBOX-"+label)
            b=t.bind(q,{k:oid(v) for k,v in values.items()},code="INBOX-"+label)
            cols=[[col,variables[col]] for col in project]
            expr=["input","src",cols]
            names=[col+"_code" for col in project]
            expr=["extend",expr,[[name,["text"],["as","text",["code",col]]]
                                 for name,col in zip(names,project,strict=True)]]
            expr=["order",expr,[[name,"asc"] for name in names]]
            params={"src":"query_binding",**{v:"type" for v in variables.values()}}
            ordered=t.define_composition_query(version=11,parameters=params,expression=expr,
                code="QUERY-INBOX-"+label+"-ORDER")
            bound=t.bind(ordered,{"src":b,**{k:oid(values[k]) for k in params if k!="src"}},
                code="INBOX-"+label+"-ORDER")
            sections.append({"title":title,"binding":bound,"passages":passages})
        section("ASSESSMENT-COVERAGE","Active requirements without live assessment discovery links (not fulfillment judgments)",
            {"requirement":"r"},{"r":"type","a":"type","p":"predicate","s":"term"},[],
            [["requirement",["standing","s"]]],["requirement"],
            [{"anchor":"requirement","predicate":"p","direction":"incoming","type":"a","filters":[]}],
            {"r":"REQUIREMENT","a":"REQUIREMENT-ASSESSMENT","p":"assesses-requirement","s":"Active"},
            {"requirement":None})
        provisional=["or",["standing","p"],["standing","f"]]
        section("EVIDENCE","Provisional decisions without a live SOURCE evidence link (not adequacy judgments)",
            {"decision":"d"},{"d":"type","s":"type","e":"predicate","p":"term","f":"term"},[],
            [["decision",provisional]],["decision"],
            [{"anchor":"decision","predicate":"e","direction":"outgoing","type":"s","filters":[]}],
            {"d":"DECISION","s":"SOURCE","e":"evidence","p":"Proposed","f":"Deferred"},
            {"decision":None})
        section("PREMISE","Provisional decisions directly relying on a live non-Active DECISION",
            {"decision":"d","premise":"d"},{"d":"type","dep":"predicate","p":"term","f":"term","a":"term"},
            [["decision","dep","premise"]],
            [["decision",provisional],["premise",["not",["standing","a"]]]],
            ["decision","premise"],[],
            {"d":"DECISION","dep":"depends-on","p":"Proposed","f":"Deferred","a":"Active"},
            {"decision":None,"premise":None})
        profile=t.create(type_id=oid("PUBLICATION-SPECIFICATION"),code="PUB-REVIEW-INBOX",
            properties={oid("publication-definition"):{
                "version":2,"scope":"rows","purpose":"Scoped review inbox — discovery candidates, not verdicts",
                "sections":sections,"renderers":["row-text-v1","row-html-v1"],
                "defaults":["row-text-v1","row-html-v1"]}})
        j.append(t)
        verify(r,profile)


def verify(r,profile):
    raw={i:r.revision(i) for i,_ in r.facts("identity")}
    live={i:v for i,v in raw.items() if not v.data["withdrawn"]}
    typ=r.resolve("REQUIREMENT")
    active=r.resolve("Active")
    assessment=r.resolve("REQUIREMENT-ASSESSMENT")
    predicate=r.resolve("assesses-requirement")
    covered={v.data["relation"][2] for v in live.values() if v.kind=="relation"
             and v.data["relation"][1]==predicate and v.data["relation"][0] in live
             and live[v.data["relation"][0]].data["type_id"]==assessment}
    candidates=[(i,) for i,v in live.items() if v.data["type_id"]==typ
                and v.data["standing"]==active and i not in covered]
    candidates.sort(key=lambda row:tuple(live[i].data["code"] for i in row)+row)
    other=oracle(r)
    expected=[candidates,other["evidence"],other["premise"]]
    selection=select(r,profile)
    for section,rows in zip(selection.metadata["sections"],expected,strict=True):
        result=section["selection"]["result"]["rows"]
        width=len(section["passages"])
        assert [tuple(cell["id"] for cell in row[:width]) for row in result]==rows
        for row in result:
            for cell in row[:width]:
                v=live[cell["id"]]
                assert (cell["revision"],cell["commit"])==(v.number,v.commit)
        print("INBOX_SECTION",section["title"],len(rows),
              [[live[i].data["code"] for i in row] for row in rows])
    return selection.metadata


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--expected-head",type=int,required=True)
    p.add_argument("--config",type=Path,required=True)
    a=p.parse_args()
    prepare(a.journal,a.expected_head)
    with Journal(a.journal,validate=check) as j:
        metadata=verify(j.record,resolve(j.record,"PUB-REVIEW-INBOX"))
    publish(a.journal,"PUB-RECORD",formats=["html"],destination=a.output,config=a.config)
    m=verify_bundle(a.output)
    assert m["configured_views"]["review-inbox.html"]==metadata
    assert (a.output/"review-inbox.md").is_file()
    assert (a.output/"review-inbox.html").is_file()
    print("INBOX_TRANSACTION="+json.dumps((a.journal/f"{a.expected_head+1:06}.json").read_text()))


if __name__=="__main__":
    main()
