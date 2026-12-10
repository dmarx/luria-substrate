"""Exercise the replay runner on a real two-commit Git fixture."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from luria_substrate.benchmark import digest


class BenchmarkTests(unittest.TestCase):
    def test_digest_order_independent_and_content_sensitive(self):
        a = ("doc", ("a", "CLAIM"))
        b = ("doc", ("b", "CLAIM"))
        self.assertEqual(digest([a, b]), digest([b, a]))
        self.assertNotEqual(digest([a]), digest([b]))

    @unittest.skipUnless(importlib.util.find_spec("luria"), "requires Luria")
    def test_replay_cold_warm_and_oracle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", str(repo), *args], text=True).strip()
            git("init", "-q")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.test")
            (repo / "luria.yaml").write_text("""
issue_url: https://example.test/issues/{n}
schemes:
  CLAIM:
    dir: record/claims.d
    output: docs/claims
    references:
      rests_on: {scheme: CLAIM, many: true, required: false}
patterns:
  inverted:
    match: "(c:CLAIM {status: 'Active'})-[:rests_on]->(p:CLAIM {status: 'Proposed'})"
chains:
  argument:
    scheme: CLAIM
    relation: rests_on
    invariant: status
    output: docs/argument.md
""")
            folder = repo / "record/claims.d"
            folder.mkdir(parents=True)
            def doc(code, status, extra=""):
                (folder / f"{code}.md").write_text(
                    f"---\nstatus: {status}\ntitle: {code}\ndate: '2026-01-01'\n"
                    f"{extra}---\n\n# {code}: {code}\n\nBody.\n")
            doc("CLAIM-001", "Active", "rests_on:\n- CLAIM-002\n")
            doc("CLAIM-002", "Proposed")
            git("add", ".")
            git("commit", "-qm", "baseline")
            first = git("rev-parse", "HEAD")
            doc("CLAIM-002", "Active")
            git("add", ".")
            git("commit", "-qm", "promote")
            second = git("rev-parse", "HEAD")
            (repo / "untracked.txt").write_text("preserve me")
            before = git("status", "--porcelain")
            report = root / "report.jsonl"
            command = [sys.executable, "-m", "luria_substrate.benchmark",
                       "replay", str(repo), first, second, "--cold", "--compare",
                       "last", "--output", str(report)]
            subprocess.run(command, check=True, capture_output=True, text=True)
            rows = [json.loads(line) for line in report.read_text().splitlines()]
            maintained = [r for r in rows if r["event"] == "maintenance"]
            self.assertEqual([r["mode"] for r in maintained],
                             ["baseline", "warm", "cold"])
            self.assertEqual([r["previous_head"] for r in maintained], [0, 1, 0])
            self.assertEqual(maintained[1]["output_digest"], maintained[2]["output_digest"])
            self.assertEqual(maintained[1]["fact_digest"], maintained[2]["fact_digest"])
            self.assertEqual(maintained[1]["commit"]["operators"]["direct"]["evaluated"], 0)
            self.assertEqual([r["status"] for r in rows if r["event"] == "parity"],
                             ["equal"])
            self.assertEqual(rows[-1]["event"], "complete")
            self.assertEqual(git("rev-parse", "HEAD"), second)
            self.assertEqual(git("status", "--porcelain"), before)
            self.assertEqual((repo / "untracked.txt").read_text(), "preserve me")
            self.assertEqual(git("worktree", "list", "--porcelain").count("worktree "), 1)
            rerun = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(rerun.returncode, 0)
            self.assertEqual(rows, [json.loads(line) for line in report.read_text().splitlines()])
