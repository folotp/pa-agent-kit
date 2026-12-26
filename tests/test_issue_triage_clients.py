"""Triage is the same in every client and repository, and calls no model (ADR 0001 D11 and D12, #240)."""

import ast
import unittest
from pathlib import Path

import triage_github as gh
from test_issue_triage_apply import plan, record
from triage_ids import covers

ROOT = Path(__file__).resolve().parents[1]
OTHER_AREAS = [{"label": "area: heating", "description": "Heating"}, {"label": "area: export", "description": "Exports"}]


class SameTriageTest(unittest.TestCase):
    def triaged(self, actor, areas=None):
        """The issue, its record and the kinds of writes after the same triage of the same issue, run as `actor`."""
        sim = gh.Sim(mode="apply")
        sim.write_actor = actor
        if areas:
            sim.config["areas"], sim.labels = areas, [area["label"] for area in areas]
        issue = sim.issue(1, type_name=None)
        chosen = {"value": "Task", "rationale": "work", "confidence": "HIGH"}
        sim.run(1, plan(1, type=chosen, areas=["area: storage", "area: heating"]))
        return issue, record(sim, 1), [entry[:2] for entry in sim.writes()]

    @covers("AT-CC-01")
    def test_every_client_makes_the_same_checks_and_writes(self):
        # Claude Code and Codex write as the agent account; the two bots stand for the Actions jobs.
        issue, found, writes = self.triaged(gh.AGENT)
        self.assertEqual((issue["type"]["name"], issue["status"]), ("Task", "Backlog"))
        self.assertTrue(writes)
        for actor in (gh.CLAUDE, gh.CODEX):
            with self.subTest(actor=actor["login"]):
                other, record_, other_writes = self.triaged(actor)
                self.assertEqual(other_writes, writes)
                for field in ("type", "status", "labels", "state"):
                    self.assertEqual(other[field], issue[field])
                self.assertEqual({k: v for k, v in record_.items() if k != "actor"},
                                 {k: v for k, v in found.items() if k != "actor"})

    @covers("AT-CC-01")
    def test_a_second_repository_shares_the_vocabulary_and_keeps_its_own_areas(self):
        first, _, _ = self.triaged(gh.AGENT)
        second, _, _ = self.triaged(gh.AGENT, OTHER_AREAS)
        self.assertEqual((second["type"], second["status"]), (first["type"], first["status"]))
        self.assertEqual([issue["labels"] for issue in (first, second)],
                         [["area: storage"], ["area: heating"]])


class NoModelTest(unittest.TestCase):
    @covers("AT-CC-12")
    def test_the_command_starts_only_git_and_opens_no_connection_of_its_own(self):
        """A model call needs a program or a connection. Every connection goes through `github_http`, to GitHub only."""
        sources = [ROOT / "harness/issue-triage", *sorted((ROOT / "harness/lib/issue_triage").glob("*.py"))]
        for path in sources:
            tree = ast.parse(path.read_text())
            with self.subTest(path.name):
                modules = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
                modules |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
                self.assertFalse({name for name in modules if name.split(".")[0] in ("http", "socket", "ssl", "asyncio")
                                  or name == "urllib.request"})
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                            and getattr(node.func.value, "id", "") in ("subprocess", "os") \
                            and node.func.attr in ("run", "Popen", "call", "check_call", "check_output", "system", "popen",
                                                   "execv", "execvp", "posix_spawn"):
                        self.assertRegex(ast.unparse(node.args[0]), r"^[\[(]+'git'")


if __name__ == "__main__":
    unittest.main()
