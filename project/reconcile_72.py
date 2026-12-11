"""One-off reviewed reconciliation of #72 into the pinned post-#84 history.

Run only on disposable copies. Preserve source bytes in native receipts.
Historical review captures are not renewed approvals. Code labels in historical
fragments remain unchanged; explicit translation is recorded separately.
"""
import argparse
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from luria_substrate.journal import Journal, entries, _stage
from luria_substrate.project_record import check, resolve
from luria_substrate.documentation import inspect_all, markdown
from luria_substrate.native import canonical

LOCAL = "fde3540d9630fc1f7b5fbd0187dacb42682e199dad6c64f805862fcff0856546"
SOURCE = "49853064d8d18bba68c75ec4478cd42bc9fd39b6c058e9bd3d362a29f0480b04"
COMMON = "e905cf3460a876debfdb8912c050dbfdc5130c356e5bbcc4b08e0142c1996b26"
DP = "2e3e0996-2dc3-47e5-9dc4-632c7c1d272e"
RENAMES = {
    "76ac3159-7b0d-4b25-ae8e-c665d8974ac4": "GL-013",
    "65b91875-8829-469c-bc6f-6e2c5125e8d1": "GL-014",
    "0c4fc761-62e8-44b0-8aec-ec81f97b8ffe": "GL-015",
    "1cc51bf2-e179-40e3-abe0-a02725380b4f": "OBS-038",
}
COUNTS = {56:20,57:4,58:1,59:1,60:11,61:1,62:41,63:1}
CAPTURES = {58,59,61,63}


def run(local, source):
    chain = entries(source)
    local_chain = entries(local)
    assert len(chain)==63 and chain[-1].digest==SOURCE
    assert len(local_chain)==71 and local_chain[-1].digest==LOCAL
    assert chain[54].digest==local_chain[54].digest==COMMON
    assert [e.digest for e in chain[:55]]==[e.digest for e in local_chain[:55]]
    with Journal(local,validate=check) as j:
        r=j.record
        for n in range(56,64):
            e=chain[n-1]
            assert len(e.data["commands"])==COUNTS[n]
            t=r.transaction(actor="ChatGPT",reason=f"Reconcile #72 source transaction {n} ({e.digest})")
            dispositions=[]
            for original in e.data["commands"]:
                c=json.loads(json.dumps(original))
                oid=c["id"]
                disposition="retain exact command"
                if n in CAPTURES:
                    assert c["kind"]=="composition" and "realization" in c["data"]
                    disposition="archive original capture in receipt; fresh combined review required"
                else:
                    if oid in RENAMES and c["operation"]=="create":
                        old=c["data"]["code"]
                        c["data"]["code"]=RENAMES[oid]
                        assert r.resolve(RENAMES[oid]) is None
                        disposition=f"preserve identity; translate code {old} to {RENAMES[oid]}"
                    if oid==DP and n==56:
                        existing=r.get(oid).data["text"]["pieces"]
                        incoming=c["data"]["text"]["pieces"]
                        common=r.revision(oid,1).data["text"]["pieces"]
                        assert incoming[:len(common)]==common
                        assert existing[:len(common)]==common
                        c["data"]["text"]["pieces"]=existing+incoming[len(common):]
                        disposition="combine disjoint additions to DP-013; preserve placement identities"
                    if c["operation"]=="revise" and "properties" in c["data"]:
                        c["data"]["properties"]={**r.get(oid).data["properties"],**c["data"]["properties"]}
                        disposition="merge incoming property changes with current properties"
                    _stage(t,c)
                dispositions.append({"id":oid,"disposition":disposition})
            receipt={"source_revision":n,"source_digest":e.digest,"source_entry":e.path.read_text(encoding="utf-8"),
                     "source_git":"8eb76fdc6c94b8ee4a16de6fff0b147b237a8da9",
                     "destination_parent":j.digest,"destination_revision":r.head+1,
                     "reviewer":"ChatGPT","dispositions":dispositions,
                     "code_translation":RENAMES,"historical_prose":"Original fragments retained; branch-local labels refer to source history. Current explanatory crosswalk required."}
            t.fragment(canonical(receipt),object_id=str(uuid5(NAMESPACE_URL,"luria-reconcile-72:"+e.digest)))
            j.append(t)
            print("APPLIED",n,r.head,j.digest,len(dispositions))
        for oid,code in RENAMES.items():
            assert r.resolve(code)==oid
        for doc in inspect_all(r).values():
            print("DOC_STATUS",doc.code,doc.status)
            if doc.status!="fresh":
                print(markdown(doc))
        print("CANDIDATE",r.head,j.digest,len(r.findings()),len(r.obligations()))
    for n in range(72,80):
        print(f"NATIVE_RECONCILE_{n}="+json.dumps((Path(local)/f"{n:06d}.json").read_text(encoding="utf-8")))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("local",type=Path)
    p.add_argument("source",type=Path)
    a=p.parse_args()
    run(a.local,a.source)
