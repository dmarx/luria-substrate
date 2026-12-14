"""Bounded matched-observation experiment on the frozen project journal."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from time import perf_counter

from luria_substrate.journal import Journal
from luria_substrate.project_record import check
from project.relational_record import RelationalRecord, encode, FANCYDOC_SOURCE


def compare(native, sql):
    assert native.head==sql.head
    identities=native.facts("identity")
    assert identities==sql.identities()
    counts={"identities":len(identities),"revisions":0,"material_revisions":0,
            "code_points":0,"source_spans":0,"projection_rows":0,
            "decision_roots":0,"evidence_gap_pairs":0,"membership_checks":0}
    digest=hashlib.sha256()
    for oid,kind in sorted(identities):
        old,new=native.history(oid),sql.history(oid)
        assert len(old)==len(new)
        for a,b in zip(old,new):
            assert (a.id,a.kind,a.number,a.commit,a.data)==(b.id,b.kind,b.number,b.commit,b.data),(oid,a.number)
            digest.update(encode([b.id,b.kind,b.number,b.commit,b.data]).encode("ascii"))
            counts["revisions"]+=1
            if kind in ("fragment","composition"):
                expected=native.realize(oid,a.number)
                seq=sql.material(oid,a.number)
                assert seq.render(sql)==expected.text,(oid,a.number)
                observed=[(str(x.run.lineage[0].placement) if kind=="composition" else None,
                           str(x.run.material.fragment),x.run.material.interval.start,
                           x.run.material.interval.end,x.output.start,x.output.end)
                          for x in seq.source_map()]
                assert observed==[(s.placement,s.fragment,s.start,s.end,s.output_start,s.output_end)
                                  for s in expected.sources],(oid,a.number)
                counts["material_revisions"]+=1
                counts["code_points"]+=len(expected.text)
                counts["source_spans"]+=len(expected.sources)
        assert sql.get(oid)==new[-1]
        # Exact historical lookups at each object's revision commit.
        for a,b in zip(old,new):
            assert sql.at(oid,a.commit)==b
    for name in ("public_code","classification","standing","property","asserted_relation",
                 "asserted_edge","successor","ontology_live"):
        expected=native.facts(name)
        assert sql.projection(name)==expected,name
        counts["projection_rows"]+=len(expected)
    for code,oid in native.facts("public_code"):
        assert sql.resolve(code)==oid
    # Compare type and standing intersections, independently ordered.
    types={t for t,_ in native.facts("classification")}
    standings={s for s,_ in native.facts("standing")}
    classification=defaultdict(set)
    standing=defaultdict(set)
    for t,x in native.facts("classification"):
        classification[t].add(x)
    for s,x in native.facts("standing"):
        standing[s].add(x)
    def ordered(ids):
        rows=[(native.get(x).data["code"],x) for x in ids]
        return tuple(x for _,x in sorted(rows,key=lambda t:(t[0] is None,t[0] or "",t[1])))
    for typ in sorted(types):
        assert sql.members(typ)==ordered(classification[typ])
        counts["membership_checks"]+=1
        for s in sorted(standings):
            assert sql.members(typ,s)==ordered(classification[typ]&standing[s])
            counts["membership_checks"]+=1
    # Independent graph expansion of native projected edges, not SQL output.
    decision,depends,evidence=(native.resolve(c) for c in ("DECISION","depends-on","evidence"))
    live={x for x,_ in native.facts("ontology_live")}
    edges=defaultdict(set)
    for s,p,t in native.facts("asserted_edge"):
        edges[s,p].add(t)
    for root in sorted(classification[decision]):
        seen={root} if root in live else set()
        pending=list(seen)
        while pending:
            node=pending.pop()
            new=(edges[node,depends]&live)-seen
            seen.update(new)
            pending.extend(new)
        expected=tuple(sorted((x,native.get(x).number) for x in seen-{root}
                              if not (edges[x,evidence]&live)))
        assert sql.evidence_gaps(root,depends,evidence)==expected
        counts["decision_roots"]+=1
        counts["evidence_gap_pairs"]+=len(expected)
    counts["revision_digest"]=digest.hexdigest()
    return counts


def run(directory):
    # Timings are diagnostic, not a matched-capability speedup claim.
    # Both replay the same source history in memory; native maintains more
    # derived semantics. Two order-reversed repetitions on one worker.
    timings=[]
    with tempfile.TemporaryDirectory() as temp:
        prefix=Path(temp)/"transactions"
        prefix.mkdir()
        for path in sorted(Path(directory).glob("*.json"))[:127]:
            shutil.copy2(path,prefix/path.name)
        for order in (("native","relational"),("relational","native")):
            stores={}
            row={}
            try:
                for backend in order:
                    start=perf_counter()
                    if backend=="native":
                        stores[backend]=Journal(prefix)
                    else:
                        stores[backend]=RelationalRecord()
                        stores[backend].replay(prefix)
                    row[backend+"_replay_s"]=perf_counter()-start
                native=stores["native"].record
                assert native.head==127
                assert stores["native"].digest=="fc99ffbf9a0e5d0236e4d5f9d41359337f193c9fbca5842e74e9b5a955931915"
                check(native)
                result=compare(native,stores["relational"])
                if timings:
                    assert result==previous
                previous=result
                timings.append({"order":order,**row})
            finally:
                for store in stores.values():
                    store.close()
        path=Path(temp)/"record.sqlite"
        with RelationalRecord(path) as store:
            store.replay(prefix)
            assert store.db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
            assert not store.db.execute("PRAGMA foreign_key_check").fetchall()
        with Journal(prefix) as journal, RelationalRecord(path) as store:
            assert compare(journal.record,store)==previous
        previous["relational_db_bytes"]=path.stat().st_size
        print("RELATIONAL_PROBE",json.dumps({
            "head":127,"fancydoc":FANCYDOC_SOURCE,"counts":previous,
            "replay_timings":timings,"timing_scope":"unequal maintained capabilities; in-memory replay only"
        },sort_keys=True),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    run(p.parse_args().journal)
