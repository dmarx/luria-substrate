"""Positive-only physical cache: snapshots, writer leases and bounded memory."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from luria_substrate import Collection, AccessPath, Store, RealizationRecord, Placement, StaleHead
from luria_substrate.read_cache import WeightedLRU
from test_compact import apply, equal


class ReadCacheTests(unittest.TestCase):
    def test_weighted_lru_budget_and_oversize(self):
        cache = WeightedLRU(2048)
        cache.put("small", ("a", 1))
        self.assertEqual(cache.get("small"), ("a", 1))
        for i in range(40):
            cache.put(i, "x"*200)
            self.assertLessEqual(cache.bytes, cache.budget)
        self.assertIsNone(cache.get("small"))
        self.assertEqual(cache.put("huge", "x"*9000), "x"*9000)
        self.assertIsNone(cache.get("huge"))
        cache.clear()
        self.assertEqual(cache.bytes, 0)

    def test_repeated_read_avoids_atom_resolution_but_not_live_index(self):
        cols = (Collection("base", 2),)
        paths = (AccessPath("key", "base", (0,)),)
        text = "α😀 content " * 100
        value = json.dumps({"body": text})
        with Store(":memory:", cols, paths, (), storage="interned") as s:
            apply(s, {("base", ("key", value))})
            self.assertEqual(s.lookup("key", ("key",)), {("key", value)})
            trace = []
            s.db.set_trace_callback(trace.append)
            try:
                self.assertEqual(s.lookup("key", ("key",)), {("key", value)})
            finally:
                s.db.set_trace_callback(None)
            self.assertFalse(any("FROM atom_pool" in q or "FROM tuple_pool WHERE" in q for q in trace))
            self.assertTrue(any("FROM access_entry" in q for q in trace))
            self.assertLessEqual(s._read_decoded.bytes, s._read_decoded.budget)
            # Cached tuple content must not mask direct local corruption.
            s.db.execute("DELETE FROM atom_pool")
            with self.assertRaisesRegex(RuntimeError, "missing physical atom"):
                s.facts("base")

    def test_snapshot_isolation_external_commits_and_no_negative_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"native.db"
            with RealizationRecord(path, storage="interned") as a, RealizationRecord(path, storage="interned") as b:
                t = a.transaction(actor="test", reason="create")
                f = t.fragment("old text")
                c = t.composition([Placement.slice(f,0,8)], code="C")
                t.commit()
                self.assertEqual(a.realize(c).text, "old text")
                self.assertIsNone(a.resolve("NEW"))
                with a.snapshot() as head:
                    t = b.transaction(actor="test", reason="edit and rename")
                    t.replace_range(c,0,3,"new")
                    t.commit()
                    t = b.transaction(actor="test", reason="rename")
                    t.revise(c,code="NEW")
                    t.commit()
                    self.assertEqual(a.head, head)
                    self.assertEqual(a.realize(c).text,"old text")
                    self.assertIsNone(a.resolve("NEW"))
                self.assertEqual(a.resolve("NEW"),c)
                self.assertEqual(a.realize(c).text,"new text")
                self.assertIsNone(a.resolve("C"))
                self.assertEqual(a.get(c),b.get(c))

    def test_rejected_candidate_and_manual_rollback_do_not_poison_cache(self):
        cols = (Collection("base",2),)
        paths = (AccessPath("key","base",(0,)),)
        with Store(":memory:",cols,paths,(),storage="interned") as s:
            apply(s,{("base",("key","old"))})
            self.assertEqual(s.lookup("key",("key",)),{("key","old")})
            def veto(r):
                self.assertEqual(r.lookup("key",("key",)),{("key","new")})
                raise RuntimeError("veto")
            with self.assertRaisesRegex(RuntimeError,"veto"):
                apply(s,{("base",("key","new"))},{("base",("key","old"))},validate=veto)
            self.assertEqual(s.lookup("key",("key",)),{("key","old")})
            self.assertFalse(s.lookup("key",("transient",)))
            # Caller-owned SQL transaction is never allowed to populate
            # the committed cache, including rolled-back handle allocation.
            s.db.execute("BEGIN IMMEDIATE")
            try:
                s._change("base",("transient","discarded"),True,set())
                self.assertEqual(s.lookup("key",("transient",)),{("transient","discarded")})
            finally:
                s.db.rollback()
            self.assertFalse(s.lookup("key",("transient",)))
            apply(s,{("base",("transient","different"))})
            self.assertEqual(s.lookup("key",("transient",)),{("transient","different")})
            self.assertEqual(s.lookup("key",("key",)),{("key","old")})

    def test_cache_ablation_exact_state_and_type_validation(self):
        cols = (Collection("base",1),)
        paths = (AccessPath("key","base",(0,)),)
        with patch.dict("os.environ",{"LURIA_INTERNED_CACHE":"0"}):
            a = Store(":memory:",cols,paths,(),storage="interned")
        with a, Store(":memory:",cols,paths,(),storage="interned") as b:
            self.assertTrue(b._optimize)
            self.assertFalse(a._optimize)
            text = "shared text " * 100
            batch = {("base",(1,)),("base",("1",)),("base",(text,)),
                     ("base",(json.dumps({"body":text}),))}
            self.assertEqual(apply(a,batch),apply(b,batch))
            for _ in range(3):
                for _, row in batch:
                    self.assertEqual(a.lookup("key",row),b.lookup("key",row))
            with self.assertRaises(TypeError):
                b.lookup("key",(True,))
            equal(self,a,b)
