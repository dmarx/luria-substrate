"""Interned physical format: exact typed/lexical equality and native parity."""
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate import Collection, AccessPath, Domain, Operator, Store, RealizationRecord, IncompatiblePlan, StaleHead, Placement, Segment
from luria_substrate.kernel import encode
from luria_substrate.value_pool import ValuePool, handles, varint
from luria_substrate.journal import Journal, stage_entry
from luria_substrate.migration import migrate
from test_compact import equal, graph, apply


class InternedTests(unittest.TestCase):
    def test_typed_and_lexical_roundtrip_and_real_text_sharing(self):
        text = 'α😀 "quote" \\ backslash \n' * 30
        structured = json.dumps({"content": text, "authors": ["Alice"], "v": 1},
                                ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        other = json.dumps({"content": text, "authors": ["Bob"]},
                           ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        # Noncanonical spellings, duplicate keys, escaped solidus, literal
        # Unicode and surrogate strings are preserved, never normalized.
        values = [1, "1", -2**100, 2**100, "", "\ud800", text, structured, other,
                  '{ "content" : ' + json.dumps(text) + ', "content":null }',
                  '["\\u0061","\\/",1e0]', json.dumps({"text": text}, ensure_ascii=False),
                  "not JSON " + text, json.dumps({"nested": structured})]
        cols = (Collection("base", 1),)
        paths = (AccessPath("by_value", "base", (0,)),)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "interned.db"
            with Store(path, cols, paths, (), storage="interned") as r:
                apply(r, {("base", (v,)) for v in values})
                self.assertEqual(r.facts("base"), {(v,) for v in values})
                for v in values:
                    self.assertEqual(r.lookup("by_value", (v,)), {(v,)})
                raw = text.encode("utf-8")
                leaf, = r.db.execute("SELECT id FROM atom_pool WHERE kind=1 AND data=?", (raw,))
                self.assertEqual(r.db.execute("SELECT count(*) FROM atom_pool WHERE kind=1 AND data=?",
                                              (raw,)).fetchone()[0], 1)
                self.assertGreaterEqual(r.db.execute("SELECT count(*) FROM atom_pool WHERE kind=2").fetchone()[0], 3)
                self.assertEqual(r.db.execute("SELECT typeof(data) FROM tuple_pool LIMIT 1").fetchone(), ("blob",))
                # Both envelopes refer to the same raw text atom.
                from luria_substrate.value_pool import _skeleton_parts
                leaves = []
                for value in (structured, other):
                    tid = r._token((value,))
                    data, = r.db.execute("SELECT data FROM tuple_pool WHERE id=?", (tid,)).fetchone()
                    aid, = handles(data)
                    kind, packed = r.db.execute("SELECT kind,data FROM atom_pool WHERE id=?", (aid,)).fetchone()
                    self.assertEqual(kind, 2)
                    leaves.append([p for p in _skeleton_parts(packed) if type(p) is int])
                self.assertEqual(leaves, [[leaf[0]], [leaf[0]]])
            with Store(path, cols, paths, (), storage="interned") as r:
                self.assertEqual(r.facts("base"), {(v,) for v in values})
            for fmt in ("json", "compact"):
                with self.assertRaises(IncompatiblePlan):
                    Store(path, cols, paths, (), storage=fmt)

    def test_original_json_tuple_equality_for_surrogate_pair(self):
        collections = (Collection("base", 1),)
        paths = (AccessPath("key", "base", (0,)),)
        with Store(":memory:", collections, paths, ()) as a, Store(
                ":memory:", collections, paths, (), storage="interned") as b:
            for value in ("\ud83d\ude00", "😀", "\ud800"):
                self.assertEqual(apply(a, {("base", (value,))}),
                                 apply(b, {("base", (value,))}))
                self.assertEqual(a.lookup("key", (value,)), b.lookup("key", (value,)))
                equal(self, a, b)
            self.assertEqual(b.facts("base"), {("😀",), ("\ud800",)})

    def test_collision_rollback_and_negative_keys(self):
        cols = (Collection("subject", 1), Collection("input", 2), Collection("out", 2))
        paths = (AccessPath("subjects", "subject", ()), AccessPath("values", "input", (0,)))
        op = Operator("op", "out", ("values",), lambda key,r: r.lookup("values", key),
                      Domain("subjects", (), (0,)))
        long = "large leaf " * 50
        value = json.dumps({"text": long})
        with patch("luria_substrate.value_pool.atom_digest", return_value=b"same"):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "db"
                with Store(path, cols, paths, (op,), storage="interned") as a:
                    apply(a, {("subject", (1,)), ("subject", ("1",))})
                    def counts():
                        return [a.db.execute("SELECT count(*) FROM "+t).fetchone()[0]
                                for t in ("atom_pool", "tuple_pool")]
                    before = counts()
                    self.assertFalse(a.lookup("values", ("missing",)))
                    self.assertEqual(counts(), before)
                    def veto(r):
                        self.assertEqual(r.facts("out"), {(1, value)})
                        raise RuntimeError("veto")
                    with self.assertRaisesRegex(RuntimeError, "veto"):
                        apply(a, {("input", (1, value))}, validate=veto)
                    self.assertEqual(counts(), before)
                    with Store(path, cols, paths, (op,), storage="interned") as b:
                        apply(b, {("input", ("1", long))}, expected_head=1)
                    with self.assertRaises(StaleHead):
                        apply(a, {("input", (1, value))}, expected_head=1)
                    apply(a, {("input", (1, value))}, expected_head=2)
                    self.assertEqual(a.facts("out"), {(1, value), ("1", long)})
                    apply(a, removed={("subject", (1,))})
                    self.assertEqual(a.facts("out"), {("1", long)})

    def test_random_mutation_parity_and_restart(self):
        rng = random.Random(171)
        universe = ([("type",(c,"CLAIM")) for c in "abcd"] +
                    [("type",(c,"ARG")) for c in "xy"] +
                    [("edge",(a,p,c)) for a in "xy" for p in ("concludes","rests_on") for c in "abcd"]+
                    [("standing",(a,"Rejected")) for a in "xy"]+
                    [("line",(c,v)) for c in "abcd" for v in ("L","R")])
        state = set()
        with tempfile.TemporaryDirectory() as tmp, graph(":memory:", "json") as a:
            path = Path(tmp)/"db"
            for epoch in range(3):
                with graph(path, "interned") as b:
                    equal(self,a,b)
                    for _ in range(40):
                        batch=set(rng.sample(universe,rng.randint(1,5)))
                        self.assertEqual(apply(a,batch-state,batch&state),
                                         apply(b,batch-state,batch&state))
                        state ^= batch
                        equal(self,a,b)
                        with graph(":memory:", "json") as fresh:
                            apply(fresh,state)
                            for name in b.collections:
                                self.assertEqual(b.facts(name),fresh.facts(name))

    def test_native_capture_and_copy_migrations(self):
        root=Path(__file__).resolve().parents[1]/"record"/"transactions"
        with Journal(root) as a, Journal(root, storage="interned") as b:
            r,s=a.record,b.record
            equal(self,r._store,s._store)
            t=r.transaction(actor="test",reason="capture")
            capture=t.capture(r.resolve("WORKING-CONTEXT"))
            data={"actor":t.actor,"reason":t.reason,"expected_head":t.expected_head,
                  "commands":[{"id":oid,"operation":cmd.operation,"kind":cmd.kind,
                               "data":json.loads(cmd.payload)} for oid,cmd in t._commands.items()]}
            self.assertEqual(t.commit(),stage_entry(s,data).commit())
            equal(self,r._store,s._store)
            self.assertEqual(r.realize(capture),s.realize(capture))
            self.assertEqual(r.capture_manifest(capture),s.capture_manifest(capture))
            self.assertEqual(r.search("counterfeit"),s.search("counterfeit"))
            with tempfile.TemporaryDirectory() as tmp:
                src,dst,back=(Path(tmp)/n for n in ("a","b","c"))
                # Journal.materialize requires journal head; use SQLite backup
                # for this disposable candidate containing an extra capture.
                import sqlite3
                db=sqlite3.connect(src)
                try:
                    s._store.db.backup(db)
                finally:
                    db.close()
                report=migrate(src,dst,storage="compact")
                self.assertEqual((report.source_storage,report.target_storage),("interned","compact"))
                migrate(dst,back,storage="interned")
                with RealizationRecord(back,storage="interned") as c:
                    equal(self,r._store,c._store)
                    self.assertEqual(c.realize(capture),r.realize(capture))
                    self.assertEqual(c.search("counterfeit"),r.search("counterfeit"))
                other=Path(tmp)/"json"
                migrate(back,other,storage="json")
                with RealizationRecord(other) as c:
                    equal(self,r._store,c._store)

    def test_batched_multirow_reads(self):
        cols = (Collection("base", 2),)
        paths = (AccessPath("all", "base", (0,)),)
        long = "shared material " * 30
        rows = {("group", json.dumps({"i": i, "body": long})) for i in range(300)}
        with Store(":memory:", cols, paths, (), storage="interned") as r:
            apply(r, {("base", row) for row in rows})
            statements = []
            r.db.set_trace_callback(statements.append)
            try:
                self.assertEqual(r.lookup("all", ("group",)), rows)
                self.assertEqual(r.facts("base"), rows)
            finally:
                r.db.set_trace_callback(None)
            reads = [s for s in statements if s.startswith("SELECT id,kind,data FROM atom_pool WHERE id IN")]
            self.assertLess(len(reads), 20)  # two scans, 3 batches each, shared leaf
            self.assertTrue(reads)

    def test_missing_atom_detected_not_silently_decoded(self):
        with Store(":memory:",(Collection("a",1),),(),(),storage="interned") as db:
            apply(db,{("a",("text",))})
            db.db.execute("DELETE FROM atom_pool")
            with self.assertRaisesRegex(RuntimeError,"missing physical atom"):
                db.facts("a")
