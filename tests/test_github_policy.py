"""Offline acceptance tests of the GitHub policy and its committed client bindings."""

import ast
import fnmatch
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from repo_fixtures import agent_identity, copy_core


ROOT = Path(__file__).resolve().parent.parent
RENDERER = "lib/github_policy.py"
POLICY = "github-policy.json"
CLAUDE = ".claude/settings.json"
CODEX = ".codex/rules/github.rules"
CODEX_CONFIG = ".codex/config.toml"
CODEX_TEMPLATE = "templates/codex-config.toml"
IDENTITY = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
            for key, value in zip(("NAME", "EMAIL"), agent_identity())}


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
        shutil.copy2(ROOT / "harness/agent-identity", self.core / "agent-identity")
        for path in (self.root / CODEX_CONFIG, self.core / CODEX_TEMPLATE):
            path.parent.mkdir(parents=True)
            shutil.copy2(ROOT / "harness" / CODEX_TEMPLATE, path)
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
                    "env": {"OTHER": "keep", **IDENTITY},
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

    def edit_permissions(self, path, **changes):
        settings = json.loads(path.read_text())
        settings["permissions"].update(changes)
        path.write_text(json.dumps(settings))

    def test_each_identity_variable_that_is_missing_or_changed_fails_the_check(self):
        self.generate()
        for path in (self.root / CLAUDE, self.core / "bindings" / CLAUDE):
            original = path.read_bytes()
            for name in IDENTITY:
                for value in (None, "Claude"):
                    with self.subTest(path=path, name=name, value=value):
                        settings = json.loads(original)
                        settings["env"].pop(name)
                        if value:
                            settings["env"][name] = value
                        path.write_text(json.dumps(settings))
                        result = self.run_generator("--check")
                        self.assertEqual(result.returncode, 1)
                        self.assertIn(f"env.{name}", result.stderr)
            path.write_bytes(original)

    def test_the_codex_settings_must_carry_the_identity_and_are_never_written(self):
        self.generate()
        config = self.root / CODEX_CONFIG
        original = config.read_text()
        line = f'GIT_AUTHOR_EMAIL = "{IDENTITY["GIT_AUTHOR_EMAIL"]}"'
        elsewhere = original.replace(line, "") + f"\n[other]\n{line}\n"
        for changed in (original.replace(line, ""), original.replace(line, "# " + line), elsewhere, None):
            with self.subTest(changed=changed):
                config.unlink() if changed is None else config.write_text(changed)
                for mode in ("--check", "--write"):
                    result = self.run_generator(mode)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f"{CODEX_CONFIG}: agent identity drift", result.stderr)
                self.assertEqual(config.read_text() if config.exists() else None, changed)
        # A consumer's sync runs the check and cannot edit its TOML, so there it only warns.
        self.core.rename(self.root / ".harness")
        self.core = self.root / ".harness"
        result = self.run_generator("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("agent identity drift", result.stderr)

    def test_an_identity_that_could_break_a_client_file_is_refused(self):
        for text in ("", "[user]\nname=a\n", "[user]\nname=a b\nemail=c\n", "[user]\nname=a\nemail=<c>\n", "[user\n"):
            with self.subTest(text=text):
                (self.core / "agent-identity").write_text(text)
                result = self.run_generator("--write")
                self.assertEqual(result.returncode, 1)
                self.assertIn("agent-identity", result.stderr)

    def test_repository_entries_stay_beside_the_generated_ones(self):
        """Issue #342: the active file may hold the repository's own rules; the template may not."""
        self.generate()
        active = self.root / CLAUDE
        permissions = json.loads(active.read_text())["permissions"]
        self.edit_permissions(active, ask=["Bash(rm *)", *permissions["ask"]],
                              deny=[*permissions["deny"], "Read(./.env)", "Read(!sample.env)"])
        before = active.read_bytes()
        result = self.run_generator("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.generate()
        self.assertEqual(active.read_bytes(), before, "nothing to render, nothing rewritten")
        self.rows.pop(1)
        self.write_policy()
        self.generate()
        merged = json.loads(active.read_text())["permissions"]
        self.assertEqual(merged["ask"][0], "Bash(rm *)")
        self.assertNotIn("Bash(harness/issue-triage take *)", merged["ask"])
        self.assertEqual(merged["deny"][-2:], ["Read(./.env)", "Read(!sample.env)"])

        template = self.core / "bindings" / CLAUDE
        self.edit_permissions(template, ask=[*json.loads(template.read_text())["permissions"]["ask"], "Bash(rm *)"])
        result = self.run_generator("--check")
        self.assertEqual(result.returncode, 1, "every consumer would receive a rule the policy does not render")
        self.assertIn(f"harness/bindings/{CLAUDE}", result.stderr)

    def test_an_entry_that_could_void_a_rendered_rule_is_refused(self):
        """Issue #342: a negated pattern can carve calls out of the rules before it, and a value that
        is not a list of strings can make Claude Code reject the whole file, refusals included."""
        self.generate()
        active = self.root / CLAUDE
        original = active.read_bytes()
        for key in ("ask", "deny"):
            rules = json.loads(original)["permissions"][key]
            for value in ([*rules, "Bash(!gh variable set FOO)"], [*rules, "Bash( !gh *)"], [*rules, 1],
                          "Bash(rm *)", {"Bash(rm *)": True}):
                with self.subTest(key=key, value=value):
                    self.edit_permissions(active, **{key: value})
                    changed = active.read_bytes()
                    for mode in ("--check", "--write"):
                        result = self.run_generator(mode)
                        self.assertEqual(result.returncode, 1)
                        self.assertIn(f"{CLAUDE}: permissions.{key}", result.stderr)
                        self.assertEqual(active.read_bytes(), changed)
                    active.write_bytes(original)

    @unittest.skipIf(os.geteuid() == 0, "root ignores the read-only mode")
    def test_a_write_that_cannot_reach_the_active_file_leaves_the_template(self):
        """The template on disk is the record of the previous rendering: were it written first, a
        refused write of the active file (the agent sandbox) would leave retired entries there for good."""
        self.generate()
        template = self.core / "bindings" / CLAUDE
        before = template.read_bytes()
        self.rows.pop(1)
        self.write_policy()
        active = self.root / CLAUDE
        active.chmod(0o444)
        self.addCleanup(active.chmod, 0o644)
        self.assertEqual(self.run_generator("--write").returncode, 1)
        self.assertEqual(template.read_bytes(), before)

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


def claude_decision(permissions, command):
    """Claude Code's documented order (code.claude.com/docs/en/permissions, read 2026-12-22): deny,
    then ask, then allow; the first list with a matching rule decides, however specific the others."""
    for key in ("deny", "ask", "allow"):
        for rule in permissions.get(key, []):
            pattern = rule[len("Bash("):-1] if rule.startswith("Bash(") else None
            if pattern and (fnmatch.fnmatchcase(command, pattern.replace("[", "[[]"))
                            or (pattern.endswith(" *") and command == pattern[:-2])):
                return key
    return None


class RenderedRefusalTest(unittest.TestCase):
    """Issue #342: each refusal the real policy renders holds beside any repository entry."""

    def setUp(self):
        fixture = tempfile.TemporaryDirectory(prefix="github-policy-core.")
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name).resolve()
        copy_core(self.root)
        self.core = self.root / "harness"
        spec = importlib.util.spec_from_file_location("fixture_renderer", self.core / RENDERER)
        self.renderer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.renderer)
        self.rendered = self.renderer.client_rules(self.renderer.policy_rows(self.core / POLICY))
        self.identity = self.renderer.identity_env(self.core / "agent-identity")
        self.active = self.root / CLAUDE

    def drift(self, permissions):
        """The bindings `--check` reports when the active file holds `permissions`."""
        self.active.write_text(json.dumps({"env": self.identity, "permissions": permissions}))
        return {path.relative_to(self.root).as_posix(): detail
                for path, (_, detail) in self.renderer.changes_to_bindings(self.core, *self.rendered, self.identity).items()}

    def test_each_rendered_rule_holds_beside_repository_entries_and_its_loss_fails_the_check(self):
        claude = self.rendered[0]
        self.assertTrue(claude["deny"] and claude["ask"])
        for key, weaker in (("deny", ("ask", "allow")), ("ask", ("allow",))):
            for rule in claude[key]:
                with self.subTest(key=key, rule=rule):
                    beside = {name: list(claude.get(name, [])) for name in ("ask", "deny", "allow")}
                    for name in weaker:
                        beside[name] = [rule, "Bash(*)", *beside[name]]
                    self.assertEqual(self.drift(beside), {}, "repository entries are not drift")
                    command = rule[len("Bash("):-1].replace("*", "x")
                    self.assertIn(claude_decision(beside, command), ("deny", key))
                    lost = {**beside, key: [entry for entry in beside[key] if entry != rule]}
                    self.assertIn(rule, self.drift(lost).get(CLAUDE, ""), "the check names the lost rule")


