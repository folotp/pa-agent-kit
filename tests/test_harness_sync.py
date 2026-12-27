"""Tests of harness/harness-sync, the script behind /dev-harness-sync (24g row I5i).

A bare repository stands in for the public workshop (HARNESS_WORKSHOP_URL points at it), holding a
copy of this repository's core and sync script under several harness-vX.Y tags; another bare
repository is the consumer's origin; a stub `gh` records the PR it is asked to open. Nothing
touches this repository or the network.
"""

import json
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from gh_stub import SIGNED_IN, write_gh
from repo_fixtures import install_macos_grep

ROOT = Path(__file__).resolve().parent.parent
TAGS = ("harness-v0.1", "harness-v0.2", "harness-v0.9", "harness-v0.10")
GH_STUB = "#!/usr/bin/env bash\n" + SIGNED_IN + """printf '%s\\n' "$*" >> "$GH_LOG"
[ "${GH_FAIL:-0}" = 1 ] && { echo "gh: stub failure" >&2; exit 1; }
echo "https://github.com/example/consumer/pull/7"
"""


class HarnessSyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="harness-sync-test.")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {
            "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}",
            "HOME": str(self.tmp / "home"),
            "TMPDIR": str(self.tmp / "t"),
            "GH_LOG": str(self.tmp / "gh.log"),
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        for d in ("bin", "home", "t"):
            (self.tmp / d).mkdir()
        gh = self.tmp / "bin" / "gh"
        gh.write_text(GH_STUB)
        gh.chmod(0o755)

        # The workshop: this repository's core and sync script, one commit per tag, in a bare repository.
        src = self.tmp / "workshop-src"
        shutil.copytree(ROOT / "harness", src / "harness", ignore=shutil.ignore_patterns("__pycache__"))
        (src / "tools" / "sync").mkdir(parents=True)
        shutil.copy2(ROOT / "tools" / "sync" / "sync.py", src / "tools" / "sync" / "sync.py")
        (src / "harness/templates/dev").write_text(
            '#!/bin/sh\n[ "${GH_CONFIG_DIR:-}" = /var/empty ] && [ -z "${GH_TOKEN:-}" ] && [ "$1" != "${BLOCK_GATE:-}" ]\n')
        self.git(src, "init", "-q", "-b", "main")
        for tag in TAGS:
            (src / "release").write_text(tag + "\n")
            self.git(src, "add", "-A")
            self.git(src, "commit", "-q", "-m", tag)
            self.git(src, "tag", tag)
        self.git(src, "tag", "harness-vX")  # not a core tag: never chosen as the newest
        self.workshop = self.tmp / "workshop.git"
        self.git(self.tmp, "init", "-q", "--bare", str(self.workshop))
        self.git(src, "push", "-q", str(self.workshop), "main", "--tags")
        self.env["HARNESS_WORKSHOP_URL"] = f"file://{self.workshop}"

        # The consumer: at core harness-v0.1, its main on a bare origin.
        self.origin = self.tmp / "origin.git"
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.consumer = self.tmp / "consumer with space"
        (self.consumer / ".harness").mkdir(parents=True)
        shutil.copytree(ROOT / "harness" / "lib", self.consumer / ".harness" / "lib")
        shutil.copy2(ROOT / "harness" / "harness-sync", self.consumer / ".harness" / "harness-sync")
        (self.consumer / ".harness" / "VERSION").write_text("core harness-v0.1\ncommit 0\n")
        (self.consumer / "README.md").write_text("consumer\n")
        shutil.copy2(ROOT / "harness/agent-identity", self.consumer / ".harness/agent-identity")
        self.git(self.consumer, "init", "-q", "-b", "main")
        self.git(self.consumer, "config", "core.hooksPath", ".harness/githooks")
        self.git(self.consumer, "add", "-A")
        self.git(self.consumer, "commit", "-q", "-m", "init")
        self.git(self.consumer, "remote", "add", "origin", str(self.origin))
        self.git(self.consumer, "push", "-q", "origin", "main")

