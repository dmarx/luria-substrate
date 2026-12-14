"""Independent bounded dialectic fixture; no new generic query semantics."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from luria_substrate import RealizationRecord, Placement, BlockedView
from luria_substrate.kernel import FORMATS
from luria_substrate.structured_selection import digest
from project.nested_dialectic_trial import capture_thread, render_thread

class DialecticTests(unittest.TestCase):
    def test_nested(self):
        for storage in FORMATS:
            with self.subTest(storage=storage), TemporaryDirectory() as tmp:
                path=Path(tmp)/"record.db"
                with RealizationRecord(path,storage=storage) as r:
                    t=r.transaction(actor="test",reason="typed dialectic fixture")
                    claim,arg,theory=[t.define_type() for _ in range(3)]
                    obj,con,und,ground,corr,deny=[t.define_predicate() for _ in range(6)]
                    def material(code,typ):
                        text=code+" α😀"
                        f=t.fragment(text,authors=["fixture author"],source="synthetic "+code)
                        return t.composition([Placement.slice(f,0,len(text))],code=code,type_id=typ)
                    a,b,c,d,e=[material(x,claim) for x in "ABCDE"]
                    g,h=[material(x,arg) for x in "GH"]
                    z=material("Z",theory)
                    t.relate(b,obj,a);t.relate(c,obj,a);t.relate(c,obj,b)
                    t.relate(d,obj,e);t.relate(e,obj,d)
                    for w in (g,h):t.relate(w,con,a);t.relate(b,und,w)
                    t.relate(a,ground,z);t.relate(a,corr,z);t.relate(c,deny,z)
                    def bind(variables,edges,project,values):
                        params={k:"type" if k in ("claim","arg","theory") else "predicate" for k in values}
                        q=t.define_relational_query(version=8,variables=variables,parameters=params,edges=edges,filters=[],project=project)
                        return t.bind(q,values)
                    both={"parent":"claim","reply":"claim"}
                    bindings={"objection":bind(both,[["reply","obj","parent"]],["parent","reply"],{"claim":claim,"obj":obj}),
                    "undercut":bind({**both,"witness":"arg"},[["witness","con","parent"],["reply","und","witness"]],["parent","reply","witness"],{"claim":claim,"arg":arg,"con":con,"und":und})}
                    for role,p in (("denial-ground",ground),("denial-corroboration",corr)):
                        bindings[role]=bind({**both,"witness":"theory"},[["parent","rel","witness"],["reply","deny","witness"]],["parent","reply","witness"],{"claim":claim,"theory":theory,"rel":p,"deny":deny})
                    t.commit()
                    frozen=capture_thread(r,bindings)
                    expected={"objection":{(a,b),(a,c),(b,c),(e,d),(d,e)},"undercut":{(a,b,g),(a,b,h)},"denial-ground":{(a,c,z)},"denial-corroboration":{(a,c,z)}}
                    for role,rows in expected.items():
                        self.assertEqual({tuple(cell["id"] for cell in row) for row in frozen["selection"]["flat"][role]["result"]["rows"]},rows)
                    nodes=frozen["selection"]["nodes"]
                    self.assertEqual({n["identity"]["id"] for n in nodes if n["reference_to"] is None},{a,b,c,d,e})
                    self.assertEqual(len(nodes),11) # 2 roots plus nine distinct labeled edges
                    self.assertEqual({tuple(n["edge_row"]) for n in nodes if n["edge_row"] is not None},{(role,i) for role,rows in expected.items() for i in range(len(rows))})
                    for i,n in enumerate(nodes):
                        if n["reference_to"] is not None:
                            self.assertLess(n["reference_to"],i)
                            self.assertEqual(nodes[n["reference_to"]]["identity"],n["identity"])
                    for flat in frozen["selection"]["flat"].values():
                        for entry in flat["occurrences"]:
                            self.assertEqual(entry["text"],"".join(r.revision(span["fragment"],1).data["text"]["content"][span["start"]:span["end"]] for span in entry["sources"]))
                    output=render_thread(frozen)
                    entries={(role,*ent["path"]):ent for role,flat in frozen["selection"]["flat"].items() for ent in flat["occurrences"]}
                    for pos in output["positions"]:
                        self.assertEqual(output["text"][pos["start"]:pos["end"]],entries[tuple(pos["path"])]["text"])
                    with self.assertRaises(BlockedView):capture_thread(r,bindings,max_occurrences=2)
                    t=r.transaction(actor="test",reason="freeze prior selection")
                    import json
                    cap=t.fragment(json.dumps(frozen));t.commit()
                    t=r.transaction(actor="test",reason="add new material")
                    f=t.fragment("changed");t.revise_composition(a,[Placement.slice(f,0,7)]);t.commit()
                    self.assertNotEqual(capture_thread(r,bindings)["selection_digest"],frozen["selection_digest"])
                    self.assertEqual(render_thread(frozen),output)
                with RealizationRecord(path,storage=storage) as r:
                    self.assertEqual(render_thread(json.loads(r.revision(cap,1).data["text"]["content"])),output)
                    self.assertEqual(digest(frozen["selection"]),frozen["selection_digest"])