class CodexNetworkTest(unittest.TestCase):
    def test_the_codex_settings_open_github_only_and_only_behind_the_proxy(self):
        text = (ROOT / CODEX_CONFIG).read_text()
        self.assertEqual(text, (ROOT / "harness" / CODEX_TEMPLATE).read_text())
        settings = [line for line in text.splitlines() if line and not line.startswith("#")]
        domains = settings[settings.index("[permissions.harness.network.domains]") + 1:]
        self.assertEqual(domains[:domains.index("[shell_environment_policy.set]")],
                         ['"github.com" = "allow"', '"api.github.com" = "allow"'])
        for pattern in ("**/.env", "**/.env.*", "**/*.pem", "**/*.key", "**/*.tfstate", "**/*.tfstate.*"):
            self.assertIn(f'"{pattern}" = "deny"', settings)
        self.assertIn("network_proxy = true", settings)  # without it `enabled` opens every host
        self.assertFalse([line for line in settings if line.startswith("sandbox_mode")])


class InitialPolicyTest(unittest.TestCase):
    def test_every_initial_operation_has_its_decision_and_command_forms(self):
        rows = json.loads((ROOT / "harness" / POLICY).read_text())["operations"]
        self.assertEqual({row["id"]: row["decision"] for row in rows}, {
            "feature_branch": "allow", "draft_pr": "allow", "pr_discussion": "allow",
            "workflow_file": "ask", "close_or_delete": "ask", "triage_take_or_migrate": "ask",
            "merge_or_ready": "deny", "push_main": "deny", "force_push": "deny",
            "delete_remote_branch": "deny", "release_tag": "ask", "publish_release": "ask",
            "move_stable": "ask", "change_release_tag": "deny",
            "start_release_write": "deny",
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
