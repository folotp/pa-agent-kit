"""Tests of `./dev sync` (tools/sync/sync.py) and of the drift check of `./dev check`.

The sync runs against a disposable workshop (a git repository holding a copy of the core and of the
script, so that its revisions are under the test's control) and a disposable consumer. The drift
tests run the real dispatcher of the synced consumer and need mise and the pinned tools, like
tests/test_dev.py. Nothing touches this repository.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from gh_stub import SIGNED_IN, write_gh

from repo_fixtures import agent_identity
from unittest import mock

from test_dev import clean_env, run_dev

ROOT = Path(__file__).resolve().parent.parent
GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=GIT_ENV, check=True).stdout


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sync-test."))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.workshop = self.tmp / "workshop"
        shutil.copytree(ROOT / "harness", self.workshop / "harness", ignore=shutil.ignore_patterns("__pycache__"))
        # A tracked file under harness/ that core.files does not name must never reach a consumer.
        (self.workshop / "harness" / "scripts").mkdir()
        (self.workshop / "harness" / "scripts" / "unlisted.py").write_text("print('not core')\n")
        (self.workshop / "tools" / "sync").mkdir(parents=True)
        shutil.copy2(ROOT / "tools" / "sync" / "sync.py", self.workshop / "tools" / "sync" / "sync.py")
        git(self.workshop, "init", "-q", "-b", "main")
        git(self.workshop, "add", "-A")
        git(self.workshop, "commit", "-q", "-m", "core")
        git(self.workshop, "tag", "harness-v0.1")
        self.consumer = self.tmp / "consumer"
        self.consumer.mkdir()
        git(self.consumer, "init", "-q", "-b", "main")
        (self.consumer / "README.md").write_text("consumer\n")
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-q", "-m", "init")

    def sync(self, *extra, target=None, rev="harness-v0.1", env=GIT_ENV):
        return subprocess.run(
            ["python3", "-B", str(self.workshop / "tools" / "sync" / "sync.py"), rev, str(target or self.consumer), *extra],
            capture_output=True, text=True, env=env,
        )

    def test_copies_the_core_verbatim_with_checksums_in_one_commit(self):
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git(self.consumer, "branch", "--show-current").strip(), "harness-sync/harness-v0.1")
        self.assertEqual(git(self.consumer, "rev-list", "--count", "main..HEAD").strip(), "1")
        # The consumer's new pre-push hook refuses any other identity (harness ADR 0007).
        agent = "{} <{}>".format(*agent_identity())
        self.assertEqual(git(self.consumer, "log", "-1", "--format=%an <%ae>|%cn <%ce>").strip(), f"{agent}|{agent}")
        for name in ("dev", "conf.awk", "gate", "guard", "agent-guard", "core.files", "agent-identity",
                     "bindings/.claude/settings.json", "templates/AGENTS.shared.md", "lib/operator_docs.py",
                     "model-selection.md", "model-selection-evidence.md",
                     "model-selection/choose-a-model-for-codex.md",
                     "model-selection/choose-a-model-for-claude-code.md",
                     "model-selection/choose-a-model-for-antigravity.md",
                     "model-selection/plan-sessions-across-ai-clients.md"):
            self.assertEqual((self.consumer / ".harness" / name).read_bytes(), (ROOT / "harness" / name).read_bytes(), name)
        self.assertTrue(os.access(self.consumer / ".harness" / "dev", os.X_OK))
        self.assertFalse((self.consumer / ".harness" / "scripts").exists(), "a file core.files does not name is not core")
        lines = (self.consumer / ".harness" / "CHECKSUMS").read_text().splitlines()
        self.assertIn(f"755 {hashlib.sha256((ROOT / 'harness' / 'guard').read_bytes()).hexdigest()} guard", lines)
        self.assertIn(f"755 {hashlib.sha256((ROOT / 'harness' / 'agent-guard').read_bytes()).hexdigest()} agent-guard", lines)
        self.assertIn(f"644 {hashlib.sha256((ROOT / 'harness' / 'conf.awk').read_bytes()).hexdigest()} conf.awk", lines)
        self.assertTrue(any(line.startswith("644 ") and line.endswith(" VERSION") for line in lines))
        self.assertTrue(any(line.endswith(" githooks/pre-push") and line.startswith("755 ") for line in lines))
        self.assertIn("commit ", (self.consumer / ".harness" / "VERSION").read_text())

    def test_upstream_reader_bindings_skill_and_dispatcher_are_installed_together(self):
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        binding = ".codex/rules/github-read.rules"
        self.assertEqual((self.consumer / binding).read_bytes(),
                         (ROOT / "harness/reader-bindings" / binding).read_bytes())
        claude_settings = json.loads((self.consumer / ".claude/settings.json").read_text())
        self.assertIn("Bash(./.harness/github-read *)", claude_settings["permissions"]["allow"])
        skill = self.consumer / ".agents/skills/dev-file-upstream/SKILL.md"
        self.assertTrue(skill.is_file())
        config = subprocess.run([str(self.consumer / ".harness/commands"), "list"],
                                cwd=self.consumer, capture_output=True, text=True)
        self.assertEqual(config.returncode, 0, config.stderr)
        self.assertIn("/dev-file-upstream", config.stdout)
        self.assertTrue(os.access(self.consumer / ".harness/github-read", os.X_OK))
        self.assertTrue(os.access(self.consumer / ".harness/upstream-draft", os.X_OK))
        self.assertIn("github-read", (self.consumer / "AGENTS.md").read_text())

    def test_sync_carries_policy_and_installs_both_client_bindings(self):
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("github-policy.json", "lib/github_policy.py", "github-policy.md"):
            self.assertEqual((self.consumer / ".harness" / name).read_bytes(),
                             (ROOT / "harness" / name).read_bytes())
        for name in (".claude/settings.json", ".codex/rules/github.rules"):
            for installed in (self.consumer / name, self.consumer / ".harness/bindings" / name):
                self.assertEqual(installed.read_bytes(), (ROOT / "harness/bindings" / name).read_bytes())
        verified = subprocess.run(
            ["python3", "-B", str(self.consumer / ".harness/lib/github_policy.py"), "--check"],
            cwd=self.consumer, capture_output=True, text=True,
        )
        self.assertEqual(verified.returncode, 0, verified.stderr)

    def assert_policy_check(self, code):
        result = subprocess.run(["python3", "-B", str(self.consumer / ".harness/lib/github_policy.py"), "--check"],
                                cwd=self.consumer, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr)

    def test_sync_keeps_repository_ask_and_deny_entries_across_core_changes(self):
        """Issue #342: a repository with its own rules adopts the policy beside them, and keeps them when
        a later core retires and adds rendered rules."""
        dest = ".claude/settings.json"
        own = {"env": {"TEST": "keep"},
               "permissions": {"allow": ["Bash(gh pr view *)"], "ask": ["Bash(rm *)"], "deny": ["Read(./.env)"]}}
        first = self.keep_binding(dest, json.dumps(own))
        self.assertEqual(first.returncode, 0, first.stderr)
        core = json.loads(self.binding(dest))["permissions"]
        settings = json.loads((self.consumer / dest).read_text())
        identity = json.loads(self.binding(dest))["env"]
        self.assertEqual(settings["env"], {**own["env"], **identity})
        self.assertIn("Bash(gh pr view *)", settings["permissions"]["allow"])
        self.assertEqual(settings["permissions"]["ask"], ["Bash(rm *)", *core["ask"]])
        self.assertEqual(settings["permissions"]["deny"], ["Read(./.env)", *core["deny"]])
        # The repository adds a rule in the middle of the generated ones.
        settings["permissions"]["ask"].insert(3, "Bash(sudo *)")
        (self.consumer / dest).write_text(json.dumps(settings))
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-qm", "custom ask rule")
        self.assert_policy_check(0)

        policy = self.workshop / "harness/github-policy.json"
        rows = json.loads(policy.read_text())
        rows["operations"] = [row for row in rows["operations"] if row["id"] != "triage_take_or_migrate"]
        rows["operations"].append({"id": "fixture_refusal", "operation": "Archive a repository",
                                   "decision": "deny", "prefixes": [["gh", "repo", "archive"]]})
        policy.write_text(json.dumps(rows))
        config = self.workshop / ".codex/config.toml"  # the renderer checks the workshop's own settings too
        config.parent.mkdir(exist_ok=True)
        shutil.copyfile(self.workshop / "harness/templates/codex-config.toml", config)
        rendered = subprocess.run(["python3", "-B", str(self.workshop / "harness/lib/github_policy.py"), "--write"],
                                  capture_output=True, text=True)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        git(self.workshop, "commit", "-qam", "fixture policy change")
        newer = json.loads(self.binding(dest))["permissions"]
        retired = set(core["ask"]) - set(newer["ask"])
        self.assertTrue(retired)
        self.assertIn("Bash(gh repo archive *)", set(newer["deny"]) - set(core["deny"]))

        following = self.sync("--keep-root", dest, rev="main")
        self.assertEqual(following.returncode, 0, following.stderr)
        merged = json.loads((self.consumer / dest).read_text())
        self.assertEqual(sorted(merged["permissions"]["ask"]), sorted(["Bash(rm *)", "Bash(sudo *)", *newer["ask"]]))
        self.assertLess(merged["permissions"]["ask"].index("Bash(sudo *)"), 4, "kept in place")
        self.assertEqual(sorted(merged["permissions"]["deny"]), sorted(["Read(./.env)", *newer["deny"]]))
        self.assertEqual(merged["permissions"]["deny"][0], "Read(./.env)", "kept in place")
        self.assertEqual(merged["env"], {**own["env"], **identity})
        for rule in retired:
            self.assertIn(f"`{rule}`", following.stdout, "the report names each entry it removed")
        self.assert_policy_check(0)

    def test_sync_restores_a_rendered_refusal_the_repository_removed_or_moved_to_ask(self):
        """Issue #342: a repository `ask` in place of a rendered `deny` never survives as the only rule."""
        dest = ".claude/settings.json"
        first = self.keep_binding(dest, "{}")
        self.assertEqual(first.returncode, 0, first.stderr)
        settings = json.loads((self.consumer / dest).read_text())
        moved = settings["permissions"]["deny"].pop(0)
        settings["permissions"]["ask"].append(moved)
        (self.consumer / dest).write_text(json.dumps(settings))
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-qm", "move a refusal to ask")
        self.assert_policy_check(1)
        git(self.workshop, "commit", "-q", "--allow-empty", "-m", "next core")
        result = self.sync("--keep-root", dest, rev="main")
        self.assertEqual(result.returncode, 0, result.stderr)
        permissions = json.loads((self.consumer / dest).read_text())["permissions"]
        self.assertIn(moved, permissions["deny"])
        self.assertIn(moved, permissions["ask"], "the repository's entry stays; the deny decides first")
        self.assert_policy_check(0)

    def test_a_merge_the_sync_cannot_do_reports_the_retired_entries(self):
        """Issue #342 review: `.harness/` moves to the new template even when the kept file cannot be
        merged, so the report is the last place that tells a retired entry from the repository's."""
        dest = ".claude/settings.json"
        stored = json.loads(self.binding(dest))
        stored["permissions"]["deny"].append("Bash(gh retired *)")
        path = self.consumer / ".harness/bindings" / dest
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(stored))
        own = {"disableAllHooks": True, "env": stored["env"],
               "permissions": {"deny": ["Read(./.env)", "Bash(gh retired *)"]}}
        result = self.keep_binding(dest, json.dumps(own))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((self.consumer / dest).read_text()), own)
        self.assertIn(f"- `{dest}`: core-owned keys NOT merged", result.stdout)
        self.assertIn("remove the previous core's: from `permissions.deny` `Bash(gh retired *)`\n", result.stdout)

    def test_an_ask_or_deny_that_is_not_a_list_of_rules_is_refused_before_writing(self):
        dest = ".claude/settings.json"
        for value in ("Bash(rm *)", {"Bash(rm *)": True}, [["Bash(rm *)"]]):
            with self.subTest(value=value):
                own = {"permissions": {"ask": value}}
                refused = self.keep_binding(dest, json.dumps(own))
                self.assert_refused_before_writing(refused, git(self.consumer, "rev-parse", "HEAD"))
                self.assertIn(f"{dest}: permissions.ask must be a list of rule strings", refused.stderr)
                self.assertEqual(json.loads((self.consumer / dest).read_text()), own)

    def test_a_replaced_key_still_refuses_repository_values(self):
        """The `replace` mode stays for keys the core owns whole: a repository value is never dropped."""
        path = self.workshop / "harness/binding-ownership.json"
        path.write_text(json.dumps({"version": 1, "bindings": {".claude/settings.json": {
            "owned": [{"key": ["permissions", "ask"], "mode": "replace"}]}}}))
        git(self.workshop, "commit", "-qam", "fixture replaced key")
        dest = ".claude/settings.json"
        refused = self.keep_binding(dest, json.dumps({"permissions": {"ask": ["Bash(rm *)"]}}), rev="main")
        self.assert_refused_before_writing(refused, git(self.consumer, "rev-parse", "HEAD"))
        self.assertIn(f"{dest}: permissions.ask holds repository rules, and the core now owns that key",
                      refused.stderr)

    def test_the_ownership_declaration_matches_what_the_policy_renders(self):
        """Issues #334, #342: sync merges the rendered entries of exactly the Claude keys the renderer
        checks, by the same merge, and refuses to keep the Codex rules file it writes whole; the two
        statements cannot drift apart."""
        spec = importlib.util.spec_from_file_location("policy_renderer", ROOT / "harness/lib/github_policy.py")
        renderer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(renderer)
        declared = json.loads((ROOT / "harness/binding-ownership.json").read_text())["bindings"]
        claude = declared[renderer.CLAUDE.as_posix()]["owned"]
        self.assertEqual([entry["key"] for entry in claude if entry["mode"] == "entries"],
                         [["permissions", key] for key in renderer.CLAUDE_KEYS])
        spec = importlib.util.spec_from_file_location("sync_script", ROOT / "tools/sync/sync.py")
        sync = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sync)
        for current, previous, incoming in (
                ([], [], ["a", "b"]), (["own"], [], ["a"]), (["a", "own", "b"], ["a", "b"], ["b", "c"]),
                (["own", "a"], ["a"], []), ([["odd"], "a"], [], ["b"]), (["b", "a"], ["a", "b"], ["a", "b"])):
            with self.subTest(current=current, previous=previous, incoming=incoming):
                self.assertEqual(sync.merge_entries(current, previous, incoming),
                                 renderer.merge_entries(current, previous, incoming))
        identity = renderer.identity_env(ROOT / "harness" / renderer.IDENTITY)
        self.assertCountEqual([entry["key"] for entry in claude if entry["mode"] == "replace"],
                              [["env", name] for name in (*identity, "GH_TELEMETRY")])
        self.assertIn("generated", declared[renderer.CODEX.as_posix()])
        self.assertIn("binding-ownership.json", (ROOT / "harness/core.files").read_text().split())

    def test_a_malformed_ownership_declaration_refuses_before_writing(self):
        path = self.workshop / "harness/binding-ownership.json"
        for text in ('{"version": 2, "bindings": {}}', '{"version": 1, "bindings": {"dev": {}}}',
                     '{"version": 1, "bindings": {".claude/settings.json": {"owned": [{"key": ["a"], "mode": "merge"}]}}}'):
            with self.subTest(text=text):
                path.write_text(text)
                git(self.workshop, "commit", "-qam", "fixture declaration")
                head = git(self.consumer, "rev-parse", "HEAD")
                refused = self.sync(rev="main")
                self.assert_refused_before_writing(refused, head)
                self.assertIn("binding-ownership.json", refused.stderr)

    def test_a_core_with_the_policy_and_no_ownership_declaration_is_refused(self):
        """Issue #334 review: the untagged commits between the policy and the declaration would leave
        the policy's keys and generated rules unowned, so sync refuses them before writing."""
        manifest = self.workshop / "harness/core.files"
        manifest.write_text(manifest.read_text().replace("binding-ownership.json\n", ""))
        git(self.workshop, "rm", "-q", "harness/binding-ownership.json")
        git(self.workshop, "commit", "-qam", "fixture policy without the declaration")
        head = git(self.consumer, "rev-parse", "HEAD")
        refused = self.sync(rev="main")
        self.assert_refused_before_writing(refused, head)
        self.assertIn("has the GitHub policy but no binding-ownership.json", refused.stderr)

    def assert_refused_before_writing(self, result, head):
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(git(self.consumer, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.consumer, "status", "--porcelain"), "")
        self.assertEqual(git(self.consumer, "branch", "--list", "harness-sync/*"), "")

    def test_a_kept_generated_binding_is_refused_before_writing(self):
        """Issue #334: the core generates `.codex/rules/github.rules` whole, so it cannot be kept."""
        dest = ".codex/rules/github.rules"
        refused = self.keep_binding(dest, "# repository rule\n")
        self.assert_refused_before_writing(refused, git(self.consumer, "rev-parse", "HEAD"))
        self.assertIn(f"{dest} is generated by the core", refused.stderr)
        self.assertIn("move repository rules to another .rules file", refused.stderr)

    def test_a_core_older_than_the_policy_still_gets_the_reader_entries_appended(self):
        """Issue #334: a core without the policy (every tag up to harness-v1.7) merges only the
        reader entries into a kept Claude settings file, as before."""
        binding = self.workshop / "harness/bindings/.claude/settings.json"
        older = json.loads(binding.read_text())
        for key in ("ask", "deny"):
            del older["permissions"][key]
        older["permissions"]["allow"] = ["Bash(./.harness/github-read *)"]
        older.get("env", {}).pop("GH_TELEMETRY", None)
        binding.write_text(json.dumps(older, indent=2) + "\n")
        manifest = self.workshop / "harness/core.files"
        manifest.write_text("".join(line for line in manifest.read_text().splitlines(keepends=True)
                                    if line.strip() not in ("github-policy.json", "binding-ownership.json")))
        git(self.workshop, "rm", "-q", "--ignore-unmatch", "harness/github-policy.json",
            "harness/bindings/.codex/rules/github.rules", "harness/binding-ownership.json")
        git(self.workshop, "commit", "-qam", "fixture core without the policy")
        dest = ".claude/settings.json"
        own = {"permissions": {"allow": ["Bash(ls *)"], "ask": ["Bash(rm *)"]}}
        result = self.keep_binding(dest, json.dumps(own) + "\n", rev="main")
        self.assertEqual(result.returncode, 0, result.stderr)
        settings = json.loads((self.consumer / dest).read_text())
        self.assertEqual(settings["permissions"]["allow"], ["Bash(ls *)", "Bash(./.harness/github-read *)"])
        self.assertEqual(settings["permissions"]["ask"], ["Bash(rm *)"])
        self.assertEqual(settings["sandbox"], older["sandbox"])
        self.assertNotIn("deny", settings["permissions"])

    def test_first_local_sync_seeds_the_mise_workflow_from_the_selected_core(self):
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        workflow = self.consumer / ".github/workflows/mise-bump.yml"
        self.assertEqual(workflow.read_bytes(), (self.workshop / "harness/templates/mise-bump.yml").read_bytes())
        self.assertIn("The push of this branch needs PA's approval", result.stdout)

    def test_local_sync_preserves_an_existing_mise_workflow(self):
        workflow = self.consumer / ".github/workflows/mise-bump.yaml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("name: Our mise bump\n")
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-qm", "consumer workflow")
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(workflow.read_text(), "name: Our mise bump\n")
        self.assertFalse(workflow.with_suffix(".yml").exists())

    def test_bot_sync_reports_the_workflow_without_adding_it(self):
        dev = self.workshop / "harness/templates/dev"
        dev.write_text('#!/bin/sh\ntest "${GH_CONFIG_DIR:-}" = /var/empty && test -z "${GH_TOKEN:-}" && test -z "${GITHUB_TOKEN:-}"\n')
        git(self.workshop, "commit", "-qam", "fixture consumer gate")
        remote = self.tmp / "origin.git"
        git(self.tmp, "init", "-q", "--bare", str(remote))
        git(self.consumer, "remote", "add", "origin", str(remote))
        write_gh(self.tmp, SIGNED_IN + "[ \"$1 $2 $3\" = 'api -X POST' ]\n")
        env = {**GIT_ENV, "PATH": str(self.tmp) + os.pathsep + os.environ["PATH"]}
        refused = self.sync("--pr", rev="HEAD", env={**env, "GH_LOGIN": "someone"})
        self.assertEqual(refused.returncode, 1)
        self.assertIn("gh acts as someone, and only the agent account folotp-agent opens a sync PR", refused.stderr)
        result = self.sync("--pr", rev="HEAD", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        workflow = self.consumer / ".github/workflows/mise-bump.yml"
        self.assertFalse(workflow.exists())
        # The launcher of a core before GA9 checked its App login itself; without its marks the login is refused.
        old = {**env, "GH_LOGIN": "someone", "HARNESS_BOT_LOGIN": "someone-claude[bot]"}
        self.assertIn("gh acts as someone", self.sync("--pr", rev="HEAD", env=old).stderr)
        launched = self.sync("--pr", rev="HEAD", env={**old, "HARNESS_SYNC_LAUNCHER": "1"})
        self.assertNotIn("gh acts as someone", launched.stderr)
        self.assertIn("`" + ".github/workflows/mise-bump.yml" + "` is absent", result.stdout)
        self.assertEqual(git(self.consumer, "rev-parse", "HEAD"),
                         git(remote, "rev-parse", "refs/heads/harness-sync/HEAD"))

    def test_revision_without_starters_syncs_into_a_fresh_consumer(self):
        templates = ("AGENTS.md", "dependabot.yml", "ci.yml")
        git(self.workshop, "rm", *(f"harness/templates/{name}" for name in templates))
        git(self.workshop, "commit", "-qm", "fixture without starter templates")
        historical = git(self.workshop, "rev-parse", "HEAD").strip()
        git(self.workshop, "revert", "--no-edit", historical)

        result = self.sync(rev=historical)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git(self.consumer, "rev-list", "--count", "main..HEAD").strip(), "1")
        self.assertEqual(git(self.consumer, "status", "--porcelain"), "")
        self.assertTrue((self.consumer / ".harness/dev").is_file())
        for path in ("AGENTS.md", ".github/dependabot.yml"):
            self.assertFalse((self.consumer / path).exists())
        self.assertNotIn(".harness/templates/ci.yml", result.stdout)

    def test_files_are_read_by_the_resolved_commit(self):
        """Codex C6: after resolving <rev> once, no git call names it again, so a tag that moves
        during the run cannot give files that disagree with VERSION."""
        spec = importlib.util.spec_from_file_location("fixture_sync", self.workshop / "tools" / "sync" / "sync.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        calls, real_git = [], module.git
        module.git = lambda cwd, *args, **kw: calls.append(args) or real_git(cwd, *args, **kw)
        # In this process, so git takes its identity from os.environ (CI has no global one).
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.dict(os.environ, GIT_ENV):
            self.assertEqual(module.main(["harness-v0.1", str(self.consumer)]), 0)
        naming = [args for args in calls if any("harness-v0.1" in a for a in args)]
        self.assertTrue(naming and all(args[0] == "rev-parse" for args in naming[:1]), naming)
        self.assertEqual([a for a in naming if a[0] not in ("rev-parse", "switch", "commit")], [], naming)

    def test_recorded_keep_compares_both_old_templates(self):
        self.assertEqual(self.sync().returncode, 0)
        (self.consumer / "harness.toml").write_text('keep_root = ["CLAUDE.md", "dev"]\n')
        for name in ("CLAUDE.md", "dev"):
            with (self.consumer / name).open("a") as f:
                f.write("# consumer\n")
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-qm", "record root files")
        with (self.workshop / "harness/templates/dev").open("a") as f:
            f.write("# upstream\n")
        git(self.workshop, "commit", "-qam", "update dev template")
        git(self.workshop, "tag", "harness-v0.2")
        result = self.sync(rev="harness-v0.2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"`CLAUDE.md` DIFFERS[^\n]*core template unchanged")
        self.assertRegex(result.stdout, r"`dev` DIFFERS[^\n]*core template changed")

    def merge_sync_branch(self, rev="harness-v0.1"):
        git(self.consumer, "switch", "-q", "main")
        git(self.consumer, "merge", "-q", "--ff-only", f"harness-sync/{rev}")
        git(self.consumer, "branch", "-q", "-d", f"harness-sync/{rev}")

    def upstream_dev_change(self, tag="harness-v0.2"):
        with (self.workshop / "harness/templates/dev").open("a") as f:
            f.write("# upstream\n")
        git(self.workshop, "commit", "-qam", "update dev template")
        git(self.workshop, "tag", tag)
        return (self.workshop / "harness/templates/dev").read_bytes()

    def test_root_file_equal_to_the_previous_template_is_updated_without_keep(self):
        """Issue #126: equal to the previous core template, updated; changed by the repository, or
        with no previous template to compare, refused unless kept."""
        with self.subTest("equal"):
            self.assertEqual(self.sync().returncode, 0)
            self.merge_sync_branch()
            new = self.upstream_dev_change()
            result = self.sync(rev="harness-v0.2")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((self.consumer / "dev").read_bytes(), new)
            self.assertTrue(os.access(self.consumer / "dev", os.X_OK))
            self.assertIn("`dev` updated to the core template (it was the previous core's template, unchanged)", result.stdout)
            self.assertNotIn("DIFFERS", result.stdout)

        with self.subTest("equal but kept"):
            self.setUp()
            self.assertEqual(self.sync().returncode, 0)
            self.merge_sync_branch()
            old = (self.consumer / "dev").read_bytes()
            self.upstream_dev_change()
            result = self.sync("--keep-root", "dev", rev="harness-v0.2")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((self.consumer / "dev").read_bytes(), old)
            self.assertRegex(result.stdout, r"`dev` DIFFERS[^\n]*core template changed; the file is the previous core template")

        with self.subTest("changed"):
            self.setUp()
            self.assertEqual(self.sync().returncode, 0)
            self.merge_sync_branch()
            with (self.consumer / "dev").open("a") as f:
                f.write("# consumer\n")
            git(self.consumer, "commit", "-qam", "own dev")
            self.upstream_dev_change()
            result = self.sync(rev="harness-v0.2")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("dev: verify the core dispatcher", result.stderr)
            self.assertIn("(core template changed)", result.stderr)
            self.assertTrue((self.consumer / "dev").read_text().endswith("# consumer\n"))

        with self.subTest("root file absent"):
            self.setUp()
            self.assertEqual(self.sync().returncode, 0)
            self.merge_sync_branch()
            git(self.consumer, "rm", "-q", "dev")
            git(self.consumer, "commit", "-qm", "no dev")
            new = self.upstream_dev_change()
            result = self.sync(rev="harness-v0.2")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((self.consumer / "dev").read_bytes(), new)
            self.assertIn("`dev` installed (was absent)", result.stdout)

        with self.subTest("previous template absent"):
            self.setUp()
            # No previous core: a dev equal to the template of a later core is still not the
            # template of the core this repository was synced to, so nothing proves it unchanged.
            self.upstream_dev_change()
            dev = self.consumer / "dev"
            dev.write_bytes((ROOT / "harness/templates/dev").read_bytes())
            dev.chmod(0o755)
            git(self.consumer, "add", "-A")
            git(self.consumer, "commit", "-qm", "dev copied by hand")
            result = self.sync(rev="harness-v0.2")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertRegex(result.stderr, r"dev: verify the core dispatcher [^\n]* before keeping this file \(no previous core template\)")

    def test_differing_root_file_is_refused_unless_kept(self):
        """K22: a differing root file leaves part of the core unwired; sync says what, and stops."""
        (self.consumer / ".claude").mkdir()
        (self.consumer / ".claude" / "settings.json").write_text('{"own": true}\n')
        (self.consumer / "dev").write_text("#!/bin/sh\necho own dev\n")
        (self.consumer / "dev").chmod(0o755)
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-q", "-m", "own settings and dev")
        refused = self.sync()
        self.assertEqual(refused.returncode, 1)
        self.assertIn(".claude/settings.json: verify the core guard hook for Claude Code before keeping this file", refused.stderr)
        self.assertIn("dev: verify the core dispatcher", refused.stderr)
        self.assertIn("--keep-root <file>", refused.stderr)
        self.assertEqual(git(self.consumer, "branch", "--list", "harness-sync/*").strip(), "", "nothing written")
        self.assertFalse((self.consumer / ".harness").exists())
        partly = self.sync("--keep-root", "dev")
        self.assertEqual(partly.returncode, 1)
        self.assertIn(".claude/settings.json", partly.stderr)
        self.assertIn("dev: already selected to keep (no previous core template)", partly.stderr)
        self.assertIn("names no root file", self.sync("--keep-root", "settings.json").stderr)

    def test_root_files_are_installed_where_absent_and_kept_ones_keep_their_own_entries(self):
        (self.consumer / ".claude").mkdir()
        (self.consumer / ".claude" / "settings.json").write_text('{"own": true}\n')
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-q", "-m", "own settings")
        result = self.sync("--keep-root", ".claude/settings.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((self.consumer / ".claude" / "settings.json").read_text()),
                         {"own": True, **json.loads(self.binding(".claude/settings.json"))})
        self.assertIn("`.claude/settings.json` DIFFERS from the core template; kept by request. Verify the core guard hook for Claude Code in the retained file", result.stdout)
        self.assertTrue((self.consumer / "dev").is_file() and os.access(self.consumer / "dev", os.X_OK))
        self.assertTrue((self.consumer / ".codex" / "hooks.json").is_file())
        self.assertIn("`.claude/skills` is not the symlink", result.stdout)

        git(self.workshop, "tag", "harness-v0.2")
        following = self.sync(rev="harness-v0.2")
        self.assertEqual(following.returncode, 1, following.stdout)
        self.assertIn(".claude/settings.json: verify", following.stderr)
        self.assertIn("core template unchanged", following.stderr)

    def binding(self, name):
        return (self.workshop / "harness/bindings" / name).read_text()

    def keep_binding(self, name, text, rev="harness-v0.1"):
        path = self.consumer / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-qm", f"own {name}")
        return self.sync("--keep-root", name, rev=rev)

    def check_bindings(self):
        return subprocess.run([str(self.consumer / ".harness/check-bindings")], cwd=self.consumer,
                              capture_output=True, text=True)

    def test_kept_binding_files_get_the_missing_core_guard_entry(self):
        """Issue #127, merge: the core entry is appended, the repository's entries stay as they were."""
        own = {
            "permissions": {"allow": ["Bash(ls:*)"]},
            "hooks": {
                "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "own-pre"}]}],
                "PostToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "own-post"}]}],
            },
            "model": "x",
        }
        result = self.keep_binding(".claude/settings.json", json.dumps(own, indent=4) + "\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        text = (self.consumer / ".claude/settings.json").read_text()
        merged = json.loads(text)
        core = json.loads(self.binding(".claude/settings.json"))
        self.assertEqual(list(merged), ["permissions", "hooks", "model", "sandbox", "env"])
        self.assertEqual(merged["hooks"]["PreToolUse"], own["hooks"]["PreToolUse"] + core["hooks"]["PreToolUse"])
        self.assertEqual(merged["permissions"]["allow"],
                         own["permissions"]["allow"] + core["permissions"]["allow"])
        self.assertEqual(merged["model"], own["model"])
        self.assertEqual(merged["hooks"]["PostToolUse"], own["hooks"]["PostToolUse"])
        self.assertIn('\n    "permissions"', text, "the file's indentation is kept")
        self.assertIn("`.claude/settings.json`: the core guard entry of `.harness/bindings/.claude/settings.json` "
                      "was added to it; the repository's own entries are unchanged", result.stdout)
        self.assertEqual(self.check_bindings().stdout, "")
        self.assertIn(".claude/settings.json", git(self.consumer, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"))

        with self.subTest("antigravity"):
            self.setUp()
            own = {"own-hook": {"PreToolUse": [{"matcher": "x", "hooks": [{"type": "command", "command": "own"}]}]}}
            result = self.keep_binding(".agents/hooks.json", json.dumps(own) + "\n")
            self.assertEqual(result.returncode, 0, result.stderr)
            merged = json.loads((self.consumer / ".agents/hooks.json").read_text())
            self.assertEqual(merged, {**own, **json.loads(self.binding(".agents/hooks.json"))})
            self.assertEqual(self.check_bindings().stdout, "")

        with self.subTest("older core entry"):
            self.setUp()
            older = json.loads(self.binding(".claude/settings.json"))
            older["hooks"]["PreToolUse"][0]["matcher"] = "^(Bash|Edit)$"
            result = self.keep_binding(".claude/settings.json", json.dumps(older, indent=2) + "\n")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("ambiguous core guard ownership at hooks.PreToolUse[0]", result.stderr)
            self.assertEqual(git(self.consumer, "branch", "--show-current").strip(), "main")

        with self.subTest("already present"):
            self.setUp()
            text = self.binding(".codex/hooks.json").replace('{\n  "hooks"', '{\n  "own": 1,\n  "hooks"', 1)
            result = self.keep_binding(".codex/hooks.json", text)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((self.consumer / ".codex/hooks.json").read_text(), text, "not rewritten")
            self.assertNotIn("core guard entry", result.stdout)

    def test_kept_binding_files_that_cannot_take_the_entry_are_restored_and_reported(self):
        """Issue #127, report: when a merge cannot make check-bindings pass, the file keeps its bytes
        and the report names exactly the entries to add."""
        core = json.dumps(json.loads(self.binding(".claude/settings.json"))["hooks"]["PreToolUse"])
        for text in ('{"disableAllHooks": true}\n', '{"hooks": []}\n', "{not json\n", "[]\n"):
            with self.subTest(text=text):
                self.setUp()
                result = self.keep_binding(".claude/settings.json", text)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((self.consumer / ".claude/settings.json").read_text(), text)
                self.assertIn("`.claude/settings.json` does NOT call the core guard and the sync could not add it "
                              "(check-bindings: .claude/settings.json ", result.stdout)
                self.assertIn(f"Add to its `hooks.PreToolUse` list these groups: `{core}`", result.stdout)
        with self.subTest("antigravity key taken"):
            self.setUp()
            text = '{"harness-guard": {"enabled": false}}\n'
            result = self.keep_binding(".agents/hooks.json", text)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("ambiguous core guard ownership at harness-guard", result.stderr)
            self.assertEqual((self.consumer / ".agents/hooks.json").read_text(), text)

    def test_duplicate_canonical_groups_refused_before_mutation(self):
        dest = ".claude/settings.json"
        current = json.loads(self.binding(dest))
        groups = current["hooks"]["PreToolUse"]
        groups.append(groups[0])
        result = self.keep_binding(dest, json.dumps(current))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("hooks.PreToolUse[0], hooks.PreToolUse[1]", result.stderr)
        self.assertEqual(git(self.consumer, "status", "--porcelain"), "")
        self.assertEqual(git(self.consumer, "branch", "--list", "harness-sync/*"), "")

    def test_migrates_v14_claude_guard_in_place(self):
        dest = ".claude/settings.json"
        baseline = json.loads(self.binding(dest))
        tools = "Bash Edit Write MultiEdit NotebookEdit Read Grep Glob".split()
        baseline["hooks"]["PreToolUse"][0]["matcher"] = "|".join(tools)
        stored = self.consumer / ".harness/bindings" / dest
        stored.parent.mkdir(parents=True)
        stored.write_text(json.dumps(baseline))
        own = {"matcher": "Bash", "hooks": [{"type": "command", "command": "own-pre"}]}
        baseline["hooks"]["PreToolUse"].insert(0, own)
        result = self.keep_binding(dest, json.dumps(baseline))
        self.assertEqual(result.returncode, 0, result.stderr)
        groups = json.loads((self.consumer / dest).read_text())["hooks"]["PreToolUse"]
        self.assertEqual(groups, [own, *json.loads(self.binding(dest))["hooks"]["PreToolUse"]])
        pattern = re.compile(groups[1]["matcher"])
        for tool in tools + ["mcp__context_mode__ctx_" + name for name in ("execute", "batch", "index", "search")]:
            self.assertIsNotNone(pattern.fullmatch(tool), tool)
        self.assertIsNone(pattern.fullmatch("mcp__context_mode__ctx_purge"))

    def test_installs_verifies_and_retires_only_core_skill_links(self):
        agents = self.consumer / ".agents/skills"
        claude = self.consumer / ".claude/skills"
        for directory in (agents, claude):
            directory.mkdir(parents=True)
            (directory / "dev-retired").symlink_to("../../.harness/skills/dev-retired")
            (directory / "dev-own").symlink_to("../own")
        (claude / "dev-help").mkdir()
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-qm", "consumer skills")
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("kept .claude/skills/dev-help", result.stdout)
        self.assertFalse((claude / "dev-help").is_symlink())
        check = self.consumer / ".harness/skill-links"
        self.assertNotEqual(subprocess.run([check], cwd=self.consumer, capture_output=True).returncode, 0)
        (claude / "dev-help").rmdir()
        (claude / "dev-help").symlink_to("../../.harness/skills/dev-help")
        for directory in (agents, claude):
            self.assertFalse((directory / "dev-retired").is_symlink())
            self.assertEqual(os.readlink(directory / "dev-own"), "../own")
            for source in (self.consumer / ".harness/skills").iterdir():
                self.assertEqual(os.readlink(directory / source.name), f"../../.harness/skills/{source.name}")
        subprocess.run([check], cwd=self.consumer, check=True)
        (agents / "dev-help").unlink()
        self.assertNotEqual(subprocess.run([check], cwd=self.consumer, capture_output=True).returncode, 0)

    def test_dependabot_template_is_written_only_when_absent(self):
        """24g D2: a starting point, never compared once the repository has its own."""
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.consumer / ".github" / "dependabot.yml").read_bytes(), (ROOT / "harness" / "templates" / "dependabot.yml").read_bytes())
        self.assertIn("`.github/dependabot.yml` written from `.harness/templates/dependabot.yml` (was absent)", result.stdout)

    def test_an_existing_dependabot_file_is_kept_and_reported(self):
        for name in ("dependabot.yml", "dependabot.yaml"):
            with self.subTest(name):
                self.setUp()
                own = self.consumer / ".github" / name
                own.parent.mkdir()
                own.write_text("version: 2\nupdates: []\n")
                git(self.consumer, "add", "-A")
                git(self.consumer, "commit", "-q", "-m", "own dependabot")
                result = self.sync()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(own.read_text(), "version: 2\nupdates: []\n")
                self.assertEqual(sorted(p.name for p in own.parent.glob("dependabot.y*ml")), [name])
                self.assertIn(f"`.github/{name}` kept as it is (the repository's own; `./dev check` judges", result.stdout)

    def test_agents_md_is_written_when_absent_with_the_shared_block_filled(self):
        """24g F1: without AGENTS.md no shared-block line reaches Codex or Antigravity."""
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        text = (self.consumer / "AGENTS.md").read_text()
        block = (ROOT / "harness" / "templates" / "AGENTS.shared.md").read_text().strip("\n")
        self.assertIn(block, text)
        self.assertTrue(text.startswith("# Agent instructions\n"))
        self.assertIn("`AGENTS.md` written from `.harness/templates/AGENTS.md` (was absent)", result.stdout)
        self.assertIn("`AGENTS.md`: shared block replaced", result.stdout)
        self.assertNotIn("`CLAUDE.md` does not start with `@AGENTS.md`", result.stdout)

    def test_root_mode_and_redirected_binding_parent_refused_before_branch(self):
        dev = self.consumer / "dev"
        dev.write_bytes((self.workshop / "harness/templates/dev").read_bytes())
        dev.chmod(0o644)
        git(self.consumer, "add", "dev")
        git(self.consumer, "commit", "-qm", "nonexecutable shim")
        result = self.sync("--keep-root", "dev")
        self.assertIn("restore template mode 755", result.stderr)
        self.assertFalse((self.consumer / ".harness").exists())
        dev.chmod(0o755)
        outside = self.tmp / "outside"
        outside.mkdir()
        (self.consumer / ".codex").symlink_to(outside)
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-qm", "redirected root")
        self.assertIn("restore a repository directory", self.sync().stderr)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(git(self.consumer, "branch", "--show-current").strip(), "main")

    def test_ci_mentions_are_reported_for_adoption(self):
        workflow = self.consumer / ".github/workflows/ci.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text("# TODO ./dev ci\njobs:\n  ci:\n    steps:\n"
                            "      - name: ./dev ci\n        run: echo './dev ci'\n")
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-qm", "advisory only")
        self.assertIn("No workflow under", self.sync().stdout)

    def test_ci_template_is_reported_never_written(self):
        """24g W6: a workflow file in the sync commit would make the push wait for PA."""
        line = "No workflow under `.github/workflows/` runs `./dev ci`: copy `.harness/templates/ci.yml`"
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(line, result.stdout)
        self.assertIn("the push of that commit needs PA's approval", result.stdout)
        self.assertFalse((self.consumer / ".github/workflows/ci.yml").exists())

        self.setUp()
        own = self.consumer / ".github" / "workflows" / "build.yaml"
        own.parent.mkdir(parents=True)
        own.write_text("jobs:\n  a:\n    steps:\n      - run: ./dev ci\n")
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-q", "-m", "own ci")
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(line, result.stdout)
        self.assertEqual(sorted(p.name for p in own.parent.iterdir()), ["build.yaml", "mise-bump.yml"])
        self.assertIn("run: ./dev ci", own.read_text())

    def test_the_workshops_agents_md_carries_the_current_shared_block(self):
        """The workshop's own AGENTS.md holds the block the sync lays down everywhere."""
        block = (ROOT / "harness" / "templates" / "AGENTS.shared.md").read_text().strip("\n")
        text = (ROOT / "AGENTS.md").read_text()
        self.assertIn(block, text)
        self.assertLess(len(text.encode()), 24_000)

    def test_a_claude_md_that_does_not_import_agents_md_is_reported(self):
        (self.consumer / "CLAUDE.md").write_text("# Own rules\n")
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-q", "-m", "own claude")
        result = self.sync("--keep-root", "CLAUDE.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.consumer / "CLAUDE.md").read_text(), "# Own rules\n")
        self.assertIn("`CLAUDE.md` does not start with `@AGENTS.md`: Claude Code does not read `AGENTS.md`", result.stdout)

    def test_shared_block_is_replaced_between_markers_only(self):
        begin, end = "<!-- harness:shared:begin -->", "<!-- harness:shared:end -->"
        (self.consumer / "AGENTS.md").write_text(f"top\n{begin}\nold\n{end}\nown rules\n")
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-q", "-m", "agents")
        self.assertEqual(self.sync().returncode, 0)
        text = (self.consumer / "AGENTS.md").read_text()
        self.assertTrue(text.startswith("top\n" + begin) and text.endswith(end + "\nown rules\n"))
        self.assertNotIn("\nold\n", text)

    def legacy_consumer(self, protected, toml='profile = "plugin"\n\n[checks]\nnone = "true"\n'):
        conf = self.consumer / ".agents/hooks/agent-guard.json"
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text(json.dumps({"protected": protected, "scripts": []}, indent=4) + "\n")
        (self.consumer / "harness.toml").write_text(toml)
        git(self.consumer, "add", "-A")
        git(self.consumer, "commit", "-q", "-m", "legacy guard")
        return conf

    def test_legacy_guard_path_keys_move_to_secret_paths_in_the_sync_commit(self):
        # Review C4: the core guard reads only secret_paths, so the sync moves the rules atomically.
        conf = self.legacy_consumer({
            "files": ["secrets.yaml", "./state/*.json"], "dirs": ["runtime/", ".storage"],
            "names_anywhere": ["*.vars*"], "dirs_anywhere": [".state/"], "names_allowed": ["*.vars.example"],
            "hint": "use the workflow", "search": ["secret"],
        })
        result = self.sync("--keep-root", "CLAUDE.md")
        self.assertEqual(result.returncode, 0, result.stderr)
        rules = ['"secrets.yaml"', '"state/*.json"', '"runtime/"', '".storage/"', '"**/*.vars*"',
                 '"**/.state/"', '"!**/*.vars.example"']
        toml = (self.consumer / "harness.toml").read_text()
        self.assertEqual(toml, 'profile = "plugin"\n\n'
                         "# Paths no agent opens; moved from .agents/hooks/agent-guard.json by the core sync.\n"
                         f"secret_paths = [{', '.join(rules)}]\n\n[checks]\nnone = \"true\"\n")
        self.assertEqual(json.loads(conf.read_text()),
                         {"protected": {"hint": "use the workflow", "search": ["secret"]}, "scripts": []})
        self.assertIn('\n    "protected"', conf.read_text(), "the file's indentation is kept")
        changed = git(self.consumer, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").split()
        self.assertIn("harness.toml", changed)
        self.assertIn(".agents/hooks/agent-guard.json", changed)
        self.assertIn("legacy path keys moved to `harness.toml` `secret_paths` (7 rules", result.stdout)
        # The synced core parses the result and the synced guard enforces it.
        records = subprocess.run(["awk", "-f", str(self.consumer / ".harness/conf.awk"),
                                  str(self.consumer / "harness.toml")], capture_output=True, text=True, check=True)
        self.assertIn("conf\tsecret_paths\t" + " ".join(r.strip('"') for r in rules), records.stdout)

    def test_secret_paths_goes_above_the_comment_that_introduces_the_first_table(self):
        """Issue #128: the migrated key never separates a table from its introducing comment."""
        self.legacy_consumer({"files": ["secrets.yaml"]}, toml=(
            'profile = "plugin"\n\n# Kept apart from [checks] by a blank line.\n\n'
            "# Checks that ./dev check runs,\n# one command per name.\n"
            '[checks]\nnone = "true"\n'))
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.consumer / "harness.toml").read_text(), (
            'profile = "plugin"\n\n# Kept apart from [checks] by a blank line.\n\n'
            "# Paths no agent opens; moved from .agents/hooks/agent-guard.json by the core sync.\n"
            'secret_paths = ["secrets.yaml"]\n\n'
            "# Checks that ./dev check runs,\n# one command per name.\n"
            '[checks]\nnone = "true"\n'))

    def test_legacy_guard_migration_refusals_write_nothing(self):
        cases = (
            ({"dirs": ["run*/"]}, 'profile = "plugin"\n', "cannot become secret_paths"),
            ({"files": ["with space"]}, 'profile = "plugin"\n', "cannot become secret_paths"),
            ({"files": ["../outside"]}, 'profile = "plugin"\n', "cannot become secret_paths"),
            ({"files": [3]}, 'profile = "plugin"\n', "is not a list of strings"),
            ({"files": ["a"]}, 'profile = "plugin"\nsecret_paths = ["b"]\n', "already declares secret_paths"),
        )
        for protected, toml, reason in cases:
            with self.subTest(protected=protected):
                conf = self.legacy_consumer(protected, toml)
                before = git(self.consumer, "rev-parse", "HEAD")
                result = self.sync("--keep-root", "CLAUDE.md")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(reason, result.stderr)
                self.assertEqual(git(self.consumer, "branch", "--show-current").strip(), "main")
                self.assertEqual(git(self.consumer, "rev-parse", "HEAD"), before)
                self.assertEqual(git(self.consumer, "status", "--porcelain"), "")
                self.assertIn("protected", json.loads(conf.read_text()))

    def test_refuses_a_dirty_target_the_workshop_itself_and_a_second_run(self):
        (self.consumer / "stray.txt").write_text("x")
        self.assertIn("uncommitted", self.sync().stderr)
        (self.consumer / "stray.txt").unlink()
        self.assertIn("workshop itself", self.sync(target=self.workshop).stderr)
        self.assertEqual(self.sync().returncode, 0)
        git(self.consumer, "switch", "-q", "main")
        self.assertIn("already exists", self.sync().stderr)
        git(self.consumer, "merge", "-q", "--ff-only", "harness-sync/harness-v0.1")
        git(self.consumer, "branch", "-q", "-d", "harness-sync/harness-v0.1")
        again = self.sync()
        self.assertEqual(again.returncode, 1)
        self.assertIn("nothing changed", again.stderr)
        self.assertEqual(git(self.consumer, "branch", "--list", "harness-sync/*").strip(), "", "failed run leaves no branch")
        self.assertEqual(git(self.consumer, "branch", "--show-current").strip(), "main")

    def synced_consumer_with_dispatcher(self):
        """Merge the sync branch, add the files a consumer owns, and return its environment."""
        self.assertEqual(self.sync().returncode, 0)
        (self.consumer / "harness.toml").write_text('profile = "plugin"\ntools = ["python3"]\n[checks]\nnone = "true"\n')
        for name in ("mise.toml", "mise.lock"):
            shutil.copy2(ROOT / name, self.consumer / name)
        return clean_env(hooks=".harness/githooks", MISE_TRUSTED_CONFIG_PATHS=str(self.consumer))

    def test_setup_and_final_checksum_without_newline(self):
        self.synced_consumer_with_dispatcher()
        env = clean_env(hooks=False, MISE_TRUSTED_CONFIG_PATHS=str(self.consumer))
        self.assertEqual(run_dev(self.consumer, "setup", env=env).returncode, 0)
        self.assertTrue(os.access(self.consumer / "dev", os.X_OK))
        for name in ("pre-commit", "pre-push"):
            actual = git(self.consumer, "rev-parse", "--git-path", "hooks/" + name).strip()
            self.assertEqual((self.consumer / actual).resolve(), (self.consumer / ".harness/githooks" / name).resolve())
            self.assertTrue(os.access(self.consumer / actual, os.X_OK))
        sums = self.consumer / ".harness/CHECKSUMS"
        sums.write_bytes(sums.read_bytes().rstrip(b"\n"))
        self.assertEqual(run_dev(self.consumer, "check", env=env).returncode, 0)
        last = sums.read_text().splitlines()[-1].split()[-1]
        path = self.consumer / ".harness" / last
        path.write_bytes(path.read_bytes() + b"x")
        self.assertIn(f"{last} (content)", run_dev(self.consumer, "check", env=env).stderr)

    def test_check_passes_on_a_clean_core_and_detects_every_kind_of_drift(self):
        env = self.synced_consumer_with_dispatcher()
        result = subprocess.run(["bash", "dev", "check"], cwd=self.consumer, env=env,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        finder = self.consumer / ".harness" / "lib" / ".DS_Store"
        finder.touch()
        self.assertEqual(run_dev(self.consumer, "check", env=env).returncode, 0)
        finder.unlink()
        finder.symlink_to("ending.sh")
        self.assertIn("does not list", run_dev(self.consumer, "check", env=env).stderr)
        finder.unlink()
        guard = self.consumer / ".harness" / "guard"
        original = guard.read_bytes()
        guard.write_bytes(original + b"#")  # one byte
        result = run_dev(self.consumer, "check", env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("differs from its CHECKSUMS: guard (content)", result.stderr)
        guard.write_bytes(original)
        (self.consumer / ".harness" / "extra.sh").write_text("echo hi\n")
        self.assertIn("does not list", run_dev(self.consumer, "check", env=env).stderr)
        (self.consumer / ".harness" / "extra.sh").unlink()
        (self.consumer / ".harness" / "link").symlink_to("guard")
        self.assertIn("does not list", run_dev(self.consumer, "check", env=env).stderr)
        (self.consumer / ".harness" / "link").unlink()
        guard.unlink()
        self.assertIn("guard (missing)", run_dev(self.consumer, "check", env=env).stderr)
        guard.write_bytes(original)  # back with the default mode, 644: not executable as recorded
        self.assertIn("guard (mode)", run_dev(self.consumer, "check", env=env).stderr)
        guard.chmod(0o755)
        self.assertEqual(run_dev(self.consumer, "check", env=env).returncode, 0)
        conf = self.consumer / ".harness" / "conf.awk"
        conf.chmod(0o755)
        self.assertIn("conf.awk (mode)", run_dev(self.consumer, "check", env=env).stderr)


if __name__ == "__main__":
    unittest.main()
