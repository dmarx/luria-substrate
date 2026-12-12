"""Register execution evidence before integrating migrated history."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement
from luria_substrate.journal import Journal
from luria_substrate.project_record import check
root=Path(sys.argv[1])
with Journal(root,validate=check) as j:
    r=j.record
    assert r.head==87
    t=r.transaction(actor="ChatGPT",reason="Register measured history migration execution and scoped observation")
    def body(code,title,text,typ,**kw):
        material="\n## "+title+"\n\n"+text+"\n"
        f=t.fragment(material,authors=["ChatGPT"])
        return t.composition([Placement.slice(f,0,len(material))],code=code,type_id=r.resolve(typ),**kw)
    protocol=r.resolve("PROTOCOL-HISTORY-MIGRATION")
    experiment=body("EXPERIMENT-HISTORY-MIGRATION-001","Paired history migration and replay","Executed against 87 format-1 entries on a hosted Python 3.12 runner. Matched exact bytes to reachable Git commits for all entries. Independently generated crosswalk twice; compared every sequential state in JSON, compact and interned layouts, exact base facts and ordered commit rows, logical tables without documentation, four search terms, then final policy and full logical digest. Separate uninterrupted in-process Journal constructor samples and materialization. No claim of causal speedup. Source was not modified.","EXPERIMENT",properties={r.resolve("protocol-revision"):[protocol,r.get(protocol).number],r.resolve("experiment-run"):{"source":"https://github.com/dmarx/luria-substrate/actions/runs/48909736087/job/150421772947","code_ref":"47574379c60b0fb56c53b97e7d159d8a0a14de98","parameters":{"head":87,"storage":["json","compact","interned"],"python":"3.12","samples_per_arm":1},"registration":"Protocol committed before execution","departures":["Full replay arms use new records in the same process, not independent processes; fixed order.","Historical comparison uses logical tables and four search probes, not exhaustive queries or every possible realization.","Checkpoint, changeset, cross-lineage identity collision and metadata persistence in materialized databases remain unverified."]}})
    t.relate(experiment,r.resolve("executed-under"),protocol)
    source=t.create(code="SRC-HISTORY-REPLAY-001",type_id=r.resolve("SOURCE"),properties={r.resolve("source-locator"):"https://github.com/dmarx/luria-substrate/actions/runs/48909736087/job/150421772947",r.resolve("source-title"):"History migration pilot: timing and equivalence logs"})
    obs=body("OBS-041","Historical envelope migration preserves tested logical states with small measured replay cost","All 87 entries matched exact Git bytes. Original and migrated arms agreed at every tested historical state across JSON, compact and interned layouts; final logical digest 275aed4c6d9d44f0df08eb098423148eb1e608da016d1bd7708fdfb2bce3200e. Full replay original/migrated seconds: JSON 4.549/4.581, compact 4.864/4.856, interned 4.187/4.186. Original materialized bytes 37556224, 17084416, 10944512 respectively, unchanged after migration. One sample per arm, fixed order in same process, no causal inference or statistical precision. Remaining checks listed on experiment; this observation does not authorize integration.","OBSERVATION",standing=r.resolve("Active"))
    t.relate(obs,r.resolve("evidence"),source)
    t.relate(obs,r.resolve("interprets-experiment"),experiment)
    j.append(t)
    print("NATIVE_HISTORY_EVIDENCE_88="+json.dumps((root/"000088.json").read_text()))
