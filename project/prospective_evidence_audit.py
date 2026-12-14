"""Bounded audit of new evidence relative to unchanged assessment pins.

Candidate relevance is an attributed human/agent judgment, not an inferred
semantic dependency or a satisfaction assessment. No authoritative writes.
"""
import json
from pathlib import Path
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.publication_profiles import select

# Deliberately small purposive sample; include negative controls.
CASES = (
    ("REQ-020","OBS-073","Positive: existing native v5 expression replaces unnecessary library API; directly bears on the criterion for demonstrated generic extension need."),
    ("REQ-018","OBS-062","Positive: owner correction on operational familiarity exposes a retrieval/application limitation distinct from availability of grounds."),
    ("REQ-023","OBS-067","Positive: query/binding/view metadata support and dictionary exposure extend reflective discovery beyond previous inventory."),
    ("REQ-020","OBS-074","Positive: existing generic classification/relations suffice for bounded metatype experiment; additional capability deferred."),
    ("REQ-020","OBS-071","Negative control: measured Python replay speed is not evidence of project/library separation."),
)
def audit(root):
    with Journal(root,validate=check) as j:
        r=j.record
        def oid(c): return resolve(r,c)
        assert r.head==127
        for c in ("DP-013","DP-015","GL-011","GL-015","REQ-018","REQ-020","REQ-023"):
            print("CONTEXT",c,r.realize(oid(c)).text,flush=True)
        print("ROADMAP",r.realize(oid("DOC-ROADMAP")).text if r.get(oid("DOC-ROADMAP")).kind=="composition" else "native documentation identity",flush=True)
        def members(c): return set(r.query_result(oid(c))["members"])
        all_a,fresh,review=map(members,("ASSESSMENTS-ALL","ASSESSMENTS-FRESH","ASSESSMENTS-REVIEW"))
        assert fresh|review==all_a and not fresh&review
        print("ASSESSMENT_COUNTS",len(all_a),len(fresh),len(review),flush=True)
        inbox=select(r,oid("PUB-REVIEW-INBOX"))
        print("INBOX_COUNTS",[(s["title"],len(s["selection"]["result"]["rows"])) for s in inbox.metadata["sections"]],flush=True)
        by_req={}
        for i in sorted(all_a):
            v=r.get(i)
            target=v.data["text"]["selection"][0]
            by_req.setdefault(target,[]).append(v)
        for req,obs,judgment in CASES:
            rv=r.get(oid(req)); ev=r.get(oid(obs))
            print("OBSERVATION",obs,r.realize(ev.id).text,flush=True)
            for av in by_req[rv.id]:
                val=av.data["text"]["value"]
                pinned={x[0] for x in val["reasons"]}
                assert ev.commit>av.commit
                assert ev.id not in pinned
                assert av.id in fresh
                print("CANDIDATE",json.dumps({"requirement":req,"assessment":av.data["code"],"assessment_revision":av.number,"assessment_commit":av.commit,"assessment_id":av.id,"observation":obs,"observation_id":ev.id,"observation_revision":ev.number,"observation_commit":ev.commit,"review_state":"fresh","judgment":judgment,"rationale":val["rationale"]}),flush=True)
            assert by_req[rv.id]
        print("AUDIT_COMPLETE",flush=True)

if __name__=="__main__":
    audit(Path("record/transactions"))
