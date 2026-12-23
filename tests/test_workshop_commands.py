"""Exercise workshop commands with local Git fixtures and a mocked GitHub API."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/workshop"))
import check_docs  # noqa: E402
import harness_review  # noqa: E402
import plugins  # noqa: E402


class JsonHookTest(unittest.TestCase):
    def test_uses_system_python_for_valid_and_invalid_json(self):
        hook = ROOT / ".claude/hooks/validate-json.sh"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / "python3"
            fake.write_text("#!/bin/sh\nexit 85\n")
            fake.chmod(0o755)
            path = root / "fixture.json"
            payload = json.dumps({"tool_input": {"file_path": str(path)}})
            for data, code in (("{}", 0), ("{", 2)):
                with self.subTest(data=data):
                    path.write_text(data)
                    result = subprocess.run([str(hook)], input=payload, capture_output=True, text=True, timeout=30,
                                            env={**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}"})
                    self.assertEqual(result.returncode, code, result.stderr)
                    if code:
                        self.assertIn("JSON syntax error", result.stderr)


class DocCheckTests(unittest.TestCase):
    def test_stale_link_and_cited_workshop_path_name_the_missing_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tools").mkdir()
            (root / "tools/current.py").touch()
            doc = root / "AGENTS.md"
            doc.write_text(
                "Run \x60python3 tools/current.py\x60.\n"
                "Run \x60python3 tools/missing.py\x60.\n"
                "See [the guide](docs/missing.md) and [upstream](https://example.org/docs/).\n"
            )
            self.assertEqual(list(check_docs.path_issues(doc, root)), [
                (2, "repository path does not exist: tools/missing.py"),
                (3, "repository path does not exist: docs/missing.md"),
            ])

    def test_new_commands_appear_once(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {**os.environ, "HOME": directory, "GH_CONFIG_DIR": directory}
            listing = subprocess.check_output(["harness/commands", "list"], cwd=ROOT,
                                              text=True, env=env)
        for command in ("dev-harness-review", "dev-plugin-create", "dev-plugin-release"):
            with self.subTest(command=command):
                self.assertEqual(listing.count(f"  /{command} — "), 1)


class CreateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.repo = root / "workshop"
        self.marketplace = self.repo / ".claude-plugin/marketplace.json"
        self.marketplace.parent.mkdir(parents=True)
        (self.repo / ".agents/plugins").mkdir(parents=True)
        (self.repo / "plugins/example").mkdir(parents=True)
        (self.repo / "scripts").mkdir()
        (self.repo / "scripts/validate-marketplace.py").write_bytes(
            (ROOT / "scripts/validate-marketplace.py").read_bytes()
        )
        (self.repo / ".agents/plugins/marketplace.json").write_text(json.dumps({
            "name": "workshop", "interface": {"displayName": "Test Workshop"}, "plugins": [],
        }))
        example = self.repo / "plugins/example"
        (example / ".claude-plugin").mkdir()
        (example / ".claude-plugin/plugin.json").symlink_to("../plugin.json")
        (example / "plugin.json").write_text(json.dumps({
            "$schema": plugins.PORTABLE_SCHEMA, "name": "example", "version": "0.1.0",
            "description": "Existing plugin", "license": "MIT", "keywords": ["one", "two"],
            "author": {"name": "Test Publisher", "url": "https://example.invalid/publisher"},
            "homepage": "https://example.invalid/plugin", "repository": "https://example.invalid/repo",
        }))
        (example / "README.md").write_text("# Example\n")
        (example / "CHANGELOG.md").write_text("# Changelog\n")
        self.marketplace.write_text(
            '{\n  "name": "workshop",\n  "description": "Test marketplace",\n'
            '  "owner": {"name": "Test Publisher", "url": "https://example.invalid/publisher"},\n'
            '  "plugins": [\n'
            '    {"name":"example","source":"./plugins/example","description":"Existing plugin",'
            '"category":"tools","tags": ["one", "two"]}\n  ]\n}\n'
        )
        (self.repo / "README.md").write_text("| [\x60example\x60](plugins/example/) | 0.1.0 | in-repo | Existing |\n")
        self.git("init", "-q", "-b", "main", repo=self.repo)
        self.git("add", ".", repo=self.repo)
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "fixture", repo=self.repo)
        self.worktree = root / "feature"
        self.git("worktree", "add", "-qb", "feat/create", str(self.worktree), repo=self.repo)

    def git(self, *args, repo):
        return subprocess.check_output(["git", *args], cwd=repo, text=True)

    def test_dry_run_and_scaffold(self):
        args = SimpleNamespace(plugin="new-plugin", description='One "line" of text', category="tools",
                               tags="one,two", version="0.1.0", component="skills", dry_run=True,
                               display_name="New Plugin", author_name="Test Publisher",
                               author_url="https://example.invalid/publisher", license="MIT",
                               compatibility="Requires access to the example connector.")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            plugins.create_plugin(args, self.worktree)
            self.assertEqual(self.git("status", "--porcelain", repo=self.worktree), "")
            args.dry_run = False
            plugins.create_plugin(args, self.worktree)
        left, next_step = output.getvalue().splitlines()[-2:]
        self.assertIn("plugins/new-plugin/skills/new-plugin/SKILL.md", left)
        self.assertTrue(next_step.startswith("next: command candidate"))
        marketplace = (self.worktree / plugins.CLAUDE_MARKETPLACE).read_text()
        self.assertIn('"tags": ["one", "two"]}', marketplace)
        entry = json.loads(marketplace)["plugins"][-1]
        self.assertEqual(entry["source"], "./plugins/new-plugin")
        self.assertNotIn("version", entry)
        self.assertEqual(entry["displayName"], "New Plugin")
        plugin_dir = self.worktree / "plugins/new-plugin"
        self.assertTrue((plugin_dir / ".claude-plugin/plugin.json").samefile(plugin_dir / "plugin.json"))
        manifest = json.loads((plugin_dir / "plugin.json").read_text())
        self.assertEqual(manifest["$schema"], plugins.PORTABLE_SCHEMA)
        self.assertEqual(manifest["author"]["url"], args.author_url)
        self.assertEqual(manifest["keywords"], ["one", "two"])
        self.assertIn("new-plugin@workshop", (plugin_dir / "README.md").read_text())
        self.assertTrue((plugin_dir / "CHANGELOG.md").is_file())
        skill = (plugin_dir / "skills/new-plugin/SKILL.md").read_text()
        self.assertIn(f'compatibility: "{args.compatibility}"', skill)
        self.assertFalse((self.repo / "plugins/new-plugin").exists())
        with self.assertRaisesRegex(ValueError, "already exists"):
            plugins.create_plugin(args, self.worktree)


    def test_bump_pr_uses_one_version_branch_and_retries_after_a_push_failure(self):
        self.git("config", "user.name", "Fixture", repo=self.repo)
        self.git("config", "user.email", "fixture@example.invalid", repo=self.repo)
        sha = self.git("rev-parse", "HEAD", repo=self.repo).strip()
        args = SimpleNamespace(plugin="example", bot="codex")
        calls = []
        real_run = plugins.run
        fail_first_push = True

        def fake_run(*command, **kwargs):
            if command[0] == "./dev":
                calls.append(command[:2])
                return ""
            return real_run(*command, **kwargs)

        def bot(bot_name, *command, repo):
            nonlocal fail_first_push
            self.assertEqual(bot_name, "codex")
            calls.append(command[:2])
            if command[:2] == ("git", "commit"):
                return self.git(*command[1:], repo=repo)
            if command[:2] == ("git", "push"):
                self.assertEqual(command[2:], ("origin", "HEAD:refs/heads/bump/example-0.1.1"))
                if fail_first_push:
                    fail_first_push = False
                    raise RuntimeError("fixture push failure")
                return ""
            self.assertEqual(command[:5], ("gh", "api", "-X", "POST", "repos/{owner}/{repo}/pulls"))
            self.assertIn("draft=true", command)
            self.assertIn("head=bump/example-0.1.1", command)
            return "https://example.invalid/pull/1"

        with mock.patch.object(plugins, "run", side_effect=fake_run), \
                mock.patch.object(plugins, "as_bot", side_effect=bot), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "fixture push failure"):
                plugins.submit_bump(args, self.repo, sha, "plugins/example", "0.1.0", "0.1.1")
            plugins.submit_bump(args, self.repo, sha, "plugins/example", "0.1.0", "0.1.1")
        self.assertEqual(calls, [
            ("./dev", "check"), ("git", "commit"), ("./dev", "ci"), ("git", "push"),
            ("./dev", "ci"), ("git", "push"), ("gh", "api"),
        ])


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(plugin="example", bot="codex", increment=None, open_pr=None, move_stable=False)
        self.tag = "example/v1.2.0"
        self.sha = "a" * 40

    def inspect(self, tagged=True, release=None, pr=None, increment=None, needs_bump=False, agent=False,
                branch="bump/example-1.2.0", changed=()):
        """The planner's output. `agent`: plain gh acts as the agent account, as in a cloud session."""
        self.args.increment = increment
        self.args.bot = "codex"
        pulls = [{"number": 1, "html_url": pr, "head": {"ref": branch}}] if pr else []
        fake_run = mock.Mock(return_value=self.sha)

        def bot(bot_name, *command, **kwargs):
            self.assertEqual(bot_name, None if agent else "codex")
            if command == plugins.release_plugins.RELEASE_LIST:
                return json.dumps([[], [release] if release else []])
            if command[:4] == ("gh", "api", "--paginate", "--slurp"):
                return json.dumps([[], [{"filename": name} for name in changed] if "/files?" in command[4] else pulls])
            self.fail(f"unexpected mutation or lookup {command}")

        output = io.StringIO()
        with (
            mock.patch.object(plugins.subprocess, "run", return_value=mock.Mock(returncode=1)),
            mock.patch.object(plugins, "run", fake_run),
            mock.patch.object(plugins, "agent_session", return_value=agent),
            mock.patch.object(plugins, "as_bot", side_effect=bot),
            mock.patch.object(plugins.plugin_zip, "marketplace_path", return_value="plugins/example"),
            mock.patch.object(plugins.release_plugins, "version_at", return_value="1.2.0"),
            mock.patch.object(plugins.release_plugins, "release_for_tag"),
            mock.patch.object(plugins.plugin_zip, "shipped_files", return_value=({}, "1.2.0", ["skills/dummy/SKILL.md"])),
            mock.patch.object(plugins.publish_release, "git"),
            mock.patch.object(plugins.tag_release, "fetch_branches"),
            mock.patch.object(plugins.tag_release, "remote_tags", return_value={self.tag: self.sha} if tagged else {}),
            mock.patch.object(plugins.tag_release, "plan_tag", return_value=(self.tag, self.sha),
                              side_effect=plugins.tag_release.BumpRequired if needs_bump else None),
            contextlib.redirect_stdout(output),
        ):
            plugins.release_plugin(self.args)
        return output.getvalue()

    def test_waits_for_existing_pr_instead_of_creating_another(self):
        output = self.inspect(tagged=False, pr="https://example.invalid/pull/1")
        self.assertIn("https://example.invalid/pull/1", output)
        self.assertNotIn("github-owner-token", output)
        output = self.inspect(tagged=False, pr="https://example.invalid/pull/2", branch="feat/other",
                              changed=("plugins/example/plugin.json",))
        self.assertIn("https://example.invalid/pull/2", output)
        output = self.inspect(tagged=False, pr="https://example.invalid/pull/3", branch="feat/other", changed=("README.md",))
        self.assertNotIn("https://example.invalid/pull/3", output)

    def test_an_agent_session_gets_exactly_the_two_commands_that_ask(self):
        """The rendered rules match these prefixes; the owner wrapper would ask for PA's token instead."""
        tag = self.inspect(tagged=False, agent=True)
        self.assertIn(f"ask: python3 -B scripts/tag-release.py example --expect-commit {self.sha}\n", tag)
        assets = [{"name": name, "state": "uploaded", "size": 1} for name in ("example-v1.2.0.plugin", "dummy.zip")]
        draft = self.inspect(release={"tag_name": self.tag, "id": 123, "draft": True, "assets": assets}, agent=True)
        self.assertIn(f"ask: python3 -B scripts/publish-release.py {self.tag} --release-id 123 "
                      f"--expect-commit {self.sha}\n", draft)
        policy = json.loads((ROOT / "harness/github-policy.json").read_text())["operations"]
        for output, name in ((tag, "release_tag"), (draft, "publish_release")):
            self.assertNotIn("gh-token.sh", output)
            command = next(line for line in output.splitlines() if line.startswith("ask: "))[len("ask: "):]
            row = next(row for row in policy if row["id"] == name)
            self.assertEqual(row["decision"], "ask")
            self.assertTrue(any(command.split()[:len(prefix)] == prefix for prefix in row["prefixes"]), command)

    def test_tag_instruction_is_single_owner_operation_bound_to_dry_run_commit(self):
        output = self.inspect(tagged=False)
        self.assertIn(f"--expect-commit {self.sha}", output)
        self.assertIn("Keychain dialog for github-owner-token", output)

    def test_untaggable_plugin_version_can_start_a_new_bump(self):
        output = self.inspect(tagged=False, needs_bump=True, increment="patch")
        self.assertIn("planned example 1.2.0 to 1.2.1", output)
        self.assertNotIn("github-owner-token", output)

    def test_incomplete_draft_cannot_be_published(self):
        output = self.inspect(release={"tag_name": self.tag, "id": 123, "draft": True, "assets": []})
        self.assertIn("dummy.zip", output)
        self.assertNotIn("publish-release.py", output)

    def test_publish_instruction_uses_id_and_tag_after_assets(self):
        assets = [{"name": name, "state": "uploaded", "size": 1}
                  for name in ("example-v1.2.0.plugin", "dummy.zip")]
        output = self.inspect(release={"tag_name": self.tag, "id": 123, "draft": True, "assets": assets})
        self.assertIn(f"harness/gh-token.sh owner -- python3 -B scripts/publish-release.py {self.tag} "
                      f"--release-id 123 --expect-commit {self.sha}", output)

    def test_stable_requires_an_immutable_published_release(self):
        self.args.move_stable = True
        for release in (None, {"tag_name": self.tag, "draft": True},
                        {"tag_name": self.tag, "draft": False, "immutable": False}):
            with self.subTest(release=release), self.assertRaisesRegex(ValueError, "published immutable"):
                self.inspect(release=release)

    def test_stable_plan_binds_the_owner_push_to_the_remote_pin(self):
        release = {"tag_name": self.tag, "draft": False, "immutable": True}
        self.args.move_stable = True
        for old in ("", "b" * 40, self.sha):
            with self.subTest(old=old):
                def git(*args, **kwargs):
                    if args[:2] == ("git", "ls-remote"):
                        return f"{old}\trefs/tags/stable" if old else ""
                    self.assertIn(args[1], ("fetch", "rev-parse", "merge-base"))
                    return self.sha

                with mock.patch.object(plugins, "run", side_effect=git):
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        plugins.plan_stable(plugins.ROOT, "example", self.tag, self.sha)
                plan = output.getvalue()
                if old == self.sha:
                    self.assertIn("remote stable points at", plan)
                    self.assertNotIn("owner --", plan)
                else:
                    self.assertIn('cd "$HOME/Developer/pa-agent-kit" && harness/gh-token.sh owner --', plan)
                    self.assertIn(f"--force-with-lease=refs/tags/stable:{old} origin {self.sha}:refs/tags/stable", plan)
        with mock.patch.object(plugins, "plan_stable") as stage:
            self.inspect(release=release)
        stage.assert_called_once_with(plugins.ROOT, "example", self.tag, self.sha)

    def test_published_release_offers_refresh_or_bump(self):
        release = {"tag_name": self.tag, "draft": False, "immutable": True}
        output = self.inspect(release=release)
        self.assertIn("codex plugin marketplace upgrade", output)
        self.assertIn("/plugin marketplace update pa-marketplace, then /reload-plugins", output)
        self.assertTrue(output.splitlines()[-1].startswith("next: command candidate"))
        self.assertIn("planned example 1.2.0 to 1.3.0", self.inspect(release=release, increment="minor"))


class HarnessReviewTests(unittest.TestCase):
    def test_success_flags_the_manual_proposal_review_as_a_command_candidate(self):
        output = io.StringIO()
        with (
            mock.patch.object(sys, "argv", ["harness_review.py"]),
            mock.patch.object(harness_review, "report", return_value=0),
            mock.patch.object(harness_review.shutil, "which", return_value=None),
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(harness_review.main(), 0)
        left, next_step = output.getvalue().splitlines()[-2:]
        self.assertIn("proposals", left)
        self.assertTrue(next_step.startswith("next: command candidate"))


if __name__ == "__main__":
    unittest.main()
