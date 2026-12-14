"""Register project conceptual membership query and preserve deferred inquiry."""
import argparse
import json
from pathlib import Path
from luria_substrate import Placement, Segment
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.publication_profiles import select
from luria_substrate.documentation import inspect, review_document

BASE="https://github.com/dmarx/luria-substrate/"
def prepare(root):
    with Journal(root,validate=check) as j:
        r=j.record
        assert r.head==124
        def oid(code): return resolve(r,code)
        for code in ("COMMITMENT","conceptual-subtype-of","QUERY-COMMITMENT-UNION","QUERY-COMMITMENTS","description","SOURCE","OBSERVATION","evidence","Active"):
            assert not r.get(oid(code)).data["withdrawn"],code
        query=oid("QUERY-COMMITMENT-UNION")
        binding=oid("QUERY-COMMITMENTS")
        concept=oid("COMMITMENT")
        pred=oid("conceptual-subtype-of")
        previous=r.query_result(binding)
        before=r.get(query)
        spec=before.data["realization"]
        assert spec["types"]==[["reachable","root","p","incoming","transitive"]]
        t=r.transaction(actor="ChatGPT",reason="Owner endorses upward closed conceptual membership using existing v5 query; defer metatype governance pending concrete demand")
        # Preserve existing query/binding identity and explicit category edges.
        t.revise_expression_query(query,**{**spec,"types":["root",*spec["types"]]})
        desc=oid("description")
        def source(code,title,url):
            assert r.resolve(code) is None
            return t.create(code=code,type_id=oid("SOURCE"),properties={oid("source-title"):title,oid("source-locator"):url})
        owner=source("SRC-CONCEPTUAL-MEMBERSHIP-REVIEW","Participant report: owner endorses conceptual subsumption, defers metatype governance, challenges necessity of new library API. PR 169 is implementation trace, not full conversation.",BASE+"pull/169")
        demo=source("SRC-CONCEPTUAL-MEMBERSHIP-FIXTURE","Transaction-only conceptual membership demonstration, exact revision ccb30dee930421345d0257d65bd969c8c1a79fa8",BASE+"actions/runs/49178337505")
        meta=source("SRC-METATYPE-EXPERIMENT","Corrected disposable metaclass versus subsumption experiment; no adopted metamodel",BASE+"actions/runs/49177822062")
        failed=source("SRC-METATYPE-EXPERIMENT-INITIAL","Initial metaclass experiment reached negative control but final role relation lookup failed",BASE+"actions/runs/49171295898")
        def obs(code,title,body,refs):
            assert r.resolve(code) is None
            text=f"\n## {title}\n\n{body}\n"
            f=t.fragment(text,authors=["ChatGPT"])
            ob=t.composition([Placement.slice(f,0,len(text))],code=code,type_id=oid("OBSERVATION"),standing=oid("Active"))
            for s in refs: t.relate(ob,oid("evidence"),s)
            return ob
        obs("OBS-073","Conceptual closure is expressible without a library extension",
            "The owner challenged the need for an ad hoc conceptual membership API after the assistant had already identified native v5 reachability. PR 169 initially added an unnecessary library interface; its corrected revision removes every library change and exercises ordinary query definitions and bindings with root plus transitive incoming selectors, overlapping parents, loss of last support and cycles. All four CI workflows passed. Existing v5 text-result semantics cover the project commitment population; arbitrary nontext identity results are a distinct capability with no demonstrated demand in this inquiry. Revise the existing commitment query to include its root structural partition, retaining its binding and conceptual hierarchy. No inferred structural assignment, standing, contract inheritance, or new engine.",[owner,demo])
        obs("OBS-074","Metatype classification is distinct but its governance is deferred",
            "The owner distinguishes conceptual subsumption (upward-closed membership) from classification of type definitions as objects; the latter is relevant to generic ontological purposes but awaits demonstrated need. Disposable PR 168 confirms existing define_type classification can enforce required definition metadata and predicate endpoint type contracts without changing subsumption; an ordinary entity can also satisfy that metaclass classification, so kind exclusivity is not enforced. The initial relational-alternative check failed due to reversed incoming lookup arguments; corrected experiment passes and confirms an independent role relation can identify the intended definitions. No new kernel kind, metatype governance obligation or live reclassification adopted. Reconsider when a concrete definition-level query or validation need cannot be adequately met by existing relations and contracts.",[owner,meta,failed])
        # Dogfood lifecycle intent as a visible part of the registered protocol publication.
        view=oid("VIEW-VERIFICATION-PROTOCOL")
        t.revise_view(view,[Segment.follow(oid("PROTOCOL-VERIFICATION-STEWARDSHIP")),Segment.follow(oid("PROTOCOL-VERIFICATION-LIFECYCLE")),Segment.follow(oid("LIFECYCLE-VERIFICATION-PILOT"))])
        j.append(t)
        after=r.query_result(binding)
        assert set(after["candidate_types"])==set(previous["candidate_types"])|{concept}
        assert after["members"]==previous["members"] # direct root population currently empty
        assert r.get(query).number==before.number+1
        assert not r.findings() and not r.obligations()
        assert "Lifecycle intention of the verification pilot" in select(r,oid("PUB-VERIFICATION-STEWARDSHIP")).text
        info=inspect(r,oid("DOC-HANDOFF"))
        assert info.status=="stale"
        assert {c["code"] for c in info.changes}=={"OBS-073","OBS-074"}
        assert all(c["before"] is None and c["after"]==1 for c in info.changes)
        assert all(c["status"]=="fresh" for c in info.children) and not info.blockers
        review_document(j,oid("DOC-HANDOFF"),actor="ChatGPT",reason="Scoped review of conceptual membership correction and deferred metatype investigation observations; no execution or acceptance judgment.",expected_head=125)
        assert inspect(r,oid("DOC-HANDOFF")).status=="fresh"
        print("CONCEPTUAL_MEMBERSHIP",len(after["members"]),len(after["candidate_types"]),flush=True)
    with Journal(root,validate=check) as j:
        assert j.record.head==126
        assert not j.record.findings() and not j.record.obligations()
    for n in (125,126):
        print(f"CONCEPTUAL_ENTRY_{n}="+json.dumps((root/f"{n:06}.json").read_text()),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    prepare(p.parse_args().journal)
