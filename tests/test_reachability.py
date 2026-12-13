"""The traversal primitive is not tied to native type selectors (OBS-051)."""
import unittest

from luria_substrate.reachability import reachable


class ReachabilityTests(unittest.TestCase):
    def test_diamond_cycle_and_empty_leaf(self):
        graph = {"a": ("b", "c"), "b": ("d",), "c": ("d", "a"), "d": ()}
        reads = []

        def neighbors(node):
            reads.append(node)
            return graph[node]

        self.assertEqual(reachable("a", neighbors), {"b", "c", "d"})
        self.assertCountEqual(reads, graph.keys())
        reads.clear()
        self.assertEqual(reachable("a", neighbors, transitive=False), {"b", "c"})
        self.assertEqual(reads, ["a"])
        reads.clear()
        self.assertEqual(reachable("d", neighbors), set())
        self.assertEqual(reads, ["d"])

    def test_self_edge(self):
        for transitive in (False, True):
            self.assertEqual(reachable("a", lambda _: ("a",), transitive=transitive), set())
