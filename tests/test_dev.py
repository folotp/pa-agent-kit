"""Tests of the core dispatcher (harness/dev).

They run the real script in subprocesses with a hand-built environment, because the suite itself
runs under `mise exec` (DEV_UNDER_MISE is set and PATH is already pinned). They need mise and the
pinned tools: `./dev setup` first. Fixtures are disposable directories; nothing touches the repo.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gh_stub import signed_out_gh, write_gh
from repo_fixtures import agent_identity, clone_local, copy_core, install_macos_grep

ROOT = Path(__file__).resolve().parent.parent
AGENT = agent_identity()  # who the pre-push hook lets push
MINIMAL_PATH = "/usr/bin:/bin"
MISE_LOCATIONS = ("/opt/homebrew/bin/mise", "/usr/local/bin/mise")


def clean_env(hooks="harness/githooks", **extra):
    """Environment of a hook or scheduled job: minimal PATH, no DEV_UNDER_MISE.

    MISE_* and TMPDIR are passed through so that a sandboxed or relocated mise state still works.
    With `hooks`, git sees core.hooksPath = `hooks` through its environment entries, as after
    `./dev setup`, so these tests do not depend on how the clone running them was set up;
    HooksTest covers the hooks themselves, from a fresh clone.
    """
    env = {"HOME": os.environ["HOME"], "PATH": MINIMAL_PATH}
    for name, value in os.environ.items():
        if name.startswith("MISE_") or name == "TMPDIR":
            env[name] = value
    if hooks:
        env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=hooks)
    env.update(extra)
    return env


def run_dev(cwd, *args, env=None):
    return subprocess.run(
        [str(Path(cwd) / "dev"), *args],
        cwd=cwd,
        env=env if env is not None else clean_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )


class FixtureRepo:
    """A copy of the dispatcher with its own harness.toml, in a trusted temporary directory."""

    def __init__(self, test, harness_toml):
        self.dir = Path(tempfile.mkdtemp(prefix="dev-test.")).resolve()
        test.addCleanup(shutil.rmtree, self.dir, True)
        copy_core(self.dir)
        for name in ("mise.toml", "mise.lock"):
            shutil.copy2(ROOT / name, self.dir / name)
        (self.dir / "harness.toml").write_text(harness_toml)
        self.env = clean_env(MISE_TRUSTED_CONFIG_PATHS=str(self.dir))
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.dir)], check=True, env=self.env)


class DispatcherTest(unittest.TestCase):
    def test_worktree_and_setup_preflight(self):
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\n')
        destination = fixture.dir / "destination"
        result = run_dev(fixture.dir, "preflight", "worktree", str(destination), "feat/new", env=fixture.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(destination.exists())
        self.assertFalse((fixture.dir / ".git/worktrees").exists())
        destination.touch()
        blocked = run_dev(fixture.dir, "preflight", "worktree", str(destination), "feat/new", env=fixture.env)
        self.assertIn("destination already exists", blocked.stderr)
        (fixture.dir / ".git/config.lock").touch()
        self.assertEqual(run_dev(fixture.dir, "preflight", "setup", env=fixture.env).returncode, 0)
        result = run_dev(fixture.dir, "setup", env=clean_env(hooks=None))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("existing Git config lock", result.stderr)

    def test_worktree_preflight_blocked_by_read_only_metadata_changes_nothing(self):
        """Issue #191: the agent sandbox keeps `.git/worktrees` read-only. The preflight refuses
        before `git worktree add -b` could leave its branch behind, and points at the procedure:
        create outside the sandbox, then enter the worktree so its git writes run in the sandbox."""
        if os.geteuid() == 0:
            self.skipTest("root ignores the read-only directory that stands in for the sandbox")
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\n')
        metadata = fixture.dir / ".git/worktrees"
        metadata.mkdir()
        metadata.chmod(0o555)
        self.addCleanup(metadata.chmod, 0o755)
        blocked = run_dev(fixture.dir, "preflight", "worktree", str(fixture.dir / "destination"), "feat/new", env=fixture.env)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("worktree metadata requires writes", blocked.stderr)
        self.assertIn("Worktrees in the agent sandbox", blocked.stderr)
        self.assertIn("EnterWorktree with its path", blocked.stderr)
        self.assertEqual(list(metadata.iterdir()), [])

    def test_worktree_preflight_names_the_attach_command_for_a_leftover_branch(self):
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\n')
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(fixture.dir)]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "base"], check=True, env=fixture.env)
        subprocess.run([*git, "branch", "feat/new"], check=True, env=fixture.env)
        blocked = run_dev(fixture.dir, "preflight", "worktree", str(fixture.dir / "destination"), "feat/new", env=fixture.env)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("branch already exists: feat/new", blocked.stderr)
        self.assertIn("git worktree add DEST feat/new", blocked.stderr)

    def test_declared_endpoint_blocks_only_online_checks(self):
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\ncheck = "echo offline-ok"\n'
                              '[checks]\nprovider = "echo unexpected"\nlater = "echo later"\n'
                              '[check_endpoints]\nprovider = "https://registry.example.invalid/discovery"\n')
        binary = fixture.dir / "bin"
        binary.mkdir()
        curl = binary / "curl"
        curl.write_text("#!/bin/sh\nexit 6\n")
        curl.chmod(0o755)
        env = dict(fixture.env, PATH=str(binary) + ":" + fixture.env["PATH"])
        offline = run_dev(fixture.dir, "check", env=env)
        self.assertEqual(offline.returncode, 0, offline.stderr)
        full = run_dev(fixture.dir, "ci", env=env)
        self.assertNotEqual(full.returncode, 0)
        self.assertIn("offline-ok", full.stdout)
        self.assertIn("provider needs https://registry.example.invalid/discovery", full.stdout)
        self.assertIn("pending: provider,later", full.stdout)
        self.assertNotIn("== later", full.stdout)

    def test_check_under_minimal_path_uses_mise_tools(self):
        """The fail-closed path of report 2.4: a hook's PATH still reaches the pinned tools."""
        result = run_dev(ROOT, "check")
        self.assertEqual(result.returncode, 0, result.stderr)
        for tool in ("python3", "shellcheck", "actionlint"):
            line = next(l for l in result.stdout.splitlines() if l.startswith(tool))
            self.assertIn("/installs/", line)
        # Report 2.4: each tool's resolved version, not only its path (Codex C23).
        versions = dict(l.split()[:2] for l in result.stdout.splitlines() if l.split() and l.split()[0] in ("python3", "shellcheck", "actionlint"))
        mise_toml = (ROOT / "mise.toml").read_text()
        for tool, pinned in (("python3", "python"), ("shellcheck", "shellcheck"), ("actionlint", "actionlint")):
            self.assertIn(f'{pinned} = "{versions[tool]}"', mise_toml)

    def test_check_commands_run_with_pipefail(self):
        """Codex C11: a failure early in a pipeline is not hidden by the last command."""
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\ncheck = "false | true"\n[checks]\na = "false | true"\n')
        self.assertIn("check failed: false | true", run_dev(fixture.dir, "check", env=fixture.env).stderr)
        self.assertIn("check failed: false | true", run_dev(fixture.dir, "ci", env=fixture.env).stderr)

    def test_a_check_never_reaches_the_repository_of_the_hook_that_started_it(self):
        # Issue #446: with a linked worktree's GIT_DIR, `git init <directory>` made the shared repository bare.
        toml = ('profile = "plugin"\ntools = ["python3"]\n%s\n[checks]\n%s\n')
        command = 'c%d = "git init -q new-%d && test -d new-%d/.git"'
        fixture = FixtureRepo(self, toml % ((command % (1, 1, 1)).replace("c1", "check"), command % (2, 2, 2)))

        def git(*args):
            subprocess.run(["git", *args], cwd=fixture.dir, check=True, env=fixture.env, capture_output=True)

        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null",
            "commit", "-qm", "fixture")
        linked = fixture.dir / "linked"
        git("worktree", "add", "-q", str(linked))
        shared = (fixture.dir / ".git/config").read_text()
        env = dict(fixture.env, GIT_DIR=str(fixture.dir / ".git/worktrees/linked"),
                   GIT_INDEX_FILE=str(fixture.dir / ".git/worktrees/linked/index"),
                   MISE_TRUSTED_CONFIG_PATHS="%s:%s" % (fixture.dir, linked))
        for verb in ("check", "ci"):  # what pre-commit and pre-push run
            with self.subTest(verb):
                for made in linked.glob("new-*"):
                    shutil.rmtree(made)
                result = run_dev(linked, verb, env=env)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((fixture.dir / ".git/config").read_text(), shared)

    def test_x_runs_the_pinned_python(self):
        result = run_dev(ROOT, "x", "python3", "-c", "import sys; print(sys.version_info[:2])")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "(3, 13)")

    def test_commands_alias_works_without_project_configuration(self):
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\n')
        (fixture.dir / "harness.toml").unlink()
        (fixture.dir / "AGENTS.md").write_text("Run /dev-update-local-repo.\n")
        result = run_dev(fixture.dir, "commands", env=fixture.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Repository agent workflows", result.stdout)
        result = run_dev(fixture.dir, "commands", "check-docs", "AGENTS.md", env=fixture.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("check-docs: OK (1 files)", result.stdout)

    def test_workshop_shim_runs_with_bash_and_no_path_prefix(self):
        result = subprocess.run(["bash", "dev", "x", "printf", "%s", "workshop"], cwd=ROOT, env=clean_env(),
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "workshop")

    @unittest.skipUnless(any(os.access(p, os.X_OK) for p in MISE_LOCATIONS), "mise not in a fixed location")
    def test_only_opted_in_verbs_ignore_a_mise_earlier_on_path(self):
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\nfixed_mise_verbs = ["plan"]\n'
                              '[verbs]\nplan = "echo fixed"\nordinary = "echo ordinary"\n')
        fake = fixture.dir / "mise"
        fake.write_text("#!/bin/sh\necho fake mise invoked >&2\nexit 85\n")
        fake.chmod(0o755)
        env = {**fixture.env, "PATH": f"{fixture.dir}{os.pathsep}{fixture.env['PATH']}"}
        protected = run_dev(fixture.dir, "plan", env=env)
        self.assertEqual(protected.returncode, 0, protected.stderr)
        self.assertEqual(protected.stdout.strip(), "fixed")
        ordinary = run_dev(fixture.dir, "ordinary", env=env)
        self.assertEqual(ordinary.returncode, 85, ordinary.stderr)
        self.assertIn("fake mise invoked", ordinary.stderr)

    def test_preset_marker_does_not_bypass_verification(self):
        env = clean_env(DEV_UNDER_MISE="1", MISE_TRUSTED_CONFIG_PATHS=str(ROOT))
        result = run_dev(ROOT, "check", env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, r"resolved outside mise|not found under mise")

    def test_tool_outside_mise_is_refused(self):
        fixture = FixtureRepo(
            self,
            'profile = "plugin"\ntools = ["python3", "ls"]\n[checks]\nnone = "true"\n',
        )
        result = run_dev(fixture.dir, "check", env=fixture.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ls resolved outside mise", result.stderr)

    def test_ci_runs_checks_in_order_and_stops_at_the_first_failure(self):
        fixture = FixtureRepo(
            self,
            'profile = "plugin"\ntools = ["python3"]\n[checks]\n'
            'first = "echo one"\nsecond = "exit 3"\nthird = "echo three"\n',
        )
        result = run_dev(fixture.dir, "ci", env=fixture.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("== first", result.stdout)
        self.assertIn("== second", result.stdout)
        self.assertNotIn("== third", result.stdout)
        self.assertIn("check failed: second", result.stderr)
        self.assertNotIn("ci: OK", result.stdout)

    def test_ci_reports_ok_when_every_check_passes(self):
        fixture = FixtureRepo(
            self,
            'profile = "plugin"\ntools = ["python3"]\n[checks]\nfirst = "true"\n',
        )
        result = run_dev(fixture.dir, "ci", env=fixture.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ci: OK", result.stdout)
        self.assertEqual(result.stdout.count("check-docs: OK"), 1)
        self.assertEqual(result.stdout.count("done: list --check passed"), 1)

    def test_ci_rejects_a_missing_operator_handoff_before_repo_checks(self):
        fixture = FixtureRepo(
            self,
            'profile = "plugin"\ntools = ["python3"]\n[checks]\nfirst = "true"\n',
        )
        (fixture.dir / "AGENTS.md").write_text("Run \x60git pull\x60.\n")
        result = run_dev(fixture.dir, "ci", env=fixture.env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("AGENTS.md:1: operator step", result.stdout)
        self.assertIn("core operator documentation check failed", result.stderr)
        self.assertNotIn("== first", result.stdout)

    def test_ci_checks_configured_operator_doc_directories(self):
        fixture = FixtureRepo(
            self,
            'profile = "plugin"\ntools = ["python3"]\noperator_docs = ["docs/runbooks"]\n'
            '[checks]\nfirst = "true"\n',
        )
        docs = fixture.dir / "docs/runbooks"
        docs.mkdir(parents=True)
        (docs / "recovery.md").write_text("Run \x60git pull\x60.\n")
        result = run_dev(fixture.dir, "ci", env=fixture.env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("docs/runbooks/recovery.md:1: operator step", result.stdout)
        self.assertNotIn("== first", result.stdout)

    def test_unsupported_harness_toml_is_refused(self):
        cases = {
            "unsupported table": 'profile = "plugin"\ntools = ["python3"]\n[other]\n',
            "unknown key": 'profile = "plugin"\ntools = ["python3"]\nextra = "x"\n',
            "unsupported value": 'profile = "plugin"\ntools = ["python3"]\n[checks]\na = 3\n',
            "unsupported line": 'profile = "plugin"\nnot toml\n',
            "a check is a string": 'profile = "plugin"\ntools = ["python3"]\n[checks]\na = ["x"]\n',
            # Codex C12: nothing that would silently drop or split a check.
            "blank value: a": 'profile = "plugin"\ntools = ["python3"]\n[checks]\na = "  "\n',
            "blank array item, or whitespace in one: tools": 'profile = "plugin"\ntools = ["python3", ""]\n',
            "or whitespace in one: tools": 'profile = "plugin"\ntools = ["python3", "a b"]\n',
            "key given twice: a": 'profile = "plugin"\ntools = ["python3"]\n[checks]\na = "true"\na = "false"\n',
            "fixed_mise_verbs names an undeclared verb: typo": 'profile = "plugin"\ntools = ["python3"]\nfixed_mise_verbs = ["typo"]\n',
        }
        for message, text in cases.items():
            with self.subTest(message):
                fixture = FixtureRepo(self, text)
                result = run_dev(fixture.dir, "check", env=fixture.env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_missing_profile_and_tools_are_refused(self):
        for text, message in (
            ('tools = ["python3"]\n', "profile is missing"),
            ('profile = "plugin"\n', "tools is empty"),
        ):
            with self.subTest(message):
                fixture = FixtureRepo(self, text)
                result = run_dev(fixture.dir, "check", env=fixture.env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_unknown_verb_prints_usage(self):
        result = run_dev(ROOT, "frobnicate")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("usage: ./dev setup | check | ci | commands [args…] | update-local-repo", result.stderr)

    @unittest.skipIf(
        any(os.access(p, os.X_OK) for p in MISE_LOCATIONS),
        "mise is installed in a location the dispatcher searches",
    )
    def test_missing_mise_is_a_one_line_refusal(self):
        home = Path(tempfile.mkdtemp(prefix="dev-home."))
        self.addCleanup(shutil.rmtree, home, True)
        result = run_dev(ROOT, "check", env={"HOME": str(home), "PATH": MINIMAL_PATH})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("mise not found", result.stderr)

    def tools_beside(self, checkout):
        """The tools folder that the cloud setup script leaves beside a checkout."""
        tools = Path(f"{checkout}-tools")
        self.addCleanup(shutil.rmtree, tools, True)
        (tools / "bin").mkdir(parents=True)
        (tools / "env.sh").write_text("")
        (tools / "bin" / "mise").write_text("#!/bin/sh\n")
        (tools / "bin" / "mise").chmod(0o755)
        return tools

    def test_only_a_tools_folder_with_mise_is_offered_to_source(self):
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\n')
        ask = ["bash", "-c", 'source "$1"; beside_tools_env "$2"', "bash", str(ROOT / "harness" / "lib" / "mise.sh")]
        offered = lambda: subprocess.run([*ask, str(fixture.dir)], capture_output=True, text=True).stdout
        self.assertEqual(offered(), "")
        tools = self.tools_beside(fixture.dir)
        self.assertEqual(offered(), f"{tools}/env.sh\n")
        worktree = Path(tempfile.mkdtemp(prefix="dev-worktree.")).resolve() / "task"
        self.addCleanup(shutil.rmtree, worktree.parent, True)
        git = ["git", "-C", str(fixture.dir), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        for args in (["commit", "-q", "--allow-empty", "-m", "start"], ["worktree", "add", "-q", str(worktree)]):
            subprocess.run([*git, *args], check=True, env=fixture.env)
        from_worktree = subprocess.run([*ask, str(worktree)], capture_output=True, text=True, env=fixture.env)
        self.assertEqual(from_worktree.stdout, f"{tools}/env.sh\n")
        (tools / "bin" / "mise").unlink()
        self.assertEqual(offered(), "")

    @unittest.skipIf(
        any(os.access(p, os.X_OK) for p in MISE_LOCATIONS),
        "mise is installed in a location the dispatcher searches",
    )
    def test_missing_mise_with_tools_beside_the_checkout_names_the_file_to_source(self):
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\n')
        tools = self.tools_beside(fixture.dir)
        home = Path(tempfile.mkdtemp(prefix="dev-home."))
        self.addCleanup(shutil.rmtree, home, True)
        result = run_dev(fixture.dir, "check", env={"HOME": str(home), "PATH": MINIMAL_PATH})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"source {tools}/env.sh", result.stderr)
        self.assertNotIn("official installer", result.stderr)


class VerbsAndCheckTest(unittest.TestCase):
    """The repository's own verbs ([verbs]) and its offline `check` command (harness.toml)."""

    HEAD = 'profile = "plugin"\ntools = ["python3"]\n'

    def test_verb_runs_under_mise_and_receives_its_arguments_verbatim(self):
        fixture = FixtureRepo(
            self, self.HEAD + '[checks]\nnone = "true"\n[verbs]\nshow = "printf \'<%s>\'"\n'
        )
        result = run_dev(fixture.dir, "show", "a b", "$HOME;x", env=fixture.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "<a b><$HOME;x>")

    def test_verb_exit_status_is_the_commands(self):
        fixture = FixtureRepo(self, self.HEAD + '[verbs]\nfail = "exit 7"\n')
        self.assertEqual(run_dev(fixture.dir, "fail", env=fixture.env).returncode, 7)

    def test_undeclared_verb_prints_usage(self):
        fixture = FixtureRepo(self, self.HEAD + '[verbs]\nshow = "true"\n')
        result = run_dev(fixture.dir, "other", env=fixture.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("usage: ./dev", result.stderr)

    def test_reserved_verb_names_and_non_strings_are_refused(self):
        for text, message in (
            (self.HEAD + '[verbs]\nci = "true"\n', "verb name is reserved: ci"),
            (self.HEAD + '[verbs]\nx = "true"\n', "verb name is reserved: x"),
            (self.HEAD + '[verbs]\nfoo = ["a"]\n', "a verb is a string"),
        ):
            with self.subTest(message):
                fixture = FixtureRepo(self, text)
                result = run_dev(fixture.dir, "check", env=fixture.env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_check_runs_the_repository_command_and_fails_with_it(self):
        ok = FixtureRepo(self, self.HEAD + 'check = "echo OFFLINE-CHECK-RAN"\n')
        result = run_dev(ok.dir, "check", env=ok.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OFFLINE-CHECK-RAN", result.stdout)
        bad = FixtureRepo(self, self.HEAD + 'check = "exit 5"\n')
        result = run_dev(bad.dir, "check", env=bad.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("check failed: exit 5", result.stderr)

    def test_ci_runs_the_check_command_before_the_checks(self):
        fixture = FixtureRepo(
            self, self.HEAD + 'check = "echo OFFLINE-CHECK-RAN"\n[checks]\nfirst = "echo one"\n'
        )
        result = run_dev(fixture.dir, "ci", env=fixture.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(result.stdout.index("OFFLINE-CHECK-RAN"), result.stdout.index("== first"))


class CoreChecksTest(unittest.TestCase):
    """`./dev check` and `./dev ci` run the core's repository checks (24g D1); each check's own
    cases are in its test (pins: tests/test_workflows.py)."""

    TOML = 'profile = "plugin"\ntools = ["python3"]\n[checks]\nfirst = "echo one"\n'
    SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"

    def fixture_with_workflow(self, uses):
        fixture = FixtureRepo(self, self.TOML)
        workflow = fixture.dir / ".github" / "workflows" / "ci.yml"
        workflow.parent.mkdir(parents=True)
        workflow.write_text(f"jobs:\n  a:\n    steps:\n      - uses: {uses}\n")
        shutil.copy2(ROOT / "harness" / "templates" / "dependabot.yml", fixture.dir / ".github" / "dependabot.yml")
        return fixture

    def test_an_unbound_guard_fails_check_without_github(self):
        fixture = FixtureRepo(self, self.TOML)
        (fixture.dir / ".codex" / "hooks.json").write_text('{"hooks": {}}\n')
        result = run_dev(fixture.dir, "check", env=fixture.env)
        self.assertEqual(result.returncode, 1)
        self.assertIn(".codex/hooks.json does not call the core guard: merge the PreToolUse entry of harness/bindings/.codex/hooks.json", result.stdout)
        self.assertIn("core checks failed: bindings", result.stderr)

    def test_a_hand_edited_policy_binding_fails_dev_check(self):
        fixture = FixtureRepo(self, self.TOML)
        clean = run_dev(fixture.dir, "check", env=fixture.env)
        self.assertEqual(clean.returncode, 0, clean.stderr)
        with (fixture.dir / ".codex/rules/github.rules").open("a") as output:
            output.write("# hand edit\n")
        result = run_dev(fixture.dir, "check", env=fixture.env)
        self.assertEqual(result.returncode, 1)
        self.assertIn(".codex/rules/github.rules: GitHub policy drift", result.stderr)
        self.assertIn("core checks failed: github-policy", result.stderr)

    def test_a_missing_dependabot_file_fails_check(self):
        fixture = self.fixture_with_workflow(f"actions/checkout@{self.SHA}")
        (fixture.dir / ".github" / "dependabot.yml").unlink()
        result = run_dev(fixture.dir, "check", env=fixture.env)
        self.assertEqual(result.returncode, 1)
        self.assertIn(".github/dependabot.yml is missing: copy harness/templates/dependabot.yml there", result.stdout)
        self.assertIn("core checks failed: dependabot", result.stderr)

    def test_an_unpinned_action_fails_check_and_ci(self):
        fixture = self.fixture_with_workflow("actions/checkout@v4")
        for verb in ("check", "ci"):
            with self.subTest(verb):
                result = run_dev(fixture.dir, verb, env=fixture.env)
                self.assertEqual(result.returncode, 1)
                self.assertIn(".github/workflows/ci.yml:4: actions/checkout@v4 is not pinned", result.stdout)
                self.assertIn("core checks failed: pins", result.stderr)

    def test_pinned_actions_pass(self):
        fixture = self.fixture_with_workflow(f"actions/checkout@{self.SHA} # v7.0.1")
        for verb in ("check", "ci"):
            with self.subTest(verb):
                result = run_dev(fixture.dir, verb, env=fixture.env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("core-checks  ok", result.stdout)


class OutputRuleTest(unittest.TestCase):
    """24i's output rule (24g I3): every verb ends with `done:`, `left for PA:` and `next:`, on
    success (stdout) and on refusal (stderr), naming a /dev- command or the exact command."""

    TOML = 'profile = "plugin"\ntools = ["python3"]\n[checks]\nfirst = "echo one"\n'

    def last_three(self, text):
        last = text.splitlines()[-3:]
        self.assertEqual([line.split(":", 1)[0] for line in last], ["done", "left for PA", "next"], text)
        return [line.split(": ", 1)[1] for line in last]

    def test_check_and_ci_end_with_the_next_step(self):
        fixture = FixtureRepo(self, self.TOML)
        result = run_dev(fixture.dir, "check", env=fixture.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.last_three(result.stdout), ["./dev check passed", "nothing", "commit; ./dev ci before pushing (/dev-run-ci-locally)"])
        result = run_dev(fixture.dir, "ci", env=fixture.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        done, left, next_step = self.last_three(result.stdout)
        self.assertEqual((done, left), ("./dev ci passed", "nothing"))
        self.assertIn("git push origin HEAD:refs/heads/<branch>", next_step)

    def test_refusals_end_with_the_next_step(self):
        fixture = FixtureRepo(self, self.TOML)
        cases = (
            (("frobnicate",), fixture.env, "/dev-help"),
            (("check",), clean_env(hooks=None, MISE_TRUSTED_CONFIG_PATHS=str(fixture.dir)), f'cd "{fixture.dir}" && ./dev setup'),
        )
        for args, env, expected in cases:
            with self.subTest(args):
                result = run_dev(fixture.dir, *args, env=env)
                self.assertEqual(result.returncode, 1)
                done, _, next_step = self.last_three(result.stderr)
                self.assertEqual(done, "refused; nothing changed")
                self.assertIn(expected, next_step)
        (fixture.dir / ".codex" / "hooks.json").write_text("{}\n")
        result = run_dev(fixture.dir, "check", env=fixture.env)
        self.assertIn("then ./dev check", self.last_three(result.stderr)[2])


class HooksTest(unittest.TestCase):
    """The core's git hooks (finding K14), from a fresh clone: `./dev check` names `./dev setup`
    until it ran; setup sets core.hooksPath; pre-commit runs `./dev check`; pre-push refuses main
    and master, then runs the repository's own `.githooks/pre-push` with the same ref lines."""

    def git(self, cwd, *args, check=True):
        return subprocess.run(
            ["git", "-c", f"user.name={AGENT[0]}", "-c", f"user.email={AGENT[1]}", "-C", str(cwd), *args],
            env=self.env, capture_output=True, text=True, timeout=120, check=check,
        )

    def setUp(self):
        source = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\ncheck = "echo CHECK-RAN"\n')
        own = source.dir / ".githooks" / "pre-push"
        own.parent.mkdir()
        own.write_text('#!/bin/sh\ncat >"$(git rev-parse --show-toplevel)/../own-hook.out"\n')
        own.chmod(0o755)
        self.dir = Path(tempfile.mkdtemp(prefix="dev-hooks."))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.clone = self.dir / "clone"
        self.env = clean_env(hooks=False, MISE_TRUSTED_CONFIG_PATHS=f"{source.dir}:{self.clone}")
        self.git(source.dir, "init", "-q", "-b", "main")
        self.git(source.dir, "add", "-A")
        self.git(source.dir, "commit", "-q", "-m", "fixture")
        clone_local(self.git, self.dir, source.dir, self.dir / "origin.git", bare=True)
        clone_local(self.git, self.dir, self.dir / "origin.git", self.clone)

    def test_terminal_step_from_arbitrary_linked_worktree_returns_to_primary(self):
        primary = self.dir / 'primary "$repo"'
        self.clone.rename(primary)
        linked = self.dir / "another checkout"
        self.git(primary, "worktree", "add", "--detach", str(linked))
        script = 'source "$1/harness/lib/ending.sh"; terminal_step "$1" "pwd -P"'
        for checkout in (primary, linked):
            with self.subTest(checkout=checkout):
                command = subprocess.check_output(["bash", "-c", script, "bash", str(checkout)],
                                                  env=self.env, text=True)
                location = subprocess.check_output(["bash", "-c", command], cwd=linked,
                                                   env=self.env, text=True)
                self.assertEqual(location.rstrip("\n"), str(primary.resolve()))

    def test_fresh_clone_check_names_setup(self):
        result = run_dev(self.clone, "check", env=self.env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("git hooks are not the core's (core.hooksPath is 'unset', not 'harness/githooks'): run setup in your own terminal", result.stderr)

    def test_setup_installs_the_hooks_and_they_run(self):
        result = run_dev(self.clone, "setup", env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hooks        harness/githooks", result.stdout)
        self.assertEqual(self.git(self.clone, "config", "--get", "core.hooksPath").stdout.strip(), "harness/githooks")
        (self.clone / "a.txt").write_text("a\n")
        self.git(self.clone, "add", "a.txt")
        commit = self.git(self.clone, "commit", "-m", "change")
        self.assertIn("CHECK-RAN", commit.stdout + commit.stderr)
        for branch in ("main", "master"):
            with self.subTest(branch):
                push = self.git(self.clone, "push", "origin", f"HEAD:refs/heads/{branch}", check=False)
                self.assertNotEqual(push.returncode, 0)
                self.assertIn(f"pre-push: refused: push to {branch}", push.stderr)
        self.assertFalse((self.dir / "own-hook.out").exists())
        push = self.git(self.clone, "push", "origin", "HEAD:refs/heads/feature", check=False)
        self.assertEqual(push.returncode, 0, push.stderr)
        self.assertIn("refs/heads/feature", (self.dir / "own-hook.out").read_text())

    def test_setup_refuses_inactive_git_hooks(self):
        for name in ("pre-push", "pre-commit"):
            hook = self.clone / "harness/githooks" / name
            hook.chmod(0o644)
            result = run_dev(self.clone, "setup", env=self.env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("inactive hook", result.stderr)
            hook.chmod(0o755)

    def test_check_refuses_hooks_pointing_elsewhere(self):
        self.git(self.clone, "config", "core.hooksPath", "/elsewhere/hooks")
        result = run_dev(self.clone, "check", env=self.env)
        self.assertIn("core.hooksPath is '/elsewhere/hooks'", result.stderr)

    def test_setup_removes_a_hooks_path_that_the_worktrees_own_config_sets(self):
        """Issue #476: a worktree's config.worktree wins over the shared config, and `git worktree
        add` copies it, so setup must remove it rather than only write the shared value."""
        self.assertEqual(run_dev(self.clone, "setup", env=self.env).returncode, 0)
        linked = self.dir / "linked worktree"
        self.git(self.clone, "worktree", "add", "--detach", str(linked))
        self.git(self.clone, "config", "extensions.worktreeConfig", "true")
        wrong = str(self.clone / "harness/githooks")
        self.git(linked, "config", "--worktree", "core.hooksPath", wrong)

        # What /dev-status offers PA: the worktree itself while it overrides, else the primary.
        script = 'source "$1/harness/lib/ending.sh"; hooks_setup_step "$1" harness/githooks'
        for checkout, target in ((linked, linked), (self.clone, self.clone)):
            step = subprocess.check_output(["bash", "-c", script, "bash", str(checkout.resolve())],
                                           env=self.env, text=True)
            self.assertEqual(step, f'cd "{target.resolve()}" && ./dev setup')

        refused = run_dev(linked, "check", env=self.env)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(f"this worktree's own config sets core.hooksPath to '{wrong}'", refused.stderr)
        self.assertIn(f'cd "{linked.resolve()}" && ./dev setup', refused.stderr)

        result = run_dev(linked, "setup", env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("removed this worktree's own core.hooksPath", result.stdout)
        scoped = self.git(linked, "config", "--show-scope", "--get-all", "core.hooksPath").stdout
        self.assertEqual(scoped, "local\tharness/githooks\n")


class UpdateLocalRepoTest(unittest.TestCase):
    """`./dev update-local-repo` (24i row I5d), from a clone of a bare origin: refuses, changing
    nothing, on a dirty main checkout, on local commits origin lacks, or off main; fast-forwards,
    runs setup, prunes through the prune script only with a GitHub login, asks for a restart only when
    agent files changed, and says "already up to date" on a second run."""

    def git(self, cwd, *args, check=True):
        return subprocess.run(
            ["git", "-c", f"user.name={AGENT[0]}", "-c", f"user.email={AGENT[1]}", "-C", str(cwd), *args],
            env=self.env, capture_output=True, text=True, timeout=120, check=check,
        )

    def setUp(self):
        source = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\n')
        # A stand-in for the prune script: the wiring is tested here, the script in its own file.
        stub = source.dir / "harness" / "git-prune-merged.sh"
        stub.write_text('#!/bin/sh\necho "prune-stub $*"\necho "done: pruned 1: feat/x"\necho "left for PA: nothing"\necho "next: /dev-status"\n')
        stub.chmod(0o755)
        self.dir = Path(tempfile.mkdtemp(prefix="dev-update."))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.clone = self.dir / "clone"
        self.other = self.dir / "other"
        self.env = clean_env(MISE_TRUSTED_CONFIG_PATHS=f"{source.dir}:{self.clone}",
                             PATH=f"{signed_out_gh(self.dir / 'signed-out')}:{MINIMAL_PATH}")
        self.git(source.dir, "init", "-q", "-b", "main")
        self.git(source.dir, "add", "-A")
        self.git(source.dir, "commit", "-q", "-m", "fixture")
        clone_local(self.git, self.dir, source.dir, self.dir / "origin.git", bare=True)
        clone_local(self.git, self.dir, self.dir / "origin.git", self.clone)
        clone_local(self.git, self.dir, self.dir / "origin.git", self.other)

    def upstream_commit(self, path="notes.txt"):
        target = self.other / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(target.read_text() + "x\n" if target.exists() else "x\n")
        self.git(self.other, "add", "-A")
        self.git(self.other, "commit", "-q", "-m", f"upstream {path}")
        # The stand-in for GitHub's merge: pushed without the core hooks, which refuse main.
        subprocess.run(["git", "-C", str(self.other), "push", "-q", "origin", "HEAD:refs/heads/main"],
                       env=clean_env(hooks=False), check=True, capture_output=True)

    def update(self, **extra):
        return run_dev(self.clone, "update-local-repo", env={**self.env, **extra})

    def update_prune_fixture(self):
        # Local bare origin stands in for GitHub even though prune sees a GitHub URL.
        url = "https://github.com/example/fixture.git"
        self.git(self.clone, "remote", "set-url", "origin", url)
        self.git(self.clone, "config", f"url.{self.dir / 'origin.git'}.insteadOf", url)
        # git remote get-url expands rewrites; only the stub's diagnostic URL uses the GitHub form.
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        shim = bin_dir / "git"
        shim.write_text(f'#!/bin/sh\nif [ "$*" = "remote get-url origin" ]; then echo {url}; exit; fi\nexec /usr/bin/git "$@"\n')
        shim.chmod(0o755)
        write_gh(bin_dir, '[ "$2" = graphql ] || exit 0\nprintf "MERGED feature 7 %s %s\\n" "$MERGED_TIP" "$MERGED_TIP"\n')
        script = self.clone / "harness/git-prune-merged.sh"
        shutil.copy2(ROOT / "harness/git-prune-merged.sh", script)
        self.git(self.clone, "add", str(script))
        self.git(self.clone, "commit", "-qm", "use actual prune")
        # Publish only into the disposable bare fixture, making its main the update source.
        self.git(self.dir / "origin.git", "fetch", str(self.clone), "main:main")
        wt = self.dir / "feature"
        self.git(self.clone, "worktree", "add", "-qb", "feature", str(wt))
        (self.clone / ".git/info/exclude").write_text("local-note.txt\n.DS_Store\n.venv/\n")
        params = {"PATH": str(bin_dir) + ":" + self.env["PATH"],
                  "MERGED_TIP": self.git(self.clone, "rev-parse", "feature").stdout.strip()}
        return wt, params

    def test_update_preserves_ignored_marker_and_reports_incomplete_prune(self):
        wt, params = self.update_prune_fixture()
        marker = wt / "local-note.txt"
        marker.write_text("kept\n")
        result = self.update(**params)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("setup passed; cleanup incomplete", result.stdout)
        self.assertEqual(marker.read_text(), "kept\n")
        self.assertEqual(self.git(self.clone, "rev-parse", "--verify", "feature").returncode, 0)

    def test_update_prunes_merged_worktree_with_verified_artifacts(self):
        wt, params = self.update_prune_fixture()
        (wt / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(wt / ".venv")],
                       check=True, capture_output=True, timeout=45)
        result = self.update(**params)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("setup passed; branches: pruned 1: feature", result.stdout)
        self.assertFalse(wt.exists())
        self.assertNotEqual(self.git(self.clone, "rev-parse", "--verify", "feature", check=False).returncode, 0)

    def test_update_prunes_an_ancestor_of_main_that_never_had_a_pull_request(self):
        wt, params = self.update_prune_fixture()
        for path in (self.clone / ".git/refs/heads/feature", self.clone / ".git/worktrees/feature/HEAD"):
            os.utime(path, (0, 0))  # past the window in which --all leaves a new checkout alone
        gh = Path(params["PATH"].split(":")[0]) / "gh"
        gh.write_text("#!/bin/sh\n")  # GitHub knows no pull request
        result = self.update(**params)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("pruned feature (no commits beyond origin/main)", result.stdout)
        self.assertFalse(wt.exists())

    def test_a_blocked_worktree_removal_ends_with_the_terminal_command(self):
        """The agent sandbox refuses `git worktree remove`: the verb relays the prune script's
        command for PA's terminal instead of /dev-delete-merged-branches, which would fail the same way."""
        wt, params = self.update_prune_fixture()
        shim = Path(params["PATH"].split(":")[0]) / "git"
        shim.write_text(shim.read_text().replace(
            "exec /usr/bin/git", 'case " $* " in *" worktree remove "*) exit 1 ;; esac\nexec /usr/bin/git'))
        result = self.update(**params)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(wt.is_dir())
        lines = result.stdout.splitlines()
        self.assertIn("cleanup incomplete", lines[-3])
        self.assertTrue(lines[-2].startswith("left for PA: run the cleanup in your own terminal"), lines[-2])
        self.assertTrue(lines[-1].startswith('next: cd "'), lines[-1])
        self.assertTrue(lines[-1].endswith(" && harness/git-prune-merged.sh feature"), lines[-1])

    def test_incomplete_recovery_relays_inspection_instead_of_another_prune(self):
        renamed = self.clone.with_name("primary\ncheckout")
        self.clone.rename(renamed)
        self.clone = renamed
        wt, params = self.update_prune_fixture()
        shim = Path(params["PATH"].split(":")[0]) / "git"
        shim.write_text(shim.read_text().replace(
            "exec /usr/bin/git",
            'if [ "$1 $2" = "worktree remove" ]; then mv "$3" "$3.saved"; exit 1; fi\nexec /usr/bin/git'))
        result = self.update(**params)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertIn("inspect incomplete worktree recovery", lines[-2])
        self.assertTrue(lines[-1].endswith(" && git worktree list --porcelain"), lines[-1])
        self.assertNotIn("\n", lines[-1])
        command = lines[-1].removeprefix("next: ")
        inspection = subprocess.run(["bash", "-c", command], env=self.env, capture_output=True, text=True)
        self.assertEqual(inspection.returncode, 0, inspection.stderr)
        self.assertIn("refs/heads/feature", inspection.stdout)
        self.assertNotIn("git-prune-merged.sh", lines[-1])
        self.assertFalse(wt.exists())
        self.assertEqual(self.git(self.clone, "rev-parse", "feature").returncode, 0)

    def test_fast_forward_setup_and_idempotence(self):
        self.upstream_commit()
        stale = "refs/remotes/origin/deleted-on-github"
        self.git(self.clone, "update-ref", stale, "main")
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("update-local-repo: main fast-forwarded", result.stdout)
        self.assertNotIn(stale, self.git(self.clone, "for-each-ref", "refs/remotes/").stdout)
        self.assertIn("update-local-repo: ./dev setup passed", result.stdout)
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD").stdout, self.git(self.other, "rev-parse", "HEAD").stdout)
        lines = result.stdout.splitlines()
        self.assertTrue(lines[-3].endswith("merged branches not checked (no GitHub login)"))
        self.assertEqual(lines[-2], "left for PA: nothing")
        self.assertEqual(lines[-1], "next: /dev-delete-merged-branches --all, once gh api user works")
        again = self.update()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("update-local-repo: already up to date", again.stdout)

    def test_repository_check_is_reused_only_for_the_commit_it_passed_on(self):
        """Issue #355: a run that changes nothing must not repeat the repository's own check."""
        log = self.dir / "check.log"
        config = self.other / "harness.toml"
        config.write_text(config.read_text().replace(
            "tools =", f"check = \"echo ran >> '{log}'; test ! -e '{self.dir}/broken'\"\ntools ="))
        self.upstream_commit()
        log.unlink()  # the upstream clone's own pre-commit hook ran the check too

        def runs():
            return len(log.read_text().splitlines()) if log.exists() else 0

        (self.dir / "broken").touch()
        self.assertNotEqual(self.update().returncode, 0)
        self.assertEqual(runs(), 1)
        # Already up to date, but the check never passed here: a failure is not forgotten.
        self.assertNotEqual(self.update().returncode, 0)
        self.assertEqual(runs(), 2)
        (self.dir / "broken").unlink()
        result = self.update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("not repeated", result.stdout)
        self.assertRegex(result.stdout, r"update-local-repo: timing: fetch and fast-forward \d+s, setup \d+s\n")
        self.assertEqual(runs(), 3)
        again = self.update()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("./dev setup passed (repository check not repeated: it passed at ", again.stdout)
        self.assertEqual(runs(), 3)
        # An edit that an index flag hides from `git status` is not a clean checkout.
        self.git(self.clone, "update-index", "--assume-unchanged", "harness.toml")
        self.assertNotIn("not repeated", self.update().stdout)
        self.assertEqual(runs(), 4)
        self.git(self.clone, "update-index", "--no-assume-unchanged", "harness.toml")
        log.write_text("ran\n" * 3)
        # An explicit check never skips, and its failure makes the next update check again.
        (self.dir / "broken").touch()
        self.assertNotEqual(run_dev(self.clone, "check", env=self.env).returncode, 0)
        self.assertEqual(runs(), 4)
        self.assertNotEqual(self.update().returncode, 0)
        self.assertEqual(runs(), 5)
        (self.dir / "broken").unlink()
        # A new commit is checked.
        self.upstream_commit()
        log.unlink()
        self.assertEqual(self.update().returncode, 0)
        self.assertEqual(runs(), 1)
        # The core checks still run on an unchanged commit.
        self.git(self.clone, "config", "core.hooksPath", "elsewhere")
        env = clean_env(hooks=False, DEV_REUSE_CHECK="1",
                        MISE_TRUSTED_CONFIG_PATHS=self.env["MISE_TRUSTED_CONFIG_PATHS"])
        refused = run_dev(self.clone, "check", env=env)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("git hooks are not the core's", refused.stderr)

    def test_prunes_with_a_github_login_and_asks_for_a_restart_after_agent_files_change(self):
        self.upstream_commit("AGENTS.md")
        result = self.update(PATH=f"{write_gh(self.dir / 'signed-in', 'echo folotp-agent')}:{self.env['PATH']}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("prune-stub --all", result.stdout)
        lines = result.stdout.splitlines()
        self.assertTrue(lines[-3].endswith("setup passed; branches: pruned 1: feat/x"), lines[-3])
        self.assertTrue(lines[-2].startswith("left for PA: restart the agent session"))
        self.assertEqual(lines[-1], "next: /dev-status")

    def test_a_refused_fast_forward_restores_main_and_ends_with_the_terminal_command(self):
        """Issue #184: the agent sandbox refuses to replace a protected path part-way through the
        fast-forward. git exits non-zero with HEAD unchanged but has already written the other
        incoming paths, so the verb puts them back (a dirty main checkout would make PA's rerun
        refuse) and ends with the whole verb for PA's terminal, not with itself."""
        if os.geteuid() == 0:
            self.skipTest("root ignores the read-only directory that stands in for the sandbox")
        self.upstream_commit("b-modified.txt")
        self.upstream_commit("a-locked/f.txt")
        self.assertEqual(self.update().returncode, 0)
        modified = (self.clone / "b-modified.txt").read_text()
        for path in ("b-modified.txt", "a-locked/f.txt", "c-added.txt"):
            self.upstream_commit(path)
        locked = self.clone / "a-locked"
        locked.chmod(0o555)
        self.addCleanup(locked.chmod, 0o755)
        before = self.git(self.clone, "rev-parse", "HEAD").stdout
        result = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD").stdout, before)
        self.assertEqual(self.git(self.clone, "status", "--porcelain").stdout, "")
        self.assertEqual((self.clone / "b-modified.txt").read_text(), modified)
        self.assertFalse((self.clone / "c-added.txt").exists())
        lines = result.stderr.splitlines()
        self.assertIn("fast-forward refused", lines[-3])
        self.assertIn(f"main is back at {before[:7]}", lines[-3])
        self.assertTrue(lines[-2].startswith("left for PA: run the update in your own terminal"), lines[-2])
        self.assertTrue(lines[-1].startswith('next: cd "'), lines[-1])
        self.assertTrue(lines[-1].endswith(" && ./dev update-local-repo"), lines[-1])
        # PA's terminal can write the path: the same verb now fast-forwards.
        locked.chmod(0o755)
        again = self.update()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("update-local-repo: main fast-forwarded", again.stdout)

    def test_a_fast_forward_failing_for_another_reason_keeps_the_plain_ending(self):
        self.upstream_commit()
        shim_dir = self.dir / "bin"
        shim_dir.mkdir()
        shim = shim_dir / "git"
        shim.write_text('#!/bin/sh\ncase " $* " in *" merge --ff-only "*) echo "fatal: not possible" >&2; exit 1 ;; esac\nexec /usr/bin/git "$@"\n')
        shim.chmod(0o755)
        result = self.update(PATH=f"{shim_dir}:{self.env['PATH']}")
        self.assertNotEqual(result.returncode, 0)
        lines = result.stderr.splitlines()
        self.assertEqual(lines[-3], "done: fetch complete; fast-forward failed")
        self.assertEqual(lines[-1], "next: /dev-update-local-repo")
        # Nor do the caller's GREP_OPTIONS, which macOS's grep applies, make it a sandbox refusal (#480).
        install_macos_grep(shim_dir)
        result = self.update(PATH=f"{shim_dir}:{self.env['PATH']}", GREP_OPTIONS="-v")
        self.assertIn("done: fetch complete; fast-forward failed", result.stderr)

    def test_a_read_only_main_checkout_is_refused_before_the_fetch(self):
        """Issue #195: a Claude Code session that has entered a linked worktree can write only
        there, so the whole main checkout is read-only to it. The verb refuses before fetching,
        names that reason rather than protected agent paths (#184), and ends with PA's terminal."""
        if os.geteuid() == 0:
            self.skipTest("root ignores the read-only directory that stands in for the sandbox")
        self.upstream_commit()
        before = self.git(self.clone, "rev-parse", "HEAD", "origin/main").stdout
        self.clone.chmod(0o555)
        self.addCleanup(self.clone.chmod, 0o755)
        result = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot write the main checkout", result.stderr)
        self.assertNotIn("fast-forward refused", result.stderr)
        self.assertEqual(self.git(self.clone, "rev-parse", "HEAD", "origin/main").stdout, before)
        lines = result.stderr.splitlines()
        self.assertEqual(lines[-3], "done: refused; nothing changed")
        self.assertTrue(lines[-2].startswith("left for PA: run the update in your own terminal"), lines[-2])
        self.assertTrue(lines[-1].endswith(" && ./dev update-local-repo"), lines[-1])
        # Writable again (PA's terminal, or the session back in the main checkout): it updates.
        self.clone.chmod(0o755)
        again = self.update()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("update-local-repo: main fast-forwarded", again.stdout)

    def test_refusals_change_nothing(self):
        self.upstream_commit()
        before = self.git(self.clone, "rev-parse", "HEAD").stdout
        (self.clone / "scratch.txt").write_text("x\n")
        result = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("has uncommitted or untracked files", result.stderr)
        self.assertIn("done: refused; nothing changed", result.stderr)
        (self.clone / "scratch.txt").unlink()
        self.git(self.clone, "commit", "-q", "--allow-empty", "-m", "local only")
        result = self.update()
        self.assertIn("local main has 1 commit(s) that origin/main lacks", result.stderr)
        self.git(self.clone, "reset", "-q", "--hard", before.strip())
        self.git(self.clone, "switch", "-q", "-c", "feat/y")
        result = self.update()
        self.assertIn("is not on main", result.stderr)
        self.assertEqual(self.git(self.clone, "rev-parse", "main").stdout, before)

    def mise_stub(self):
        """A mise whose `install` always fails, as in the agent sandbox, which refuses the shim
        rebuild that `mise install` does even when nothing is missing (issue #164). Its dry run
        answers DEV_TEST_DRY_RUN_RC (0: nothing to install); every other command is the real mise.
        Returns the environment additions and the file that records each install."""
        real = next((c for c in (shutil.which("mise"), *MISE_LOCATIONS, str(Path.home() / ".local/bin/mise"))
                     if c and os.access(c, os.X_OK)), None)
        if real is None:
            self.skipTest("mise not found")
        bin_dir = self.dir / "mise-stub"
        bin_dir.mkdir()
        log = self.dir / "mise-install.log"
        stub = bin_dir / "mise"
        stub.write_text(f'''#!/bin/sh
case " $* " in
  *" install "*)
    case " $* " in *" --dry-run-code "*) exit "${{DEV_TEST_DRY_RUN_RC:-0}}" ;; esac
    echo "install $*" >> "{log}"
    echo "mise ERROR failed to rebuild user shims" >&2
    exit 1 ;;
esac
exec "{real}" "$@"
''')
        stub.chmod(0o755)
        return {"PATH": f"{bin_dir}:{self.env['PATH']}"}, log

    def test_setup_with_every_tool_installed_installs_nothing_and_update_reaches_the_prune(self):
        params, log = self.mise_stub()
        setup = run_dev(self.clone, "setup", env={**self.env, **params})
        self.assertEqual(setup.returncode, 0, setup.stderr)
        self.assertIn("setup: every locked tool is installed", setup.stdout)
        write_gh(self.dir / "mise-stub", "echo folotp-agent")
        result = self.update(**params)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("update-local-repo: ./dev setup passed", result.stdout)
        self.assertIn("prune-stub --all", result.stdout)
        self.assertFalse(log.exists(), "mise install ran although nothing was missing")

    def test_a_failed_install_names_pas_terminal_and_the_exact_command(self):
        params, log = self.mise_stub()
        params["DEV_TEST_DRY_RUN_RC"] = "1"
        setup = run_dev(self.clone, "setup", env={**self.env, **params})
        self.assertNotEqual(setup.returncode, 0)
        lines = setup.stderr.splitlines()
        self.assertEqual(lines[-3], "done: locked tool installation failed")
        self.assertTrue(lines[-2].startswith("left for PA: run setup in your own terminal"), lines[-2])
        self.assertTrue(lines[-1].startswith('next: cd "') and lines[-1].endswith('" && ./dev setup'), lines[-1])
        # Run as the verb, setup's own `./dev setup` ending gives way to the whole verb in PA's terminal.
        result = self.update(**params)
        self.assertNotEqual(result.returncode, 0)
        lines = result.stderr.splitlines()
        self.assertIn("mise ERROR failed to rebuild user shims", result.stderr)
        self.assertTrue(lines[-3].endswith("setup failed: locked tool installation failed; cleanup pending"), lines[-3])
        self.assertTrue(lines[-2].startswith("left for PA: run the update in your own terminal"), lines[-2])
        self.assertTrue(lines[-1].startswith('next: cd "'), lines[-1])
        self.assertTrue(lines[-1].endswith('" && ./dev update-local-repo'), lines[-1])
        self.assertEqual([line for line in lines if line.startswith("next: ")], [lines[-1]])
        self.assertTrue(log.exists())


@unittest.skipUnless(sys.platform == "darwin", "the temp file of a here-document is macOS /bin/bash 3.2's")
class ReadOnlyTempTest(unittest.TestCase):
    """Issue #158: `./dev` runs where neither /tmp, /var/tmp nor the checkout can be written, as in
    the agent sandbox in a linked worktree. bash 3.2 puts a here-document's temp file there (never in
    TMPDIR), so a heredoc on a parsing path stopped `./dev` before any check."""

    def command_prefix(self):
        """How to run a command with /tmp and /var/tmp read-only: directly when this suite already
        runs in such a sandbox, else under sandbox-exec; skips when neither is available."""
        probe = Path("/tmp") / f"dev-test-probe.{os.getpid()}"
        try:
            probe.touch()
            probe.unlink()
        except OSError:
            return []
        profile = '(version 1)(allow default)(deny file-write* (subpath "/private/tmp") (subpath "/private/var/tmp"))'
        sandbox = ["/usr/bin/sandbox-exec", "-p", profile]
        try:
            usable = subprocess.run([*sandbox, "/usr/bin/true"], capture_output=True, timeout=30).returncode == 0
        except OSError:
            usable = False
        if not usable:
            self.skipTest("cannot make /tmp read-only for a child process here")
        return sandbox

    def test_parsing_paths_run_without_a_writable_temp_directory(self):
        fixture = FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\ncheck = "echo offline-ok"\n'
                              '[checks]\nlater = "echo later-ok"\n[verbs]\nhello = "echo hello-ok"\n')
        # A skill, so that the command index reads skill front matter (another parsing path).
        skill = fixture.dir / ".agents" / "skills" / "fixture-workflow"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: fixture-workflow\ndescription: Runs the fixture workflow.\n---\n\nBody.\n")
        prefix = self.command_prefix()
        # The last place bash 3.2 tries is the current directory, which ./dev sets to the checkout.
        fixture.dir.chmod(0o555)
        self.addCleanup(fixture.dir.chmod, 0o755)
        for args, expected in ((["check"], "./dev check passed"), (["ci"], "later-ok"),
                               (["hello"], "hello-ok"), (["commands"], "Runs the fixture workflow.")):
            with self.subTest(args=args):
                result = subprocess.run([*prefix, str(fixture.dir / "dev"), *args], cwd=fixture.dir,
                                        env=fixture.env, capture_output=True, text=True, timeout=120)
                self.assertNotIn("here document", result.stderr)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(expected, result.stdout)


if __name__ == "__main__":
    unittest.main()
