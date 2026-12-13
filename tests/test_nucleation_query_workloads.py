"""Counterexamples for the independent #125 source oracle, not native parity."""
import unittest

from project.nucleation_query_workloads import (
    argument_rows, outline_rows, rank_backlog, backlog_page, reading_users, compare,
    reading_rows, published_reading_rows, works_rows, published_works_rows,
)


class WorkloadOracleTests(unittest.TestCase):
    def test_independent_witnesses_and_rejected_argument(self):
        docs = {
            "CLAIM-1": {"status": "Active"},
            "CLAIM-2": {"status": "Proposed"},
            "CLAIM-3": {"status": "Active", "undercuts": ["ARG-1"]},
            "ARG-1": {"status": "Active", "concludes": ["CLAIM-1"],
                      "rests_on": ["CLAIM-2", "CLAIM-2"]},
            "ARG-2": {"status": "Proposed", "concludes": ["CLAIM-1"],
                      "rests_on": ["CLAIM-2"]},
        }
        expected = {("CLAIM-1", "ARG-1", "CLAIM-2"),
                    ("CLAIM-1", "ARG-2", "CLAIM-2")}
        self.assertEqual(argument_rows(docs)["argued_from"], expected)
        docs["ARG-1"]["status"] = "Rejected"
        after = argument_rows(docs)
        self.assertEqual(after["argued_from"], {("CLAIM-1", "ARG-2", "CLAIM-2")})
        self.assertEqual({(c, p) for c, _, p in after["argued_from"]},
                         {("CLAIM-1", "CLAIM-2")})
        self.assertEqual(after["argued_for_undercut"],
                         {("CLAIM-1", "ARG-1", "CLAIM-3")})
        docs["ARG-2"]["status"] = "Rejected"
        self.assertEqual(argument_rows(docs)["argued_from"], set())
        self.assertEqual(len(argument_rows(docs)["argued_for"]), 2)

    def test_outline_full_tuple_comparison(self):
        page = """- [CLAIM-1](x)
  - [ARG-1](x)
    - [CLAIM-3](x)
- [CLAIM-2](x)
  - [ARG-1](x)
    - [CLAIM-3](x)
"""
        rows = outline_rows(page)
        self.assertEqual(rows["argued_for"], {("CLAIM-1", "ARG-1"), ("CLAIM-2", "ARG-1")})
        expected = {("CLAIM-1", "ARG-1", "CLAIM-3"), ("CLAIM-2", "ARG-1", "CLAIM-3")}
        self.assertEqual(rows["argued_for_undercut"], expected)
        counterfeit = {("CLAIM-1", "ARG-1", "CLAIM-3"), ("CLAIM-2", "ARG-1", "CLAIM-4")}
        self.assertFalse(compare(counterfeit, expected, "fixture")["equal"])

    def test_rank_defaults_ties_and_boundary(self):
        docs = {
            "LEAD-002": {"status": "Open", "method": ["reading"], "delegation": "agent",
                         "priority": 10, "urgency": "high"},
            "LEAD-001": {"status": "Open", "method": ["reading", "formal"], "delegation": "agent",
                         "priority": 10, "urgency": "high"},
            "LEAD-003": {"status": "Open", "method": "reading", "delegation": "agent"},
            "LEAD-004": {"status": "Closed", "method": ["reading"], "delegation": "agent",
                         "priority": 0},
            "LEAD-005": {"status": "Open", "method": ["reading"], "delegation": "human",
                         "priority": 1},
        }
        def top():
            return rank_backlog(docs, "reading", "agent")
        self.assertEqual(top(), [(10, 0, "LEAD-001"), (10, 0, "LEAD-002"), (50, 3, "LEAD-003")])
        docs["LEAD-003"]["priority"] = 1
        self.assertEqual(top()[0], (1, 3, "LEAD-003"))
        self.assertEqual(backlog_page("## Delegable to an agent\n3 Open leads\n| 1 | [LEAD-003](x) |\n## Reading\n"),
                         (3, ["LEAD-003"]))

    def test_first_line_and_empty_users(self):
        docs = {
            "THEORY-1": {"status": "Active", "corroborates": ["CLAIM-1"]},
            "THEORY-2": {"status": "Active"},
            "CLAIM-1": {"status": "Active", "grounds": ["THEORY-1"],
                        "line": ["a", "b"]},
            "CLAIM-2": {"status": "Rejected", "grounds": ["THEORY-1"], "line": "c"},
        }
        self.assertEqual(reading_users(docs),
                         {"THEORY-1": ({"CLAIM-1"}, {"a"}), "THEORY-2": (set(), set())})
        docs["CLAIM-1"]["line"].reverse()
        self.assertEqual(reading_users(docs)["THEORY-1"][1], {"b"})
        docs["CLAIM-1"]["status"] = "Superseded"
        self.assertEqual(reading_users(docs)["THEORY-1"], (set(), set()))


    def test_grouped_reading_rows_and_counterfeit_membership(self):
        lines = {"x": "First line", "y": "Second line", "z": "Empty line"}
        docs = {
            "THEORY-1": {"status": "Active", "corroborates": ["CLAIM-1"]},
            "THEORY-2": {"status": "Active", "tags": ["logic", "other"]},
            "THEORY-3": {"status": "Active"},
            "CLAIM-1": {"status": "Active", "line": ["x", "y"]},
            "CLAIM-2": {"status": "Active", "grounds": ["THEORY-1", "THEORY-1"], "line": ["y", "x"]},
            "CLAIM-3": {"status": "Active", "grounds": ["THEORY-2"]},
        }
        page = """| line | readings it uses |
|---|---|
| First line | 1 |
| Second line | 1 |
| Empty line | 0 |
## First line
- [THEORY-1](x): reading *(used by 2; also y)*
## Second line
- [THEORY-1](x): reading *(used by 2; also x)*
## Readings no line uses
### logic
- [THEORY-2](x): reading
### no primary topic
- [THEORY-3](x): reading
"""
        rows = reading_rows(docs, reading_users(docs), lines)
        published = published_reading_rows(page, lines)
        self.assertEqual(rows, published)
        # Both readings lack a line, but only THEORY-3 lacks a user.
        self.assertEqual(reading_users(docs)["THEORY-2"], ({"CLAIM-3"}, set()))
        self.assertEqual(reading_users(docs)["THEORY-3"], (set(), set()))
        docs["THEORY-2"]["tags"].reverse()
        self.assertIn(("THEORY-2", "other"),
                      reading_rows(docs, reading_users(docs), lines)["reading_unused_topics"])
        self.assertNotIn("primary_topic", docs["THEORY-2"])
        wrong = page.replace("used by 2", "used by 1", 1)
        self.assertFalse(compare(rows["reading_memberships"],
                                 published_reading_rows(wrong, lines)["reading_memberships"],
                                 "counterfeit")["equal"])

    def test_works_count_eligibility_and_empty_group(self):
        works = {"a":"A", "b":"B", "empty":"Empty"}
        docs = {"CLAIM-1":{"status":"Active","works":["a","a","b"]},
                "CLAIM-2":{"status":"Proposed","works":["a"]},
                "CLAIM-3":{"status":"Rejected","works":["a"]},
                "ARG-1":{"status":"Rejected","works":["a"]},
                "EXEC-1":{"status":"Superseded","works":["a"]}}
        page = """| [A](a.md) | 2 | 1 | 1 | yes |
| [B](b.md) | 1 | 1 | 0 | none yet |
| [Empty](empty.md) | 0 | 0 | 0 | none yet |
"""
        self.assertEqual(works_rows(docs, works), published_works_rows(page))
        docs["CLAIM-1"]["status"] = "Superseded"
        self.assertIn(("a",1,0,1,True), works_rows(docs, works))
