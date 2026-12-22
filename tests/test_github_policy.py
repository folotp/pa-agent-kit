"""Offline acceptance tests of the GitHub policy and its committed client bindings."""

import ast
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RENDERER = "lib/github_policy.py"
POLICY = "github-policy.json"
CLAUDE = ".claude/settings.json"
CODEX = ".codex/rules/github.rules"


WRAPPERS = ["harness/gh-token.sh", "./harness/gh-token.sh", ".harness/gh-token.sh", "./.harness/gh-token.sh"]
BOTS = ["claude", "codex", "antigravity"]


def wrapped(command):
    """A Claude rule as rendered: the command, then the same command behind each bot wrapper."""
    return [f"Bash({command})"] + [f"Bash(*gh-token.sh {bot}*-- {command})" for bot in BOTS]


def codex_rules(path):
    """Read the literal argv and decision from the generated Starlark rules."""
    return [{arg.arg: ast.literal_eval(arg.value) for arg in call.value.keywords}
            for call in ast.parse(path.read_text()).body]


class GitHubPolicyTest(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory(prefix="github-policy-test.")
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.core = self.root / "harness"
        (self.core / "lib").mkdir(parents=True)
        shutil.copy2(ROOT / "harness" / RENDERER, self.core / RENDERER)
        for path in (self.root / CLAUDE, self.core / "bindings" / CLAUDE):
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({
                "env": {"OTHER": "keep"},
                "hooks": {"PreToolUse": [{"matcher": "Bash"}]},
                "permissions": {"allow": ["Bash(gh pr view *)"], "defaultMode": "default"},
            }))
        self.rows = [
            {"id": "feature", "operation": "Push a feature branch", "decision": "allow",
             "prefixes": [["git", "push", "origin", "HEAD:refs/heads/example"]]},
            {"id": "claim", "operation": "Take work", "decision": "ask",
             "prefixes": [["harness/issue-triage", "take"]]},
            {"id": "external", "operation": "Post upstream", "decision": "pa",
             "prefixes": [["gh", "issue", "create", "-R", "upstream/example"]]},
            {"id": "variable", "operation": "Change Actions variables", "decision": "deny",
             "prefixes": [["gh", "variable", "set"]]},
            {"id": "delete_repo", "operation": "Delete a repository", "decision": "deny",
             "enforced_by": "GitHub requires administrator access.",
             "prefixes": [["gh", "repo", "delete"]]},
            {"id": "workflow", "operation": "Change a workflow by REST", "decision": "ask",
             "claude": ["Bash(gh api -X PUT repos/*/contents/.github/workflows/*)"],
             "contextual": ["git push origin HEAD:refs/heads/<feature> with workflow changes"]},
        ]
        self.write_policy()

    def write_policy(self):
        (self.core / POLICY).write_text(json.dumps({"version": 1, "operations": self.rows}))

    def run_generator(self, mode):
        return subprocess.run([sys.executable, "-B", str(self.core / RENDERER), mode],
                              cwd=self.root, capture_output=True, text=True)

    def generate(self):
        result = self.run_generator("--write")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_claude_decisions_merge_settings(self):
        self.generate()
        for path in [self.root / CLAUDE, self.core / "bindings" / CLAUDE]:
            with self.subTest(path=path):
                self.assertEqual(json.loads(path.read_text()), {
                    "env": {"OTHER": "keep"},
                    "hooks": {"PreToolUse": [{"matcher": "Bash"}]},
                    "permissions": {
                        "allow": ["Bash(gh pr view *)"],
                        "defaultMode": "default",
                        "ask": wrapped("harness/issue-triage take *")
                               + wrapped("gh api -X PUT repos/*/contents/.github/workflows/*"),
                        "deny": wrapped("gh issue create -R upstream/example *")
                                + wrapped("gh variable set *"),
                    },
                })

    def test_codex_decisions_use_literal_argument_prefixes(self):
        self.generate()
        for path in [self.root / CODEX, self.core / "bindings" / CODEX]:
            with self.subTest(path=path):
                actual = [(rule["pattern"], rule["decision"]) for rule in codex_rules(path)]
                self.assertEqual(actual, [
                    (["harness/issue-triage", "take"], "prompt"),
                    ([WRAPPERS, BOTS, "--", "harness/issue-triage", "take"], "prompt"),
                    (["gh", "issue", "create", "-R", "upstream/example"], "forbidden"),
                    ([WRAPPERS, BOTS, "--", "gh", "issue", "create", "-R", "upstream/example"], "forbidden"),
                    (["gh", "variable", "set"], "forbidden"),
                    ([WRAPPERS, BOTS, "--", "gh", "variable", "set"], "forbidden"),
                ])

    def test_forms_the_guard_decides_are_not_rendered(self):
        self.generate()
        before = [path.read_text() for path in (self.root / CLAUDE, self.root / CODEX)]
        self.rows.append({"id": "closure", "operation": "Close an item of someone else", "decision": "ask",
                          "guard": ["Bash(gh issue close *)"]})
        self.write_policy()
        self.generate()
        self.assertEqual([path.read_text() for path in (self.root / CLAUDE, self.root / CODEX)], before)
        for decision, forms in (("allow", ["Bash(gh issue close *)"]), ("ask", ["gh issue close *"])):
            with self.subTest(decision=decision, forms=forms):
                self.rows[-1].update(decision=decision, guard=forms)
                self.write_policy()
                self.assertEqual(self.run_generator("--write").returncode, 1)

    def test_owner_mode_of_the_wrapper_is_not_rendered(self):
        self.generate()
        for path in [self.root / CLAUDE, self.root / CODEX]:
            with self.subTest(path=path):
                self.assertNotIn("owner", path.read_text())

    def test_placeholder_arguments_render_as_typed(self):
        self.rows.append({"id": "variable_api", "operation": "Change a variable by REST", "decision": "deny",
                          "prefixes": [["gh", "api", "-X", "POST", "repos/{owner}/{repo}/actions/variables"]]})
        self.write_policy()
        self.generate()
        deny = json.loads((self.root / CLAUDE).read_text())["permissions"]["deny"]
        self.assertIn("Bash(gh api -X POST repos/{owner}/{repo}/actions/variables *)", deny)

    def test_a_prefix_argument_that_is_not_a_plain_word_is_refused(self):
        for argument in ("two words", "'quoted'", "a*b", "$HOME"):
            with self.subTest(argument=argument):
                self.rows[1]["prefixes"] = [["harness/issue-triage", argument]]
                self.write_policy()
                result = self.run_generator("--write")
                self.assertEqual(result.returncode, 1)
                self.assertIn("plain literal arguments", result.stderr)

    def test_check_detects_each_rendered_file_and_does_not_change_it(self):
        self.generate()
        for base in [self.root, self.core / "bindings"]:
            for binding in [CLAUDE, CODEX]:
                with self.subTest(base=base, binding=binding):
                    path = base / binding
                    original = path.read_bytes()
                    if binding == CLAUDE:
                        altered = json.loads(original)
                        altered["permissions"]["ask"].pop()
                        changed = json.dumps(altered).encode()
                    else:
                        changed = original + b"# drift\n"
                    path.write_bytes(changed)
                    result = self.run_generator("--check")
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(str(path.relative_to(self.root)), result.stderr)
                    self.assertEqual(path.read_bytes(), changed)
                    path.write_bytes(original)
        self.assertEqual(self.run_generator("--check").returncode, 0)

    def test_removing_a_row_removes_its_rules_on_regeneration(self):
        self.generate()
        self.rows.pop(1)
        self.write_policy()
        self.assertEqual(self.run_generator("--check").returncode, 1)
        self.generate()
        self.assertNotIn("issue-triage", (self.root / CLAUDE).read_text())
        self.assertNotIn("issue-triage", (self.root / CODEX).read_text())

    def test_invalid_policy_does_not_write_any_binding(self):
        original = (self.root / CLAUDE).read_bytes()
        self.rows[0]["decision"] = "maybe"
        self.write_policy()
        result = self.run_generator("--write")
        self.assertEqual(result.returncode, 1)
        self.assertIn("feature", result.stderr)
        self.assertEqual((self.root / CLAUDE).read_bytes(), original)
        self.assertFalse((self.root / CODEX).exists())

    def test_symlinked_binding_is_refused_before_any_write(self):
        path = self.root / CLAUDE
        original = path.read_bytes()
        path.unlink()
        path.symlink_to(self.core / "bindings" / CLAUDE)
        result = self.run_generator("--write")
        self.assertEqual(result.returncode, 1)
        self.assertIn(CLAUDE, result.stderr)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.root / CODEX).exists())


