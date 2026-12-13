"""Register owner-endorsed general principle; use live native vocabulary."""
import argparse
import json
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect_all

def prepare(root):
    with Journal(root,validate=check) as j:
        r=j.record
        assert r.head==126
        def oid(c): return resolve(r,c)
        for c in ("DP-013","GL-011","GL-015","REQ-020","OBS-073","OBS-074"):
            v=r.get(oid(c))
            assert not v.data["withdrawn"]
            print(c,r.realize(v.id).text,flush=True)
        # Inspect all current predicates, including retired entries; do not
        # reintroduce a retired generic reference or misstate reliance.
        print("PREDICATES",json.dumps([{"code":r.get(i).data["code"],"definition":r.get(i).data["ontology"],"withdrawn":r.get(i).data["withdrawn"]} for i,k in sorted(r.facts("identity")) if k=="predicate"]),flush=True)
        assert r.resolve("DP-015") is None
        assert r.resolve("operationalizes") is None
        t=r.transaction(actor="ChatGPT",reason="Owner explicitly endorses general need-before-intervention principle and links to related commitments")
        source=t.create(code="SRC-NEED-PRINCIPLE-REVIEW",type_id=oid("SOURCE"),properties={oid("source-title"):"Participant report of owner direction: demonstrate that a limitation/need exists before taking actions to compensate for/satisfy it; PR 163 is implementation trace, not conversation transcript.",oid("source-locator"):"https://github.com/dmarx/luria-substrate/pull/163"})
        body="""\n## Establish the need before compensating for it

Before undertaking an action intended to remedy a limitation or satisfy a need, establish that the limitation or need exists in the relevant context. Examine whether existing capabilities, arrangements or representations already suffice.

Distinguish demonstrated limitations from suspected limitations, unfamiliarity, speculative demand and preferences concerning implementation.

The strength of the justification should be proportionate to the cost, consequences and reversibility of the proposed intervention.

Exploratory action intended to establish whether a need exists is legitimate, but must not be mistaken for evidence that the need has already been established. A credible prospective risk or protective need can warrant action before actual harm or failure; distinguish its grounds from observed outcomes.

GL-011, GL-015 and REQ-020 already operationalize narrower instances of this obligation; their original provenance and standing remain unchanged. OBS-073 and OBS-074 motivate its generalization. Do not treat the principle as a mechanical prohibition on exploratory or precautionary action.
"""
        f=t.fragment(body,authors=["ChatGPT"])
        dp=t.composition([Placement.slice(f,0,len(body))],code="DP-015",type_id=oid("PRINCIPLE"),standing=oid("Active"))
        t.relate(dp,oid("origin"),source)
        for c in ("OBS-073","OBS-074"): t.relate(dp,oid("evidence"),oid(c))
        # The existing depends-on predicate denotes reliance, not retrospective
        # operationalization; origin denotes source provenance. This distinction
        # has a demonstrated query need: owner requests explicit connections to
        # narrower existing commitments. A restricted predicate avoids false
        # historical derivation or new reliance obligations.
        p=t.define_predicate(code="operationalizes",source_types=[oid("GUIDELINE"),oid("REQUIREMENT")],target_types=[oid("PRINCIPLE")],properties={oid("description"):"A narrower authored guideline or requirement gives practical expression to a principle. Not an assertion of historical origin, logical dependence, fulfillment or automatic inheritance."})
        for c in ("GL-011","GL-015","REQ-020"): t.relate(oid(c),p,dp)
        t.relate(dp,oid("applies-in-context"),oid("UNDERTAKING-SUBSTRATE"))
        j.append(t)
        assert not r.findings() and not r.obligations()
        assert {x[0] for x in r.lookup("incoming",(p,dp))}=={oid(c) for c in ("GL-011","GL-015","REQ-020")}
        assert dp in r.query_result(oid("QUERY-COMMITMENTS"))["members"]
        print("DOCUMENT_STATES",json.dumps({v.code:{"status":v.status,"changes":v.changes,"children":v.children,"blockers":v.blockers} for v in inspect_all(r).values() if v.status!="fresh"}),flush=True)
    with Journal(root,validate=check) as j:
        assert j.record.head==127
        assert j.record.get(resolve(j.record,"DP-015")).data["standing"]==resolve(j.record,"Active")
    print("NEED_PRINCIPLE_ENTRY="+json.dumps((root/"000127.json").read_text()),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    prepare(p.parse_args().journal)
