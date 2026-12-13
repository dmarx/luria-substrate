"""Declared row interfaces share validation and do not require live answers."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from luria_substrate import RealizationRecord, InvalidMutation, BlockedView
from luria_substrate.kernel import FORMATS


def tx(r):
    return r.transaction(actor="test",reason="declared schema inspection")


class DeclaredQuerySchemaTests(unittest.TestCase):
    def test_schema_when_blocked(self):
        for storage in FORMATS:
            with self.subTest(storage=storage),TemporaryDirectory() as tmp:
                self.exercise(Path(tmp)/"record.db",storage)

    def exercise(self,path,storage):
        def open_db():
            return RealizationRecord(path,storage=storage)
        with open_db() as r:
            t=tx(r);typ=t.define_type();field=t.define_field("string")
            d=dict(version=8,variables={"a":"t"},parameters={"t":"type"},
                   edges=[],filters=[],project=["a"])
            q=t.define_relational_query(**d)
            source=t.bind(q,{"t":typ})
            p={"source":"query_binding","t":"type","default":"json"}
            bound={"source":source,"t":typ,"default":"unknown"}
            expr=["order",["extend",["input","source",[["a","t"]]],[
                ["label",["text"],["fallback",["as","text",["field","a",field]],
                    ["param","default"]]]]], [["label","asc"]]]
            cq=t.define_composition_query(version=11,parameters=p,expression=expr)
            binding=t.bind(cq,bound)
            t.commit()
            expected=[{"name":"a","kind":"identity","type":typ},{"name":"label","kind":"text"}]
            def check(r,live=True):
                h=r.head
                schema=r.declared_query_schema(binding)
                self.assertEqual(schema["head"],h)
                self.assertEqual(schema["columns"],expected)
                self.assertEqual(schema["binding_revision"],r.revision(binding).number)
                self.assertEqual(schema["query_revision"],r.revision(cq).number)
                self.assertEqual(schema["version"],11)
                self.assertEqual(r.head,h)
                if live:
                    self.assertEqual(schema["columns"],r.query_result(binding)["columns"])
                else:
                    with self.assertRaises(BlockedView):r.query_result(binding)
            self.assertEqual(r.query_result(binding)["rows"],[])
            check(r)
            # Prove the API does not fetch any maintained answer.
            original=r.lookup
            def lookup(name,*args,**kwargs):
                if name=="query_result_of":
                    self.fail("schema inspection read a result")
                return original(name,*args,**kwargs)
            with patch.object(r,"lookup",side_effect=lookup):
                self.assertEqual(r.declared_query_schema(binding)["columns"],expected)
            t=tx(r);t.create(type_id=typ,properties={field:"example"});t.commit();check(r)
            t=tx(r);t.withdraw(field);t.commit();check(r,False)
            t=tx(r);t.restore(field);t.commit();check(r)
            t=tx(r);t.withdraw(typ);t.commit();check(r,False)
            t=tx(r);t.restore(typ);t.commit();check(r)
            t=tx(r);t.revise_relational_query(q,**{**d,"variables":{"b":"t"},"project":["b"]});t.commit()
            check(r,False)
            self.assertEqual(r.declared_query_schema(source)["columns"],
                [{"name":"b","kind":"identity","type":typ}])
            t=tx(r);t.revise_relational_query(q,**d);t.commit();check(r)
            t=tx(r);t.revise_binding(binding,cq,{**bound,"source":binding});t.commit();check(r,False)
            t=tx(r);t.revise_binding(binding,cq,bound);t.commit();check(r)
            t=tx(r);t.withdraw(binding);t.commit();check(r,False)
            t=tx(r);t.restore(binding);t.commit();check(r)
            # Definition changes are allowed to block old local bindings;
            # do not invent a resolved schema for an unbound type parameter.
            t=tx(r);t.revise_composition_query(cq,version=11,
                parameters={"source":"query_binding","other":"type"},
                expression=["input","source",[["a","other"]]]);t.commit()
            with self.assertRaisesRegex(InvalidMutation,"parameter mismatch"):
                r.declared_query_schema(binding)
            t=tx(r);t.revise_composition_query(cq,version=11,parameters=p,expression=expr);t.commit()
            check(r)
            t=tx(r);t.withdraw(source)
            def veto(candidate):
                check(candidate,False)
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):t.commit(validate=veto)
            check(r)
        with open_db() as r:
            check(r)
