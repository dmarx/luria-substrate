"""Compare on-demand ontology projections at every frozen native journal prefix."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from luria_substrate import RealizationRecord
from luria_substrate.journal import entries, stage_entry
from luria_substrate.project_record import check
from project.relational_record import RelationalRecord, FANCYDOC_SOURCE
from project.relational_ontology import PROJECTIONS, evaluate, candidate_policy


def run(directory):
    source=entries(directory)[:127]
    assert len(source)==127
    assert source[-1].digest=="fc99ffbf9a0e5d0236e4d5f9d41359337f193c9fbca5842e74e9b5a955931915"
    totals=Counter()
    rules=Counter()
    timings={"native_projection_read_s":[],"on_demand_evaluation_s":[],
             "relational_replay_with_transition_check_s":[]}
    nonempty={"findings":0,"obligations":0}
    with RealizationRecord() as native, RelationalRecord() as sql:
        for entry in source:
            stage_entry(native,entry.data).commit()
            start=perf_counter()
            sql.apply_entry(entry.data,validate=candidate_policy)
            timings["relational_replay_with_transition_check_s"].append(perf_counter()-start)
            assert native.head==sql.head
            start=perf_counter()
            actual=evaluate(sql)
            timings["on_demand_evaluation_s"].append(perf_counter()-start)
            start=perf_counter()
            expected={name:native.facts(name) for name in PROJECTIONS}
            timings["native_projection_read_s"].append(perf_counter()-start)
            for name in PROJECTIONS:
                assert actual[name]==expected[name],(native.head,name,
                    actual[name]-expected[name],expected[name]-actual[name])
                totals[name]+=len(actual[name])
            for rule,*_ in actual["contract_finding"]:
                rules[rule]+=1
            nonempty["findings"]+=bool(actual["contract_finding"])
            nonempty["obligations"]+=bool(actual["migration_obligation"])
        check(native)
        final={name:len(rows) for name,rows in evaluate(sql).items()}
    result={
        "head":127,"fancydoc":FANCYDOC_SOURCE,"prefixes":len(source),
        "projection_comparisons":len(source)*len(PROJECTIONS),
        "rows_across_prefixes":dict(totals),"final_rows":final,
        "nonempty_prefixes":nonempty,"finding_rule_occurrences":dict(rules),
        "timing_scope":"one sequential pass, unequal work: native cached read versus fresh on-demand evaluation; replay includes event transition check",
        "timing_seconds":{k:{"sum":sum(v),"median":median(v),"max":max(v)}
                          for k,v in timings.items()},
    }
    print("ONTOLOGY_PROBE",json.dumps(result,sort_keys=True),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    run(p.parse_args().journal)
