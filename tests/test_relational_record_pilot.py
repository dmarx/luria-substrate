"""Optional bounded counterexamples for the independent relational replay."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

from luria_substrate import Placement
from luria_substrate.journal import Journal, entries

HAS_FANCYDOC=importlib.util.find_spec("fancydoc") is not None
if HAS_FANCYDOC:
    from project.relational_record import RelationalRecord, ReplayError


@unittest.skipUnless(HAS_FANCYDOC,"optional pinned FancyDoc experiment")
class RelationalRecordPilotTests(unittest.TestCase):
    def test_trusted_history_duplicate_support_and_liveness(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with Journal(root) as journal, RelationalRecord() as sql:
                r=journal.record
                def apply(t):
                    journal.append(t)
                    sql.apply_entry(entries(root)[-1].data)
                    self.assertEqual(sql.head,r.head)
                    self.assertEqual(sql.identities(),r.facts("identity"))
                    for name in ("classification","standing","property","asserted_relation",
                                 "asserted_edge","public_code","successor","ontology_live"):
                        self.assertEqual(sql.projection(name),r.facts(name),name)
                    for oid,_ in r.facts("identity"):
                        self.assertEqual([v.data for v in sql.history(oid)],[v.data for v in r.history(oid)])
                t=r.transaction(actor="test",reason="base")
                typ=t.create("type")
                depends=t.create("predicate",code="D")
                evidence=t.create("predicate",code="E")
                a=t.create(code="A",type_id=typ)
                b=t.create(code="B",type_id=typ)
                w=t.create()
                e1=t.relate(a,depends,b)
                e2=t.relate(a,depends,b)
                t.relate(b,depends,a)
                f=t.fragment("A😀e\u0301",authors=["Alice"])
                p=Placement.slice(f,0,4)
                doc=t.composition([p,Placement.slice(f,0,4)])
                apply(t)
                self.assertEqual(sql.evidence_gaps(a,depends,evidence),((b,1),))
                self.assertEqual(sql.material(doc).render(sql),r.realize(doc).text)
                self.assertEqual(sql.members(typ),(a,b))
                t=r.transaction(actor="test",reason="remove one support and add evidence")
                t.withdraw(e1)
                e=t.relate(b,evidence,w)
                t.replace_range(doc,4,4,"!")
                apply(t)
                self.assertEqual(sql.evidence_gaps(a,depends,evidence),())
                self.assertEqual(sql.material(doc,1).render(sql),"A😀e\u0301"*2)
                self.assertEqual(sql.material(doc).render(sql),"A😀e\u0301!A😀e\u0301")
                t=r.transaction(actor="test",reason="withdraw evidence target and swap codes")
                t.withdraw(w)
                t.revise(a,code="B")
                t.revise(b,code="A")
                apply(t)
                self.assertEqual(sql.resolve("A"),b)
                self.assertEqual(sql.evidence_gaps(a,depends,evidence),((b,2),))
                t=r.transaction(actor="test",reason="remove final support")
                t.withdraw(e2)
                apply(t)
                self.assertEqual(sql.evidence_gaps(a,depends,evidence),())
                t=r.transaction(actor="test",reason="restore support")
                t.restore(e2)
                apply(t)
                self.assertEqual(sql.evidence_gaps(a,depends,evidence),((b,2),))
                self.assertEqual(sql.at(a,1).data["code"],"A")
                self.assertEqual(sql.at(a,3).data["code"],"B")
                before=sql.identities()
                with self.assertRaises(ReplayError):
                    sql.apply_entry(entries(root)[-1].data)
                self.assertEqual(sql.identities(),before)
                self.assertEqual(sql.head,r.head)

    def test_failed_material_replay_rolls_back_actual_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with Journal(root) as journal, RelationalRecord() as sql:
                r=journal.record
                t=r.transaction(actor="test",reason="base")
                f=t.fragment("abc")
                p=Placement.slice(f,0,3)
                doc=t.composition([p])
                journal.append(t)
                sql.replay(root)
                t=r.transaction(actor="test",reason="valid edit")
                g=t.fragment("xyz")
                t.revise_composition(doc,[Placement.slice(g,0,3)])
                journal.append(t)
                entry=entries(root)[-1].data
                # Corrupt only the new descriptor to reuse an existing ID.
                # A new fragment was inserted earlier in the same SQL transaction.
                for command in entry["commands"]:
                    if command["id"]==doc:
                        command["data"]["text"]["pieces"][0][0]=p.id
                with self.assertRaises(ReplayError):
                    sql.apply_entry(entry)
                self.assertEqual(sql.head,1)
                self.assertEqual(sql.material(doc).render(sql),"abc")
                self.assertIsNone(sql.get(g))
                self.assertEqual(sql.db.execute("SELECT count(*) FROM fragment").fetchone()[0],1)


if __name__=="__main__":
    unittest.main()