class InitialPolicyTest(unittest.TestCase):
    def test_every_initial_operation_has_its_decision_and_command_forms(self):
        rows = json.loads((ROOT / "harness" / POLICY).read_text())["operations"]
        self.assertEqual({row["id"]: row["decision"] for row in rows}, {
            "feature_branch": "allow", "draft_pr": "allow", "pr_discussion": "allow",
            "workflow_file": "ask", "close_or_delete": "ask", "triage_take_or_migrate": "ask",
            "merge_or_ready": "deny", "push_main": "deny", "force_push": "deny",
            "delete_remote_branch": "deny", "release_tag": "ask", "publish_release": "ask",
            "upstream_post": "pa", "repository_administration": "deny", "actions_secrets": "deny",
            "actions_variables": "deny",
        })
        for row in rows:
            with self.subTest(operation=row["id"]):
                self.assertTrue(any(row.get(key) for key in ("prefixes", "claude", "contextual")))

    def test_the_coverage_table_names_every_row_with_unrendered_forms(self):
        # Issue #332: every form that no Codex rule expresses (a `claude` pattern or a
        # `contextual` form) has a recorded carrier in github-policy.md.
        text = (ROOT / "harness" / "github-policy.md").read_text()
        section = text.split("## What carries each form", 1)[1]
        rows = json.loads((ROOT / "harness" / POLICY).read_text())["operations"]
        for row in rows:
            if row["decision"] != "allow" and (row.get("claude") or row.get("contextual")):
                with self.subTest(operation=row["id"]):
                    self.assertIn(f"`{row['id']}`", section)


if __name__ == "__main__":
    unittest.main()