    def git(self, cwd, *args):
        return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                              env=self.env, check=True).stdout

    def run_sync(self, *args, cwd=None, script=None, **extra_env):
        return subprocess.run([str(script or self.consumer / ".harness" / "harness-sync"), *args],
                              cwd=cwd or self.consumer, capture_output=True, text=True,
                              env={**self.env, **extra_env})

    def origin_file(self, branch, path):
        return self.git(self.origin, "show", f"{branch}:{path}")

    def assert_ending(self, result, done_prefix):
        lines = (result.stdout + result.stderr).strip().splitlines()
        self.assertTrue(lines[-3].startswith("done: " + done_prefix), lines[-3:])
        self.assertTrue(lines[-2].startswith("left for PA: "), lines[-3:])
        self.assertTrue(lines[-1].startswith("next: "), lines[-3:])
        return lines[-1]

    def assert_no_leftovers(self):
        self.assertEqual(len(self.git(self.consumer, "worktree", "list").splitlines()), 1)
        # Apple tooling may populate its own cache in the isolated TMPDIR.
        self.assertEqual([p for p in (self.tmp / "t").iterdir() if p.name != "xcrun_db"], [])

    def test_trust_and_retry_reuses_the_detached_preflight_worktree(self):
        self.env["MISE_PARANOID"] = "1"
        mise = shutil.which("mise") or "/opt/homebrew/bin/mise"
        config = self.consumer / "mise.toml"
        config.write_text('[env]\nHARNESS_TRUST_FIXTURE = "1"\n')
        self.git(self.consumer, "add", "mise.toml")
        self.git(self.consumer, "commit", "-qm", "consumer mise config")
        self.git(self.consumer, "push", "-q", "origin", "main")
        subprocess.run([mise, "trust", str(config)], cwd=self.consumer, env=self.env, check=True,
                       capture_output=True)
        failed = self.run_sync("harness-v0.2")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("mise trust", failed.stderr)
        retained = Path(self.env["HOME"]) / "Developer/Worktrees" / self.consumer.name / "harness-sync-harness-v0.2"
        self.assertEqual(self.git(retained, "branch", "--show-current"), "")
        metadata = self.git(retained, "rev-parse", "--absolute-git-dir")
        retry = self.assert_ending(failed, "the sync").removeprefix("next: ")
        subprocess.run([mise, "trust", str(retained / "mise.toml")], cwd=retained, env=self.env,
                       check=True, capture_output=True)
        # A local edit must survive a refused retry.
        scratch = retained / "local-work"
        scratch.touch()
        blocked = subprocess.run(["/bin/bash", "-c", retry], cwd=self.tmp, env=self.env, capture_output=True, text=True)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("retained checkout or origin/main changed", blocked.stderr)
        self.assertEqual(self.git(retained, "rev-parse", "--absolute-git-dir"), metadata)
        scratch.unlink()
        resumed = subprocess.run(["/bin/bash", "-c", retry], cwd=self.tmp, env=self.env, capture_output=True, text=True)
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assert_no_leftovers()

    def commit_workshop(self, message, push="HEAD:main"):
        """Add an untagged commit to the workshop and return its id."""
        src = self.tmp / "workshop-src"
        self.git(src, "commit", "-q", "--allow-empty", "-m", message)
        self.git(src, "push", "-q", str(self.workshop), push)
        return self.git(src, "rev-parse", "HEAD").strip()

    def write_version(self, core, commit="0"):
        (self.consumer / ".harness/VERSION").write_text(f"core {core}\ncommit {commit}\n")

    def install(self, core):
        """Record an installed core on the consumer's origin/main; `core` is also its commit."""
        self.write_version(core, core)
        self.git(self.consumer, "commit", "-qam", f"core {core}")
        self.git(self.consumer, "push", "-q", "origin", "main")

    def newer(self, **extra_env):
        result = self.run_sync("--newer", **extra_env)
        return result.returncode, result.stdout

    def test_newer_prints_the_highest_number_and_only_above_a_tagged_core(self):
        for core, printed in (("harness-v0.1", "harness-v0.10\n"), ("harness-v0.9", "harness-v0.10\n"),
                              ("harness-v0.10", ""), ("harness-v1.0", "")):
            self.write_version(core)
            self.assertEqual(self.newer(), (0, printed), core)

    def test_newer_compares_an_untagged_core_by_history(self):
        src = self.tmp / "workshop-src"
        before = self.git(src, "rev-parse", "harness-v0.9^{commit}").strip()
        tagged = self.git(src, "rev-parse", "harness-v0.10^{commit}").strip()
        past = self.commit_workshop("past the newest tag")
        self.git(src, "switch", "-q", "-c", "side", "harness-v0.9")
        aside = self.commit_workshop("never merged", push="HEAD:side")
        for commit, expected in ((before, (0, "harness-v0.10\n")), (tagged, (0, "")), (past, (0, "")),
                                 (aside, (1, "")), ("f" * 40, (1, ""))):
            self.write_version(commit, commit)
            self.assertEqual(self.newer(), expected, commit)
        self.assertEqual([p for p in (self.tmp / "t").iterdir() if p.name != "xcrun_db"], [])

    def test_newer_fails_when_it_cannot_tell(self):
        self.assertEqual(self.newer(HARNESS_WORKSHOP_URL=f"file://{self.tmp}/none.git"), (1, ""))
        result = self.run_sync("--newer", str(self.tmp / "no-checkout"))
        self.assertEqual((result.returncode, result.stdout), (1, ""))

    def test_newer_offers_the_newest_tag_to_a_checkout_without_a_core(self):
        (self.consumer / ".harness/VERSION").unlink()
        self.assertEqual(self.newer(), (0, "harness-v0.10\n"))

    def test_the_default_never_downgrades_an_untagged_core(self):
        past = self.commit_workshop("past the newest tag")
        self.install(past)
        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.assert_ending(result, "nothing changed: no core tag newer"), "next: /dev-status")
        self.assertFalse((self.tmp / "gh.log").exists())
        self.assert_no_leftovers()

    def test_the_default_refuses_what_it_cannot_compare_and_a_named_tag_still_installs(self):
        self.install("f" * 40)
        refused = self.run_sync("--keep-root", "dev")
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("cannot tell whether harness-v0.10 is newer", refused.stderr)
        self.assertIn("/dev-harness-sync harness-v0.10 --keep-root dev", self.assert_ending(refused, "refused"))
        self.assert_no_leftovers()
        named = self.run_sync("harness-v0.10")
        self.assertEqual(named.returncode, 0, named.stdout + named.stderr)

    def test_syncs_the_newest_tag_from_origin_main_without_touching_the_checkout(self):
        # The checkout is on another branch with an uncommitted file: the sync must not care.
        self.git(self.consumer, "switch", "-q", "-c", "feat/elsewhere")
        (self.consumer / "wip.txt").write_text("work in progress\n")
        main = self.git(self.consumer, "rev-parse", "main").strip()

        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        branch = "harness-sync/harness-v0.10"
        self.assertTrue(self.origin_file(branch, ".harness/VERSION").startswith("core harness-v0.10\n"))
        self.assertEqual(self.origin_file(branch, ".harness/harness-sync"), (ROOT / "harness" / "harness-sync").read_text())
        self.assertEqual(self.git(self.origin, "rev-parse", f"{branch}^").strip(), main)
        self.assertIn(f"api -X POST repos/{{owner}}/{{repo}}/pulls -f head={branch} -f base=main "
                      "-f title=chore: sync harness core harness-v0.10", (self.tmp / "gh.log").read_text())
        self.assertIn("https://github.com/example/consumer/pull/7", result.stdout)
        self.assertEqual(self.assert_ending(result, "core harness-v0.10 committed"), "next: after PA's merge, /dev-update-local-repo")
        self.assertEqual(self.git(self.consumer, "branch", "--show-current").strip(), "feat/elsewhere")
        self.assertEqual((self.consumer / "wip.txt").read_text(), "work in progress\n")
        self.assertEqual(self.git(self.consumer, "status", "--porcelain").strip(), "?? wip.txt")
        self.assert_no_leftovers()

    def test_sync_preserves_consumer_review_guidelines_without_a_duplicate_heading(self):
        prefix = "# Consumer instructions\n\n"
        old_shared = (
            "<!-- harness:shared:begin -->\n"
            "## Shared block\n\n"
            "- Shared rule.\n"
            "## Review guidelines\n\n"
            "Old shared review rules.\n"
            "<!-- harness:shared:end -->\n"
        )
        suffix = "\n## Review guidelines\n\nKeep consumer review rules.\n"
        (self.consumer / "AGENTS.md").write_text(prefix + old_shared + suffix)
        self.git(self.consumer, "add", "AGENTS.md")
        self.git(self.consumer, "commit", "-qm", "consumer review guidelines")
        self.git(self.consumer, "push", "-q", "origin", "main")

        result = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        synced = self.origin_file("harness-sync/harness-v0.10", "AGENTS.md")
        self.assertIn("\n\n## Harness review guidelines\n\n", synced)
        self.assertEqual(synced.splitlines().count("## Review guidelines"), 1)
        shared = (ROOT / "harness/templates/AGENTS.shared.md").read_text()
        self.assertEqual(synced, prefix + shared + suffix)

    def test_older_tag_cannot_publish_without_consumer_ci(self):
        src = self.tmp / "workshop-src"
        engine = src / "tools/sync/sync.py"
        engine.write_text("import sys\nsys.exit(2)\n")
        self.git(src, "commit", "-qam", "historical installer without publication protocol")
        self.git(src, "tag", "harness-v0.11")
        self.git(src, "push", str(self.workshop), "refs/tags/harness-v0.11")
        result = self.run_sync("harness-v0.11")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("predates consumer CI verification", result.stderr)
        self.assertEqual(self.git(self.origin, "branch", "--list", "harness-sync/*"), "")
        self.assert_no_leftovers()

    def test_a_named_tag(self):
        result = self.run_sync("harness-v0.2")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.origin_file("harness-sync/harness-v0.2", ".harness/VERSION").startswith("core harness-v0.2\n"))

    def test_explicitly_keeps_custom_consumer_files_in_the_pr(self):
        custom = {"CLAUDE.md": "@AGENTS.md\nConsumer notes.\n",
                  ".claude/settings.json": '{"hooks": {}}\n'}
        for name, content in custom.items():
            path = self.consumer / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(content)
        self.git(self.consumer, "add", "-A")
        self.git(self.consumer, "commit", "-qm", "custom root files")
        self.git(self.consumer, "push", "-q", "origin", "main")

        refused = self.run_sync("harness-v0.2", "--keep-root", "CLAUDE.md")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(".claude/settings.json: verify the core guard hook", refused.stderr)
        self.assertFalse((self.tmp / "gh.log").exists())

        result = self.run_sync("--keep-root", "CLAUDE.md", "--keep-root", ".claude/settings.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        branch = "harness-sync/harness-v0.10"
        self.assertEqual(self.origin_file(branch, "CLAUDE.md"), custom["CLAUDE.md"])
        # A kept binding keeps its own entries and gains the core guard entry it lacked (#127).
        self.assertEqual(json.loads(self.origin_file(branch, ".claude/settings.json")),
                         json.loads((ROOT / "harness/bindings/.claude/settings.json").read_text()))
        pr_body = (self.tmp / "gh.log").read_text()
        for name in custom:
            self.assertIn(f"`{name}` DIFFERS", pr_body)
        self.assertIn("`.claude/settings.json`: the core guard entry", pr_body)
        self.assert_no_leftovers()

    def test_root_file_equal_to_the_previous_template_is_updated_in_the_pr(self):
        """#126 through the launcher: the previous template is read from origin/main's .harness."""
        templates = self.consumer / ".harness/templates"
        templates.mkdir()
        (templates / "CLAUDE.md").write_text("@AGENTS.md\nAn older stub.\n")
        (self.consumer / "CLAUDE.md").write_text("@AGENTS.md\nAn older stub.\n")
        self.git(self.consumer, "add", "-A")
        self.git(self.consumer, "commit", "-qm", "older core stub")
        self.git(self.consumer, "push", "-q", "origin", "main")
        result = self.run_sync("harness-v0.2")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.origin_file("harness-sync/harness-v0.2", "CLAUDE.md"),
                         (ROOT / "harness/templates/CLAUDE.md").read_text())
        self.assertIn("`CLAUDE.md` updated to the core template", (self.tmp / "gh.log").read_text())

    def test_already_at_the_tag_changes_nothing(self):
        result = self.run_sync("harness-v0.1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_ending(result, "nothing changed: already at core harness-v0.1")
        self.assertFalse((self.tmp / "gh.log").exists())
        self.assertEqual(self.git(self.origin, "branch", "--list", "harness-sync/*"), "")

    def test_worktree_creation_refusal_names_sandbox(self):
        stub = self.tmp / "bin/git"
        git_path = shutil.which("git")
        stub.write_text('#!/bin/sh\nif [ "$1 $2" = "worktree add" ]; then exit 1; fi\n'
                        f'exec "{git_path}" "$@"\n')
        stub.chmod(0o755)
        result = self.run_sync("harness-v0.2")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("If the sandbox refused git worktree add", result.stderr)
        self.assertFalse((self.tmp / "gh.log").exists())

    def test_requires_the_agent_account_before_contacting_the_consumer_origin(self):
        for login, reason in (("", "no GitHub login"), ("someone", "gh acts as someone")):
            with self.subTest(login=login):
                result = self.run_sync("harness-v0.2", GH_LOGIN=login)
                self.assertEqual(result.returncode, 1)
                self.assertIn(reason, result.stderr)
                self.assertIn("/dev-harness-sync harness-v0.2", self.assert_ending(result, "refused"))
                self.assertFalse((self.consumer / ".git/FETCH_HEAD").exists())

    def test_checks_the_synced_version_on_origin_main(self):
        # A feature branch's VERSION must never suppress the PR main still needs.
        self.git(self.consumer, "switch", "-qc", "feature")
        (self.consumer / ".harness/VERSION").write_text("core harness-v0.2\n")
        result = self.run_sync("harness-v0.2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PR opened", result.stdout)

    def test_the_callers_grep_options_do_not_change_which_tags_count(self):
        # macOS's grep applies GREP_OPTIONS (#480).
        install_macos_grep(self.tmp / "bin")
        for options in ("-v", "-x"):
            with self.subTest(options=options):
                result = self.run_sync("v1", GREP_OPTIONS=options)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("is not a core tag", result.stderr)
                self.assertEqual(self.newer(GREP_OPTIONS=options), (0, "harness-v0.10\n"))

    def test_refusals_change_nothing(self):
        cases = [
            (("harness-v7.7",), 1, "could not be fetched"),
            (("v1",), 2, "is not a core tag"),
            (("harness-v0.2", "extra"), 2, "usage:"),
            (("--keep-root",), 2, "usage:"),
            (("--newer", ".", "dev"), 2, "usage:"),
            (("--bogus",), 2, "usage:"),
        ]
        for args, code, reason in cases:
            with self.subTest(args=args):
                result = self.run_sync(*args)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertIn(reason, result.stderr)
                self.assert_ending(result, "refused; nothing changed")
                self.assert_no_leftovers()
        self.assertFalse((self.tmp / "gh.log").exists())
        self.assertEqual(self.git(self.origin, "branch", "--list", "harness-sync/*"), "")

    def test_the_workshop_names_dev_sync(self):
        workshop = self.tmp / "ws"
        (workshop / "harness").mkdir(parents=True)
        shutil.copytree(ROOT / "harness" / "lib", workshop / "harness" / "lib")
        shutil.copy2(ROOT / "harness" / "harness-sync", workshop / "harness" / "harness-sync")
        self.git(workshop, "init", "-q", "-b", "main")
        result = self.run_sync(cwd=workshop, script=workshop / "harness" / "harness-sync")
        self.assertEqual(result.returncode, 1)
        self.assertIn("./dev sync <tag> <consumer-checkout> --pr", self.assert_ending(result, "refused"))

    def test_outside_a_repository(self):
        outside = self.tmp / "plain"
        outside.mkdir()
        result = self.run_sync(cwd=outside)
        self.assertEqual(result.returncode, 1)
        self.assertIn("not inside a git repository", result.stderr)

    def test_blocked_consumer_gates_resume_without_publishing_early(self):
        for gate in ("check", "ci"):
            with self.subTest(gate=gate):
                result = self.run_sync("harness-v0.2", BLOCK_GATE=gate)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"consumer ./dev {gate} exited", result.stderr)
                self.assertEqual(self.git(self.origin, "branch", "--list", "harness-sync/*"), "")
                self.assertFalse((self.tmp / "gh.log").exists())
                command = result.stderr.split("next: ")[-1].strip()
                resumed = subprocess.run(["/bin/bash", "-c", command], cwd=self.tmp,
                                         env=self.env, capture_output=True, text=True)
                self.assertEqual(resumed.returncode, 0, resumed.stderr)
                self.assert_no_leftovers()
                if gate == "check":
                    self.setUp()

    def test_resume_recognizes_pr_already_created_for_candidate(self):
        result = self.run_sync("harness-v0.2", GH_FAIL="1")
        args = shlex.split(result.stderr.split(" --resume ")[-1])
        head = self.git(self.origin, "rev-parse", "refs/heads/harness-sync/harness-v0.2").strip()
        existing = [{"head": {"sha": head}, "state": "open", "merged_at": None, "html_url": "fixture/pr/7"}]
        write_gh(self.tmp / "bin", SIGNED_IN + f"[ \"$3\" = GET ] || exit 2\necho '{json.dumps(existing)}'\n")
        resumed = self.run_sync("--resume", *args)
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("fixture/pr/7", resumed.stdout)
        self.assert_no_leftovers()

    def test_a_failed_pr_is_reported_and_cleaned_up(self):
        result = self.run_sync("harness-v0.2", GH_FAIL="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("opening the PR failed", result.stderr)
        next_step = self.assert_ending(result, "the sync to core harness-v0.2 failed")
        args = shlex.split(next_step.split(" --resume ", 1)[1])
        write_gh(self.tmp / "bin", SIGNED_IN + 'case "$2 $3" in "-X GET") echo "[]" ;; *) echo created ;; esac\n')
        resumed = self.run_sync("--resume", *args)
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assert_no_leftovers()


if __name__ == "__main__":
    unittest.main()
