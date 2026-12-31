"""Tests of the harness-guard plugin's hook (plugins/harness-guard/hooks/run-guard).

The hook runs as a subprocess on disposable checkouts whose guard is a stub that records the call and
answers as the test says. One class runs the real guard of this repository through it.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from repo_fixtures import install_macos_grep

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins/harness-guard"
RUN_GUARD = PLUGIN / "hooks/run-guard"
OWNED = "https://github.com/folotp/{name}.git"
ASK = '{"hookSpecificOutput":{"permissionDecision":"ask"}}'
ALLOW = '{"hookSpecificOutput":{"permissionDecision":"allow"}}'


def git(directory, *args):
    subprocess.run(["git", "-C", str(directory), *args], check=True, capture_output=True)


class RunGuardCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # Resolved: macOS temporary directories are behind a link, and the hook prints real paths.
        self.start = Path(temporary.name).resolve() / "start"
        self.start.mkdir()
        self.calls = self.start.parent / "calls"

    def checkout(self, name, status=0, stdout="", stderr="", core=".harness", origin=OWNED, parent=None):
        """A repository with a stub guard that records its root and CLAUDE_PROJECT_DIR, then answers."""
        root = (parent or self.start) / name
        (root / core).mkdir(parents=True)
        git(root, "init", "-q")
        if origin:
            git(root, "remote", "add", "origin", origin.format(name=name))
        (root / core / "guard").write_text(
            "#!/usr/bin/env bash\n"
            f"printf '%s\\t%s\\t%s\\t%s\\n' {name} \"$1\" \"$CLAUDE_PROJECT_DIR\" \"$(cat)\" >> '{self.calls}'\n"
            f"printf '%s' '{stdout}'\nprintf '%s' '{stderr}' >&2\nexit {status}\n")
        return root

    def run_hook(self, cwd=None, start=None, remote=True, payload=None, command="ls", mode="default", **extra_env):
        if payload is None:
            payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                                  "cwd": str(cwd or self.start), "permission_mode": mode})
        env = {key: value for key, value in os.environ.items() if key != "CLAUDE_CODE_REMOTE"}
        env["CLAUDE_PROJECT_DIR"] = str(start or self.start)
        if remote:
            env["CLAUDE_CODE_REMOTE"] = "true"
        env.update(extra_env)
        return subprocess.run([str(RUN_GUARD)], input=payload, env=env, cwd=self.start, capture_output=True, text=True)

    def judged_by(self):
        return [call[0] for call in self.recorded()]

    def recorded(self):
        """One [name, argument, CLAUDE_PROJECT_DIR, payload] per guard that ran."""
        if not self.calls.exists():
            return []
        calls = [line.split("\t") for line in self.calls.read_text().splitlines()]
        return [[*call[:3], json.loads(call[3])] for call in calls]


class WhichGuardsRun(RunGuardCase):
    def test_a_call_above_the_clones_is_judged_once_by_each(self):
        self.checkout("one")
        self.checkout("two", core="harness")
        result = self.run_hook()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(self.judged_by(), ["one", "two"])

    def test_a_call_in_one_clone_is_judged_by_all(self):
        self.checkout("one")
        two = self.checkout("two")
        self.run_hook(cwd=two)
        self.assertEqual(self.judged_by(), ["one", "two"])

    def test_a_directory_without_a_guard_does_not_switch_the_clones_guards_off(self):
        self.checkout("one", status=2)
        foreign = self.start.parent / "foreign"
        foreign.mkdir()
        git(foreign, "init", "-q")
        self.assertEqual(self.run_hook(cwd=foreign).returncode, 2)
        self.assertEqual(self.run_hook(command=f"cd {foreign} && ls").returncode, 2)

    def test_the_checkout_of_the_named_file_judges(self):
        one = self.checkout("one")
        away = self.checkout("away", parent=self.start.parent)
        for tool, key in (("Write", "file_path"), ("NotebookEdit", "notebook_path"), ("Grep", "path"),
                          ("mcp__context__ctx_execute", "file")):
            with self.subTest(tool=tool):
                self.calls.unlink(missing_ok=True)
                self.run_hook(payload=json.dumps({"tool_name": tool, "cwd": str(one),
                                                  "tool_input": {key: str(away / "new/dir/file")}}))
                self.assertEqual(self.judged_by(), ["one", "away"])

    def test_the_guard_gets_the_committed_hooks_arguments_and_the_payload(self):
        root = self.checkout("one")
        self.run_hook(cwd=root, remote=False)
        self.assertEqual(self.recorded(), [["one", "claude", str(root), {
            "tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": str(root), "permission_mode": "default"}]])

    def test_a_checkout_outside_the_start_directory_judges_calls_made_in_it(self):
        away = self.checkout("away", parent=self.start.parent)
        (away / "deep/er").mkdir(parents=True)
        self.run_hook(cwd=away / "deep/er")
        self.assertEqual(self.judged_by(), ["away"])

    def test_a_linked_worktree_runs_its_own_guard(self):
        main = self.checkout("main", parent=self.start.parent)
        git(main, "add", "-A")
        git(main, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "init")
        git(main, "worktree", "add", "-q", str(self.start / "linked"))
        self.run_hook()
        self.assertIn(str(self.start / "linked"), self.calls.read_text())

    def test_a_leading_cd_gives_the_guard_the_directory_the_command_runs_in(self):
        one = self.checkout("one")
        (one / "a b").mkdir()
        for command, directory in (
                ("cd one && ls", one), (f"cd {one} && ls", one), ('cd "one/a b" && ls', one / "a b"),
                ("cd 'one/a b'\nls", one / "a b"),
                # Not one literal change of directory for the whole command: the payload's own stays.
                ("cd one && cd .. && cat one/.env", self.start), ("cd one; ls", self.start), ("cd $X && ls", self.start),
                ("cd missing && ls", self.start), ("cd - && ls", self.start), ("(cd one && ls)", self.start), ("ls", self.start)):
            with self.subTest(command=command):
                self.calls.unlink(missing_ok=True)
                self.run_hook(command=command)
                self.assertEqual([call[3]["cwd"] for call in self.recorded()], [str(directory)])

    def test_other_owners_and_repositories_without_origin_never_run(self):
        for number, origin in enumerate([
                None, "https://github.com/someone/folotp.git", "https://github.com/folotp-x/repo.git",
                "https://example.invalid/folotp/repo.git", "https://github.com.example.invalid/folotp/repo.git"]):
            self.checkout(f"foreign{number}", status=2, origin=origin)
        self.assertEqual(self.run_hook().returncode, 0)
        self.assertEqual(self.judged_by(), [])

    def test_every_github_address_form_of_an_owned_repository_runs(self):
        origins = ["https://github.com/folotp/r", "https://x-access-token@github.com/folotp/r.git",
                   "git@github.com:folotp/r.git", "ssh://git@github.com/folotp/r.git"]
        for number, origin in enumerate(origins):
            self.checkout(f"owned{number}", origin=origin)
        self.run_hook()
        self.assertEqual(len(self.judged_by()), len(origins))

    def test_a_session_without_a_harness_checkout_is_left_alone(self):
        result = self.run_hook()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))


class StepAside(RunGuardCase):
    def committed_hook(self, root):
        (root / ".claude").mkdir()
        shutil.copy(ROOT / "harness/bindings/.claude/settings.json", root / ".claude/settings.json")

    def test_local_session_whose_start_directory_commits_the_hook(self):
        root = self.checkout("one", status=2)
        self.committed_hook(root)
        self.assertEqual(self.run_hook(start=root, remote=False).returncode, 0)
        self.assertEqual(self.judged_by(), [])

    def test_the_workshops_own_settings_are_recognised(self):
        self.assertEqual(self.run_hook(start=ROOT, cwd=ROOT, remote=False,
                                       payload=GuardThroughPlugin.payload("gh pr merge 1")).returncode, 0)

    def test_a_cloud_session_with_one_repository(self):
        # The committed `ask` rules reach PA there; a second run would refuse the call instead.
        root = self.checkout("one", status=2)
        self.committed_hook(root)
        self.assertEqual(self.run_hook(start=root).returncode, 0)

    def test_a_cloud_session_with_a_linked_worktree_of_its_repository(self):
        root = self.checkout("one", status=2)
        self.committed_hook(root)
        git(root, "add", "-A")
        git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "init")
        git(root, "worktree", "add", "-q", str(self.start / "linked"))
        self.assertEqual(self.run_hook(start=root, cwd=root).returncode, 0)

    def test_a_cloud_session_to_which_a_repository_was_added(self):
        root = self.checkout("one", status=2)
        self.committed_hook(root)
        self.checkout("two")
        self.assertEqual(self.run_hook(start=root, cwd=root).returncode, 2)

    def test_local_session_started_above_the_checkout(self):
        self.committed_hook(self.checkout("one", status=2))
        self.assertEqual(self.run_hook(remote=False).returncode, 2)


class Answers(RunGuardCase):
    def test_a_refusal_keeps_the_guards_reason(self):
        self.checkout("one", status=2, stderr="blocked: why")
        result = self.run_hook()
        self.assertEqual((result.returncode, result.stderr), (2, "blocked: why"))

    def test_an_ask_is_passed_on(self):
        self.checkout("one", stdout=ASK)
        result = self.run_hook()
        self.assertEqual((result.returncode, result.stdout.strip()), (0, ASK))

    def test_a_refusal_wins_over_an_earlier_ask(self):
        self.checkout("a-asks", stdout=ASK)
        self.checkout("b-refuses", status=2)
        result = self.run_hook()
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertEqual(self.judged_by(), ["a-asks", "b-refuses"])

    def test_an_allow_yields_to_an_ask(self):
        # As between Claude Code's own hooks. A silent guard says nothing, so the other's `allow` stands.
        for first, second, expected in (
                (ALLOW, "", ALLOW), ("", ALLOW, ALLOW), (ALLOW, ALLOW, ALLOW), (ALLOW, ASK, ASK), (ASK, ALLOW, ASK)):
            with self.subTest(first=first, second=second):
                for name, stdout in (("a", first), ("b", second)):
                    shutil.rmtree(self.start / name, ignore_errors=True)
                    self.checkout(name, stdout=stdout)
                result = self.run_hook()
                self.assertEqual((result.returncode, result.stdout.strip()), (0, expected))

    def test_a_refusal_wins_over_an_earlier_allow(self):
        self.checkout("a-allows", stdout=ALLOW)
        self.checkout("b-refuses", status=2)
        result = self.run_hook()
        self.assertEqual((result.returncode, result.stdout), (2, ""))

    def test_a_guard_that_breaks_refuses(self):
        self.checkout("one", status=1)
        result = self.run_hook()
        self.assertEqual(result.returncode, 2)
        self.assertIn("the guard of one stopped with status 1", result.stderr)

    def test_a_checkout_that_git_cannot_read_refuses(self):
        # As with a clone that another user owns, which git refuses to read.
        root = self.checkout("one")
        shutil.rmtree(root / ".git")
        (root / ".git").write_text("gitdir: /missing\n")
        result = self.run_hook()
        self.assertEqual(result.returncode, 2)
        self.assertIn("git cannot read the checkout one", result.stderr)

    def test_an_unreadable_payload_still_reaches_the_guard(self):
        self.checkout("one", status=2)
        self.assertEqual(self.run_hook(payload="not json").returncode, 2)


class GuardThroughPlugin(RunGuardCase):
    """The real guard, called as a project thread would call it: from above the clone."""

    @staticmethod
    def payload(command, cwd="/"):
        return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd, "permission_mode": "auto"})

    def setUp(self):
        super().setUp()
        root = self.start / "pa-agent-kit"
        shutil.copytree(ROOT / "harness", root / "harness", ignore=shutil.ignore_patterns("__pycache__"))
        (root / ".claude").mkdir()
        shutil.copy(ROOT / ".claude/settings.json", root / ".claude/settings.json")
        git(root, "init", "-q")
        git(root, "remote", "add", "origin", OWNED.format(name="pa-agent-kit"))

    def test_the_two_probe_commands_are_refused(self):
        for command in ("git push --force --help", "gh pr merge --help"):
            with self.subTest(command=command):
                result = self.run_hook(payload=self.payload(command, str(self.start)))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("blocked by the harness guard", result.stderr)

    def test_an_operation_that_needs_approval_is_refused_in_every_mode(self):
        # The guard leaves these to the committed `ask` rules in two modes; no rule is loaded here.
        for mode in ("default", "acceptEdits", "auto", "plan", "bypassPermissions"):
            for command in ("gh release edit v1 --draft=false", "git push --tags"):
                with self.subTest(mode=mode, command=command):
                    self.assertEqual(self.run_hook(command=command, mode=mode).returncode, 2)

    def test_a_pull_request_in_the_entered_checkout_passes(self):
        create = "gh pr create -R folotp/{} --draft --title x --body y"
        entered = self.run_hook(command="cd pa-agent-kit && " + create.format("pa-agent-kit"))
        self.assertEqual((entered.returncode, entered.stderr), (0, ""))
        self.assertEqual(self.run_hook(command="cd pa-agent-kit && " + create.format("other")).returncode, 2)

    def test_a_form_that_only_a_permission_rule_stops_is_refused(self):
        for command in ("gh secret set X", "pa-agent-kit/harness/issue-triage take 5"):
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(command=command).returncode, 2)

    def test_context_mode_is_allowed_unless_a_rule_refuses(self):
        # Issue #492: a project thread loads no permission rule, so only this answer spares PA the prompt.
        def call(tool, **args):
            return self.run_hook(payload=json.dumps({
                "tool_name": "mcp__plugin_context-mode_context-mode__" + tool, "tool_input": args,
                "cwd": str(self.start), "permission_mode": "default"}))
        for result in (call("ctx_execute", language="shell", code="ls"), call("ctx_search", queries=["x"])):
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertEqual(call("ctx_execute", language="shell", code="git push origin main").returncode, 2)
        self.assertEqual(call("ctx_execute", language="shell", code="cat .env").returncode, 2)
        self.assertEqual(call("ctx_purge").stdout, "")

    def test_an_ordinary_command_passes(self):
        result = self.run_hook(payload=self.payload("git status", str(self.start)))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))


class CallersGrepOptions(RunGuardCase):
    """macOS's grep applies the caller's GREP_OPTIONS, where -x or -v changes what matches (#480)."""

    def setUp(self):
        super().setUp()
        bin_dir = self.start.parent / "bin"
        bin_dir.mkdir()
        install_macos_grep(bin_dir)
        self.path = f"{bin_dir}:{os.environ['PATH']}"

    def test_an_owned_checkout_is_judged(self):
        self.checkout("one", status=2)
        for options in ("-x", "-v"):
            with self.subTest(options=options):
                self.assertEqual(self.run_hook(PATH=self.path, GREP_OPTIONS=options).returncode, 2)

    def test_another_owners_guard_does_not_run(self):
        self.checkout("foreign", status=2, origin="https://github.com/someone/{name}.git")
        self.assertEqual(self.run_hook(PATH=self.path, GREP_OPTIONS="-v").returncode, 0)
        self.assertEqual(self.judged_by(), [])

    def test_settings_without_the_committed_hook_do_not_make_the_plugin_step_aside(self):
        root = self.checkout("one", status=2)
        (root / ".claude").mkdir()
        (root / ".claude/settings.json").write_text('{\n  "permissions": {}\n}\n')
        self.assertEqual(self.run_hook(start=root, cwd=root, remote=False, PATH=self.path,
                                       GREP_OPTIONS="-v").returncode, 2)

    def test_the_guard_still_sees_the_callers_options(self):
        # harness/agent-guard reads the variable: the options also change what the judged command's grep reads.
        root = self.checkout("one")
        (root / ".harness/guard").write_text(f"printf '%s' \"${{GREP_OPTIONS:-}}\" > '{self.calls}'\n")
        self.run_hook(PATH=self.path, GREP_OPTIONS="-v")
        self.assertEqual(self.calls.read_text(), "-v")


class Manifest(unittest.TestCase):
    def test_the_plugin_sees_the_same_calls_as_the_committed_hook(self):
        def entry(path):
            (group,) = json.loads(path.read_text())["hooks"]["PreToolUse"]
            (hook,) = group["hooks"]
            return group["matcher"], hook
        matcher, hook = entry(PLUGIN / "hooks/hooks.json")
        committed_matcher, committed = entry(ROOT / "harness/bindings/.claude/settings.json")
        self.assertEqual(matcher, committed_matcher)
        self.assertEqual(hook["onFailure"], "block")
        # Time for the guards of at least three checkouts.
        self.assertGreaterEqual(hook["timeout"], 3 * committed["timeout"])


if __name__ == "__main__":
    unittest.main()
