"""Tests of harness/commands, the index behind /dev-help and /dev-status (24g row I4).

Each test builds a consumer in a scratch directory: `.harness/` holding the index, the prune script,
conf.awk and a few skills; repository skills and commands; a scratch HOME with plugin caches and
user skills; a stub `gh`; and a bare repository standing in for the public workshop's tags.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from repo_fixtures import install_gh_graphql_stub

ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT / "harness"

# The stub answers from files named by the environment. Most hold the --jq result; for `gh api --include`
# (lib/github_http.py) $GH_REST holds one JSON answer per path under the repository, `/` written as `-`.
GH_STUB = """#!/usr/bin/env bash
[ -s "$GH_LOGIN" ] || exit 4
case "$*" in
  "api user --jq .login") cat "$GH_LOGIN" ;;
  "api graphql "*) exec "$(dirname "$0")/gh-graphql" "$@" ;;
  "api -X GET repos/example/demo/pulls -f state=open -f head=example:"*)
    head="${8#head=example:}"
    [ "$head" != "${GH_FAIL_HEAD:-}" ] || exit 1
    awk -v h="$head" '$1==h{print $2; exit}' "$GH_OPEN_HEADS" ;;
  "api --paginate repos/example/demo/pulls?state=open"*) cat "$GH_OPEN_PRS" 2>/dev/null || { echo '{"message":"Not Found"}'; exit 1; } ;;
  "api --paginate repos/example/demo/releases?"*) cat "$GH_RELEASES" 2>/dev/null || { echo '{"message":"Not Found"}'; exit 1; } ;;
  "api --hostname github.com --include --method GET /repos/example/demo/"*)
    path="${7#/repos/example/demo/}"; path="${path%%\\?*}"
    printf 'HTTP/2.0 200 OK\\r\\n\\r\\n'
    cat "$GH_REST/${path//\\//-}" ;;
  *) echo "stub gh: unexpected $*" >&2; exit 1 ;;
esac
"""


def skill(name, description="Does a thing.", extra=""):
    return f"---\nname: {name}\ndescription: {description}\n{extra}---\n\nBody.\n"


class CommandsTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="commands-test."))
        self.addCleanup(shutil.rmtree, self.work, True)
        self.home = self.work / "home"
        self.home.mkdir()
        bin_dir = self.work / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text(GH_STUB)
        (bin_dir / "gh").chmod(0o755)
        for name in ("merged", "open_prs", "open_heads", "releases"):
            (self.work / name).write_text("")
        self.env = {
            "PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(self.home),
            # Without it the scripts fall back to /tmp, which the agent sandbox refuses on macOS (#470).
            "TMPDIR": str(self.work),
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
            **install_gh_graphql_stub(bin_dir),
            "GH_MERGED_PRS": str(self.work / "merged"), "GH_OPEN_PRS": str(self.work / "open_prs"),
            "GH_OPEN_HEADS": str(self.work / "open_heads"),
            "GH_RELEASES": str(self.work / "releases"),
            "GH_REST": str(self.work / "rest"), "GH_LOGIN": str(self.work / "login"),
        }
        (self.work / "rest").mkdir()
        (self.work / "login").write_text("folotp-agent\n")
        self.repo = self.work / "repo"
        core = self.repo / ".harness"
        (core / "skills").mkdir(parents=True)
        shutil.copytree(HARNESS / "lib", core / "lib")
        for name in ("commands", "harness-sync", "git-prune-merged.sh", "git-prune-abandoned.sh", "conf.awk",
                     "agent-identity"):
            shutil.copy2(HARNESS / name, core / name)
        # The production script uses a fixed search path. In the copied fixture that
        # path names the stub; callers can still pass an unrelated PATH to the test.
        commands = core / "commands"
        fixed_path = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"
        script = commands.read_text()
        self.assertEqual(script.count(f"PATH={fixed_path}"), 1)
        commands.write_text(script.replace(f"PATH={fixed_path}", f"PATH={self.env['PATH']}"))
        self.write(".harness/skills/dev-help/SKILL.md", skill("dev-help", "Lists every dev- command."))
        self.write(".harness/skills/dev-run-ci-locally/SKILL.md",
                   skill("dev-run-ci-locally", "Runs the checks.", "metadata:\n  audience: agents\n"))
        (core / "VERSION").write_text("core harness-v1.0\ncommit 0\n")
        self.write("harness.toml", 'profile = "plugin"\ntools = ["git"]\n')
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.hooksPath", ".harness/githooks")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")
        url = "https://github.com/example/demo.git"
        self.origin = self.work / "origin.git"
        # Copy the objects: a hardlinked local clone can race the source's own pack write and git then refuses
        # with "hardlink different from source" (seen on macOS under `./dev ci`).
        self.git("clone", "-q", "--bare", "--no-hardlinks", str(self.repo), str(self.origin))
        self.git("remote", "add", "origin", url)
        self.git("config", f"url.{self.origin}.insteadOf", url)
        # Redirect Git transport to the bare fixture and keep the diagnostic GitHub URL.
        shim = bin_dir / "git"
        shim.write_text("""#!/bin/bash
if [ "$*" = "remote get-url origin" ]; then
  exec /usr/bin/git config --get remote.origin.url
fi
exec /usr/bin/git "$@"
""")
        shim.chmod(0o755)
        # The workshop's tags, in a bare repository.
        self.workshop = self.work / "workshop.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.workshop)], env=self.env, check=True)
        self.env["HARNESS_WORKSHOP_URL"] = str(self.workshop)

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def run_commands(self, *args, **extra_env):
        result = subprocess.run([str(self.repo / ".harness" / "commands"), *args], cwd=self.repo,
                                env={**self.env, **extra_env}, capture_output=True, text=True, timeout=60)
        self.out = result.stdout
        self.err = result.stderr
        self.lines = result.stdout.splitlines()
        return result.returncode

    def run_abandoned(self, *args, **extra_env):
        result = subprocess.run([str(self.repo / ".harness/git-prune-abandoned.sh"), *args],
                                cwd=self.repo, env={**self.env, **extra_env},
                                capture_output=True, text=True, timeout=60)
        self.out = result.stdout + result.stderr
        return result.returncode

    def group(self, title):
        """The lines under one heading of `list`."""
        start = self.lines.index(title) + 1
        body = []
        for line in self.lines[start:]:
            if not line.startswith("  "):
                break
            body.append(line.strip())
        return body

    # --- list

    def test_list_groups_every_place(self):
        self.write(".agents/skills/dev-repo-thing/SKILL.md", skill("dev-repo-thing", "Repository thing."))
        os.symlink("../../.harness/skills/dev-help", self.repo / ".agents/skills/dev-help")  # a core link
        self.write(".claude/commands/dev-old.md", "---\ndescription: An old command.\n---\nBody\n")
        self.write(".agents/skills/new-design/SKILL.md", skill("new-design", "Drafts a design."))
        (self.repo / ".claude/skills").mkdir()
        os.symlink("../../.agents/skills/new-design", self.repo / ".claude/skills/new-design")
        self.write(".claude/commands/run-design.md", "---\ndescription: Runs a design review.\n---\nBody\n")
        for version in ("1.0.0", "1.1.0"):  # two cached versions, one line
            p = self.home / f".claude/plugins/cache/market/tools/{version}/skills/dev-plug/SKILL.md"
            p.parent.mkdir(parents=True)
            p.write_text(skill("dev-plug", "From a plugin."))
        p = self.home / ".claude/skills/dev-mine/SKILL.md"
        p.parent.mkdir(parents=True)
        p.write_text(skill("dev-mine", "Mine."))
        self.assertEqual(self.run_commands("list"), 0)
        self.assertEqual(self.group("Core"), ["/dev-help — Lists every dev- command."])
        self.assertEqual(self.group("Used by agents"), ["/dev-run-ci-locally — Runs the checks."])
        self.assertEqual(self.group("This repository"), [
            "/dev-old — An old command.  (.claude/commands)",
            "/dev-repo-thing — Repository thing.  (.agents/skills)",
        ])
        self.assertEqual(self.group("Repository agent workflows"), [
            "/new-design — Drafts a design.  (.agents/skills)",
            "/run-design — Runs a design review.  (.claude/commands)",
        ])
        self.assertEqual(self.group("Plugins"), ["/dev-plug — From a plugin.  (plugin tools)"])
        self.assertEqual(self.group("This Mac"), ["/dev-mine — Mine.  (~/.claude/skills)"])
        self.assertEqual(self.lines[-4], "Releases, plugins, new repositories and settings drift: `/dev-help` in pa-agent-kit")
        self.assertEqual(self.lines[-3], "done: listed 6 command(s); nothing waits for PA")
        self.assertTrue(self.lines[-1].startswith("next: "))

    def test_manual_steps_link_to_the_runbook_and_skip_code_and_ignored_files(self):
        self.write(".gitignore", "docs/ignored.md\n")
        self.write("docs/ignored.md", "No command, because the ignored file is private.\n")
        self.write("docs/runbooks/recovery.md",
                   "# Recovery\n\nNo command, because recovery needs a console.\n")
        self.write("cloudflare/README.md",
                   "# Import\n\nNo command, because the import needs operator review.\n"
                   "\n~~~\nNo command, because this line is an example.\n~~~\n")
        self.assertEqual(self.run_commands("list"), 0, self.err)
        steps = self.group("Manual steps")
        self.assertEqual(len(steps), 2, steps)
        self.assertIn("(<" + str(self.repo.resolve() / "cloudflare/README.md") + ":3>)", steps[0])
        self.assertTrue(steps[0].endswith("No command, because the import needs operator review."))
        self.assertTrue(steps[1].endswith("No command, because recovery needs a console."))

    def test_docs_check_names_each_step_and_accepts_a_manual_reason(self):
        path = self.write(
            "docs/runbooks/steps.md",
            "1. Use /dev-plugin-release.\n\n"
            "   \x60\x60\x60sh\n   python3 scripts/tag-release.py example\n   \x60\x60\x60\n"
            "2. Publish using \x60gh api -F draft=" + "false\x60.\n"
            "3. For the recovery drill:\n"
            "   No command, because the drill tests the console.\n\n"
            "   ~~~sh\n   git pull\n   ~~~\n"
            "4. For the remote recovery drill:\n"
            "   ~~~sh\n   No command, because this example is inside code.\n   git pull\n   ~~~\n",
        )
        self.assertEqual(self.run_commands("check-docs", "docs"), 1)
        self.assertEqual(self.out.count("needs its /dev- command or a manual reason"), 2)
        self.assertIn("docs/runbooks/steps.md:6:", self.out)
        self.assertIn("docs/runbooks/steps.md:16:", self.out)
        self.assertIn("next: fix each finding above and rerun the docs check", self.err)
        path.write_text(path.read_text().replace("2. Publish", "2. Use /dev-plugin-release to publish")
                        .replace("4. For the remote recovery drill:", "4. Use /dev-update-local-repo."))
        self.assertEqual(self.run_commands("check-docs", "docs"), 0, self.err)
        self.assertIn("check-docs: OK (1 files)", self.out)

    def test_docs_check_reads_the_shipped_github_access_guide(self):
        """The check skips a guide it cannot find, so a rename that misses it would pass unnoticed."""
        guide = self.write(".harness/github-access.md", "1. Use /dev-help.\n")
        self.assertEqual(self.run_commands("check-docs"), 0, self.err)
        guide.write_text("1. For the recovery drill:\n   ~~~sh\n   git pull\n   ~~~\n")
        self.assertEqual(self.run_commands("check-docs"), 1)
        self.assertIn(".harness/github-access.md:3:", self.out)

    def test_unavailable_manual_source_names_the_command_to_retry(self):
        config = self.repo / "harness.toml"
        config.write_text(config.read_text() + 'operator_docs = ["missing.md"]\n')
        self.assertEqual(self.run_commands("list"), 1)
        self.assertIn("expected a Markdown file or directory in the repository: missing.md", self.err)
        self.assertEqual(self.group("Manual steps"), ["unavailable"])
        self.assertEqual(self.lines[-1], "next: fix the manual-step source above, then /dev-help")

    def test_missing_places_print_one_line(self):
        self.assertEqual(self.run_commands("list"), 0)
        self.assertEqual(self.group("Plugins"), ["none on this machine"])
        self.assertEqual(self.group("This Mac"), ["none on this machine"])
        self.assertEqual(self.group("This repository"), ["none"])

    def test_a_folded_description_is_joined(self):
        self.write(".agents/skills/dev-long/SKILL.md", "---\nname: dev-long\ndescription: >-\n  First part\n  second part.\n---\n")
        self.run_commands("list")
        self.assertIn("/dev-long — First part second part.  (.agents/skills)", self.group("This repository"))

    def test_the_workshop_has_no_pointer_line(self):
        result = subprocess.run([str(HARNESS / "commands"), "list"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("in pa-agent-kit", result.stdout)

    # --- list --check

    def test_check_passes_on_good_skills_and_one_file_through_two_links(self):
        self.write(".agents/skills/dev-repo-thing/SKILL.md", skill("dev-repo-thing"))
        (self.repo / ".claude").mkdir()
        os.symlink("../.agents/skills", self.repo / ".claude/skills")  # the workshop's directory link
        self.assertEqual(self.run_commands("list", "--check"), 0, self.out)
        self.assertEqual(self.lines[-3], "done: list --check passed: 3 command(s), no problem")

    def test_check_accepts_only_the_generated_plugins_copy_of_a_core_skill(self):
        def cached(plugin):
            path = self.home / f".claude/plugins/cache/market/{plugin}/1.0.0/skills/dev-help/SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text(skill("dev-help"))

        cached("github-issues")
        self.assertEqual(self.run_commands("list", "--check"), 0, self.out)
        cached("tools")
        self.assertEqual(self.run_commands("list", "--check"), 1)
        self.assertIn("commands: dev-help is defined twice: .harness/skills and plugin tools", self.out)

    def test_check_fails_on_each_problem(self):
        self.write(".agents/skills/dev-nodesc/SKILL.md", "---\nname: dev-nodesc\n---\n")
        self.write(".agents/skills/dev-wrong/SKILL.md", skill("dev-other"))
        self.write(".agents/skills/dev-help/SKILL.md", skill("dev-help", "A second dev-help."))
        self.assertEqual(self.run_commands("list", "--check"), 1)
        self.assertIn("commands: dev-nodesc (.agents/skills) has no description", self.out)
        self.assertIn("commands: dev-wrong (.agents/skills): name dev-other differs from its directory", self.out)
        self.assertIn("commands: dev-help is defined twice: .harness/skills and .agents/skills", self.out)
        self.assertTrue(self.lines[-1].startswith("next: fix each line above"))

    def test_a_core_skill_without_the_prefix_fails_the_check(self):
        self.write(".harness/skills/helper/SKILL.md", skill("helper"))
        self.assertEqual(self.run_commands("list", "--check"), 1)
        self.assertIn("core skill helper does not start with dev-", self.out)
        self.write(".harness/skills/helper/SKILL.md", skill("helper").replace("\n---\n", "\nmetadata:\n  audience: agents\n---\n", 1))
        self.assertEqual(self.run_commands("list", "--check"), 0, self.out)
        self.run_commands("list")
        self.assertIn("/helper", "".join(self.group("Used by agents")))

    # --- next

    def test_next_offline_items(self):
        self.git("config", "--unset", "core.hooksPath")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("commit", "-q", "--allow-empty", "-m", "ahead on origin")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.assertEqual(self.run_commands("next"), 0)
        self.assertEqual(self.lines[2:4], [
            f'  - the core\'s git hooks are not installed in this clone: cd "{self.repo.resolve()}" && ./dev setup',
            "  - local main is 1 commit(s) behind origin/main (as of the last fetch): /dev-update-local-repo",
        ])
        self.assertEqual(self.lines[-3:], [
            "done: 2 item(s) wait for PA",
            "left for PA: the 2 item(s) under 'Waiting for you'",
            f'next: cd "{self.repo.resolve()}" && ./dev setup',
        ])

    def test_next_with_nothing_waiting(self):
        self.assertEqual(self.run_commands("next"), 0)
        self.assertEqual(self.lines, ["local checks only; /dev-status asks GitHub", "Waiting for you", "  nothing", "done: nothing waits for PA",
                                      "left for PA: nothing", "next: /dev-help"])

    def test_online_without_a_login_says_so(self):
        (self.work / "login").unlink()
        self.assertEqual(self.run_commands("next", "--online"), 1)
        self.assertIn("online checks skipped: no GitHub login in this session", self.out)
        self.assertIn("gh auth login", self.out)

    def test_online_warns_when_gh_acts_as_another_account_than_the_agents(self):
        (self.work / "login").write_text("someone\n")
        self.assertEqual(self.run_commands("next", "--online"), 0, self.err)
        self.assertIn("  - gh acts as someone, and agents must act only as folotp-agent: gh auth login", self.lines)

    def test_partial_status_keeps_verified_pull_requests(self):
        (self.work / "open_prs").write_text("7\ttrue\tReview me\thttps://example.invalid/7\n")
        (self.work / "releases").unlink()
        self.assertEqual(self.run_commands("next", "--online"), 1)
        self.assertIn("PR #7", self.out)
        self.assertIn("draft-releases", self.out)
        self.assertNotIn("nothing waits", self.out)
        self.assertNotIn("Not Found", self.out)  # gh prints an error's body on stdout: it is no row

    def test_online_items(self):
        (self.work / "open_prs").write_text("7\ttrue\tWork in progress\thttps://github.com/example/demo/pull/7\n"
                                            "8\tfalse\tDone work\thttps://github.com/example/demo/pull/8\n")
        (self.work / "releases").write_text("tool/v1.2.0\n")
        self.git("branch", "feat/merged")
        tip = self.git("rev-parse", "feat/merged")
        (self.work / "merged").write_text(f"feat/merged 5 {tip}\n")
        self.git("branch", "feat/open")
        (self.work / "open_heads").write_text("feat/open 7\n")
        self.git("tag", "harness-v1.0")
        self.git("tag", "harness-v1.10")
        self.git("tag", "harness-v1.9")
        self.git("push", "-q", str(self.workshop), "--tags")
        self.assertEqual(self.run_commands("next", "--online"), 0, self.err)
        self.assertEqual(self.lines[1:6], [
            '  - PR #7 "Work in progress" is a draft: mark it ready on GitHub once its work is done: https://github.com/example/demo/pull/7',
            '  - PR #8 "Done work" is ready: review and merge it on GitHub: https://github.com/example/demo/pull/8',
            "  - local branches and detached worktrees whose work is merged: feat/merged: /dev-delete-merged-branches feat/merged",
            "  - draft release tool/v1.2.0 waits to be published: https://github.com/example/demo/releases",
            "  - core harness-v1.10 is out; this repository has harness-v1.0: /dev-harness-sync",
        ])
        self.assertTrue(self.git("rev-parse", "--verify", "feat/merged"))  # a dry run deleted nothing

    def test_online_status_offers_no_tag_older_than_an_untagged_core(self):
        # #464: a core synced to a workshop commit past the newest tag was offered that tag.
        for message in ("released", "past the release"):
            self.git("commit", "-q", "--allow-empty", "-m", message)
        released, past = (self.git("rev-parse", rev) for rev in ("HEAD~1", "HEAD"))
        self.git("tag", "harness-v1.7", released)
        self.git("push", "-q", str(self.workshop), "HEAD:main", "--tags")
        self.write(".harness/VERSION", f"core {past}\ncommit {past}\n")
        self.assertEqual(self.run_commands("next", "--online"), 0, self.err)
        self.assertNotIn("is out", self.out)

    def test_worktree_location_is_reported_offline_and_never_for_primary(self):
        allowed = self.home / "Developer/Worktrees/demo"
        allowed.mkdir(parents=True)
        misplaced = self.work / "misplaced"
        self.git("worktree", "add", "-qb", "rehearsal/inside", str(allowed / "inside"))
        self.git("worktree", "add", "-qb", "rehearsal/outside", str(misplaced))
        self.git("worktree", "add", "-q", "--detach", str(self.work / "spare"))
        self.assertEqual(self.run_commands("next"), 0, self.err)
        self.assertIn(
            f"rehearsal/outside at {misplaced.resolve()}: /dev-delete-abandoned-branches rehearsal/outside",
            self.out,
        )
        spare = (self.work / "spare").resolve()
        self.assertIn(f"detached at {spare}: /dev-delete-merged-branches --dry-run --worktree {spare}", self.out)
        self.assertNotIn("rehearsal/inside", self.out)
        self.assertNotIn(f"main at {self.repo.resolve()}", self.out)
        self.assertNotIn("no open PR", self.out)

    def test_online_status_names_merged_detached_worktrees_by_path(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        spare = self.home / "Developer/Worktrees/demo/spare copy"
        self.git("worktree", "add", "-q", "--detach", str(spare))
        self.git("branch", "leftover")
        for path in (self.repo / ".git/worktrees/spare-copy/HEAD", self.repo / ".git/refs/heads/leftover"):
            os.utime(path, (0, 0))  # past the window in which --all leaves a new checkout alone
        self.assertEqual(self.run_commands("next", "--online"), 0, self.err)
        path = str(spare.resolve()).replace(" ", "\\ ")
        named = f"--worktree {path} leftover"
        self.assertIn(f"whose work is merged: {named}: /dev-delete-merged-branches {named}\n", self.out)
        self.assertNotIn("/dev-delete-abandoned-branches", self.out)
        # With a commit of its own it waits for PA's decision instead.
        self.git("commit", "-q", "--allow-empty", "-m", "only here", cwd=spare)
        os.utime(self.repo / ".git/worktrees/spare-copy/HEAD", (0, 0))
        self.assertEqual(self.run_commands("next", "--online"), 0, self.err)
        self.assertIn(f"detached worktree kept, for your decision: {path}: "
                      f"/dev-delete-merged-branches --dry-run --worktree {path}\n", self.out)

    def test_online_status_lists_only_verified_abandoned_branches(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        for name in ("no-upstream", "gone", "tracked", "open", "unavailable"):
            self.git("branch", name)
        self.git("branch", "--set-upstream-to=origin/main", "tracked")
        self.git("config", "branch.gone.remote", "origin")
        self.git("config", "branch.gone.merge", "refs/heads/gone")
        (self.work / "open_heads").write_text("open 7\n")
        self.assertEqual(self.run_commands("next", "--online", GH_FAIL_HEAD="unavailable"), 1)
        self.assertIn("/dev-delete-abandoned-branches no-upstream", self.out)
        self.assertIn("/dev-delete-abandoned-branches gone", self.out)
        for name in ("tracked", "open", "unavailable", "main"):
            self.assertNotIn(f"local branch {name} ", self.out)
        self.assertIn("abandoned-branches", self.out)

    def test_abandoned_preview_shows_only_commits_missing_from_remote_refs(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "Local rehearsal change")
        self.git("branch", "rehearsal")
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        self.assertEqual(self.run_abandoned("rehearsal"), 0, self.out)
        self.assertIn(f"Branch rehearsal at {tip}", self.out)
        self.assertIn("Local rehearsal change", self.out)
        self.assertNotIn(" init\n", self.out)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)
        # Review C3: the deletion runs only on PA's approval of the exact command (Claude Code's
        # permission prompt, which the guard asks for, or PA's own terminal).
        self.assertIn("runs only on PA's approval of the exact command", self.out)
        self.assertIn(f'next: to delete: cd "{self.repo.resolve()}" && '
                      f".harness/git-prune-abandoned.sh "
                      f"--delete {tip} rehearsal", self.out)
        self.assertNotEqual(self.run_abandoned("--delete", tip[:7], "rehearsal"), 0)
        self.assertIn("approved tip", self.out)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_abandoned_preview_prunes_a_deleted_remote_branch_before_comparing_commits(self):
        self.git("switch", "-qc", "rehearsal")
        self.git("commit", "-qm", "Previously pushed commit", "--allow-empty")
        self.git("push", "-q", "--set-upstream", "origin", "rehearsal")
        tip = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "main")
        self.git("update-ref", "-d", "refs/heads/rehearsal", cwd=self.origin)
        tracking = "refs/remotes/origin/rehearsal"
        self.assertEqual(self.git("rev-parse", tracking), tip)
        self.assertEqual(self.run_abandoned("rehearsal"), 0, self.out)
        self.assertIn("Previously pushed commit", self.out)
        self.assertNotIn(tracking, self.git("for-each-ref", "--format=%(refname)", "refs/remotes/"))
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

        self.git("update-ref", tracking, tip)
        self.assertEqual(self.run_commands("next", "--online"), 0, self.err)
        self.assertIn("/dev-delete-abandoned-branches rehearsal", self.out)
        self.assertNotIn(tracking, self.git("for-each-ref", "--format=%(refname)", "refs/remotes/"))

        self.git("push", "-q", "origin", "rehearsal")
        self.git("update-ref", "-d", tracking)
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertIn("upstream is still present", self.out)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_abandoned_check_fails_closed_when_origin_is_unavailable(self):
        self.git("branch", "rehearsal")
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        self.origin.rename(self.work / "unavailable.git")
        for args in (("rehearsal",), ("--delete", tip, "rehearsal"), ("--list",)):
            with self.subTest(args=args):
                self.assertNotEqual(self.run_abandoned(*args), 0)
                self.assertIn("could not refresh origin", self.out)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_abandoned_delete_refuses_worktree_removal_in_the_agent_sandbox(self):
        """Issue #203: in the agent sandbox `git worktree remove` would delete tracked files and then
        stop at a protected path. The deletion is refused before anything changes."""
        self.git("update-ref", "refs/remotes/origin/main", "main")
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        tracked = self.git("ls-files", cwd=wt)
        for marker in ({"SANDBOX_RUNTIME": "1"}, {"CODEX_SANDBOX": "seatbelt"}):
            with self.subTest(marker=marker):
                self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal", **marker), 1, self.out)
                self.assertIn("must run outside", self.out)
                self.assertEqual(self.git("ls-files", cwd=wt), tracked)
                self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
                self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 0, self.out)
        self.assertFalse(wt.exists())

    def test_abandoned_delete_removes_only_the_approved_branch_and_worktree(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        wt = self.work / "rehearsal with spaces"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        self.git("worktree", "add", "-qb", "other", str(self.work / "other"))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        self.assertEqual(self.run_abandoned("rehearsal"), 0, self.out)
        self.assertTrue(wt.is_dir())
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 0, self.out)
        self.assertFalse(wt.exists())
        self.assertEqual(self.git("branch", "--list", "rehearsal"), "")
        self.assertTrue((self.work / "other").is_dir())
        self.assertTrue(self.git("rev-parse", "refs/heads/other"))

    def test_abandoned_delete_rechecks_tip_open_pr_and_worktree_contents(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        old_tip = self.git("rev-parse", "refs/heads/rehearsal")
        self.git("commit", "-q", "--allow-empty", "-m", "new commit", cwd=wt)
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        self.assertEqual(self.run_abandoned("--delete", old_tip, "rehearsal"), 1)
        self.assertIn("tip differs", self.out)
        (self.work / "open_heads").write_text("rehearsal 7\n")
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1)
        self.assertIn("open pull request #7", self.out)
        (self.work / "open_heads").write_text("")
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal", GH_FAIL_HEAD="rehearsal"), 1)
        self.assertIn("could not verify open pull requests", self.out)
        self.git("push", "-q", "--set-upstream", "origin", "rehearsal")
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1)
        self.assertIn("upstream is still present", self.out)
        self.git("update-ref", "-d", "refs/heads/rehearsal", cwd=self.origin)
        self.git("branch", "--unset-upstream", "rehearsal")
        marker = wt / "private-draft"
        marker.write_text("keep")
        self.git("config", "core.excludesFile", str(self.work / "ignore"))
        (self.work / "ignore").write_text("private-draft\n")
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1)
        self.assertIn("including unverified ignored files", self.out)
        self.assertEqual(marker.read_text(), "keep")
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_abandoned_preview_quotes_a_branch_name_for_the_shell(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("branch", "odd$name;x")
        tip = self.git("rev-parse", "refs/heads/odd$name;x")
        self.assertEqual(self.run_abandoned("odd$name;x"), 0, self.out)
        self.assertIn(f"--delete {tip} odd\\$name\\;x\n", self.out)

    def test_abandoned_delete_keeps_an_ignored_file_created_during_verification(self):
        # Review C8: git worktree remove discards ignored files, so the status is read again just
        # before the removal. The fake git creates the file right after the first status read.
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        self.git("config", "core.excludesFile", str(self.work / "ignore"))
        (self.work / "ignore").write_text("late-note.txt\n")
        marker = wt / "late-note.txt"
        stub = self.work / "bin/git"
        stub.write_text('''#!/bin/bash
if [ "$1" = -C ] && [ "$2" = "$FIXTURE_WORKTREE" ] && [ "${7:-}" = status ] &&
    [ ! -e "$FIXTURE_MARKER" ]; then
  "$REAL_GIT" "$@" || exit $?
  printf 'keep' > "$FIXTURE_MARKER"
  exit
fi
if [ "$*" = "remote get-url origin" ]; then
  exec "$REAL_GIT" config --get remote.origin.url
fi
exec "$REAL_GIT" "$@"
''')
        stub.chmod(0o755)
        # The real path: Git reports physical paths, and the temporary directory can be a symlink.
        self.env.update(REAL_GIT=shutil.which("git", path="/usr/bin:/bin"),
                        FIXTURE_WORKTREE=os.path.realpath(wt), FIXTURE_MARKER=str(marker))
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertIn("worktree gained local files during verification", self.out)
        self.assertEqual(marker.read_text(), "keep")
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_abandoned_cleanup_respects_protected_names(self):
        self.write("harness.toml", 'profile = "plugin"\nprotected_branches = ["standing"]\n')
        self.git("branch", "standing")
        tip = self.git("rev-parse", "refs/heads/standing")
        for branch in ("main", "standing"):
            with self.subTest(branch=branch):
                self.assertEqual(self.run_abandoned("--delete", tip, branch), 1)
                self.assertIn(f"KEEP {branch}: protected branch name", self.out)
                self.assertEqual(self.git("rev-parse", f"refs/heads/{branch}"), tip)

    def test_abandoned_bytecode_artifacts_are_previewed_and_deleted(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        (self.repo / ".git/info/exclude").write_text("__pycache__\n.DS_Store\n**/.claude/.cc-writes/\n")
        caches = [wt / "harness/lib/__pycache__", wt / "harness/lib/issue_triage/__pycache__"]
        for cache in caches:
            cache.mkdir(parents=True)
            (cache / "module.cpython-312.pyc").write_bytes(b"bytecode")
        (wt / ".DS_Store").write_bytes(bytes.fromhex("0000000142756431"))
        (wt / "tests/.claude/.cc-writes").mkdir(parents=True)
        self.assertEqual(self.run_abandoned("rehearsal"), 0, self.out)
        self.assertIn("Removable artifacts:", self.out)
        for relative in ("harness/lib/__pycache__", "harness/lib/issue_triage/__pycache__",
                         ".DS_Store", "tests/.claude/.cc-writes"):
            self.assertIn(repr(relative), self.out)
        self.assertTrue(all(cache.is_dir() for cache in caches))
        # Approval is for the tip; contents are checked again even after a successful preview.
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 0, self.out)
        self.assertFalse(wt.exists())
        self.assertEqual(self.git("branch", "--list", "rehearsal"), "")

    def test_abandoned_mixed_bytecode_and_other_local_files_are_kept_in_both_modes(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        (self.repo / ".git/info/exclude").write_text("__pycache__\n.claude/settings.local.json\n")
        cache = wt / "tests/__pycache__"
        cache.mkdir(parents=True)
        (cache / "module.pyc").write_bytes(b"bytecode")
        spoilers = [cache / "notes.txt", cache / "linked.pyc", cache / "nested",
                    wt / ".claude/settings.local.json", wt / "draft.txt", wt / "harness.toml"]
        for spoiler in spoilers:
            with self.subTest(spoiler=spoiler):
                original = spoiler.read_bytes() if spoiler.exists() else None
                if spoiler.name == "linked.pyc":
                    spoiler.symlink_to(wt / "harness.toml")
                elif spoiler.name == "nested":
                    spoiler.mkdir()
                else:
                    spoiler.parent.mkdir(parents=True, exist_ok=True)
                    spoiler.write_text("keep this work\n")
                for args in (("rehearsal",), ("--delete", tip, "rehearsal")):
                    self.assertEqual(self.run_abandoned(*args), 1, self.out)
                    self.assertIn("KEEP rehearsal", self.out)
                    self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)
                    self.assertTrue(spoiler.exists())
                if spoiler.is_dir():
                    spoiler.rmdir()
                elif original is not None:
                    spoiler.write_bytes(original)
                else:
                    spoiler.unlink()

    def test_abandoned_partial_removal_restores_tracked_files_and_preserves_tip(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        expected = (wt / "harness.toml").read_bytes()
        stub = self.work / "bin/git"
        original_stub = stub.read_text()
        stub.write_text('''#!/bin/bash
if [ "$1 $2" = "worktree remove" ]; then
  rm -f "$3/harness.toml"
  echo 'error: failed to delete: simulated partial removal' >&2
  exit 1
fi
''' + original_stub.removeprefix("#!/bin/bash\n"))
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertIn("git worktree remove failed", self.out)
        self.assertIn("PA's per-branch approval is still required", self.out)
        self.assertIn(f"--delete {tip} rehearsal", self.out)
        self.assertEqual((wt / "harness.toml").read_bytes(), expected)
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)
        stub.write_text(original_stub)
        self.assertEqual(self.run_abandoned("rehearsal"), 0, self.out)

    def test_abandoned_preview_approval_does_not_cover_later_mixed_cache(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        (self.repo / ".git/info/exclude").write_text("__pycache__\n")
        cache = wt / "__pycache__"
        cache.mkdir()
        (cache / "module.pyc").write_bytes(b"bytecode")
        self.assertEqual(self.run_abandoned("rehearsal"), 0, self.out)
        (cache / "notes.txt").write_text("keep\n")
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertEqual((cache / "notes.txt").read_text(), "keep\n")
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_cleanup_refusal_preserves_a_tracked_edit_made_at_removal(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        stub = self.work / "bin/git"
        stub.write_text('''#!/bin/bash
if [ "$1 $2" = "worktree remove" ]; then
  printf 'concurrent edit' > "$3/harness.toml"
  exit 1
fi
''' + stub.read_text().removeprefix("#!/bin/bash\n"))
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertEqual((wt / "harness.toml").read_text(), "concurrent edit")
        self.assertIn("inspect incomplete worktree recovery", self.out)
        self.assertNotIn("next: to delete:", self.out)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_abandoned_failed_restoration_requires_inspection(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        stub = self.work / "bin/git"
        stub.write_text('''#!/bin/bash
if [ "$1 $2" = "worktree remove" ]; then
  rm -f "$3/harness.toml"
  echo 'error: failed to delete: simulated partial removal' >&2
  exit 1
fi
case " $* " in *" checkout "*) exit 1 ;; esac
''' + stub.read_text().removeprefix("#!/bin/bash\n"))
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertIn("inspect incomplete worktree recovery", self.out)
        self.assertIn(" status --short", self.out)
        self.assertNotIn("next: to delete:", self.out)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_abandoned_final_artifact_scan_rechecks_arrivals_and_tip(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        (self.repo / ".git/info/exclude").write_text("__pycache__\nlate-note.txt\n")
        cache = wt / "__pycache__"
        cache.mkdir()
        (cache / "module.pyc").write_bytes(b"bytecode")
        verifier = self.repo / ".harness/lib/worktree-artifacts.py"
        # Only the copied core in this disposable fixture is instrumented. Mutation
        # happens after verification returns its artifact list, on the final scan.
        original = verifier.read_text()
        original_harness = (wt / "harness.toml").read_bytes()
        for action in ("ignored", "mixed", "hidden", "switch", "tip"):
            with self.subTest(action=action):
                calls = self.work / "scan-count"
                calls.write_text("0")
                verifier.write_text(original + '''
counter = Path(os.environ["SCAN_COUNTER"])
count = int(counter.read_text()) + 1
counter.write_text(str(count))
if count == 2:
    root = Path(sys.argv[1])
    action = os.environ["SCAN_ACTION"]
    if action == "tip":
        subprocess.check_call(["git", "-C", str(root), "commit", "-q", "--allow-empty", "-m", "later"])
    elif action == "switch":
        subprocess.check_call(["git", "-C", str(root), "switch", "-qc", "other-head"])
    elif action == "hidden":
        subprocess.check_call(["git", "-C", str(root), "update-index", "--assume-unchanged", "harness.toml"])
        (root / "harness.toml").write_text("hidden concurrent edit")
    else:
        relative = "late-note.txt" if action == "ignored" else "__pycache__/notes.txt"
        (root / relative).write_text("keep this work")
''')
                self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal",
                                                   SCAN_COUNTER=str(calls), SCAN_ACTION=action), 1, self.out)
                self.assertTrue(wt.is_dir())
                if action == "hidden":
                    self.assertIn("index hides local changes", self.out)
                    self.assertEqual((wt / "harness.toml").read_text(), "hidden concurrent edit")
                    self.git("update-index", "--no-assume-unchanged", "harness.toml", cwd=wt)
                    (wt / "harness.toml").write_bytes(original_harness)
                elif action == "switch":
                    self.assertIn("worktree registration changed", self.out)
                    self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)
                    self.git("switch", "-q", "rehearsal", cwd=wt)
                elif action == "tip":
                    self.assertIn("tip changed during verification", self.out)
                    self.assertNotEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)
                else:
                    marker = wt / ("late-note.txt" if action == "ignored" else "__pycache__/notes.txt")
                    self.assertEqual(marker.read_text(), "keep this work")
                    marker.unlink()
                    self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)
        verifier.write_text(original)

    def test_dirty_removal_refusal_preserves_a_deliberate_tracked_deletion(self):
        # Error-like path text must not turn Git's dirty refusal into recovery.
        wt = self.work / "error: failed to delete"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        stub = self.work / "bin/git"
        stub.write_text('''#!/bin/bash
if [ "$1 $2" = "worktree remove" ]; then
  rm -f "$3/harness.toml"
fi
''' + stub.read_text().removeprefix("#!/bin/bash\n"))
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertIn("contains modified or untracked files", self.out)
        self.assertFalse((wt / "harness.toml").exists())
        self.assertIn("inspect incomplete worktree recovery", self.out)
        self.assertNotIn("next: to delete:", self.out)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_abandoned_missing_directory_after_failure_inspects_registrations(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        stub = self.work / "bin/git"
        stub.write_text('''#!/bin/bash
if [ "$1 $2" = "worktree remove" ]; then
  mv "$3" "$3.saved"
  exit 1
fi
''' + stub.read_text().removeprefix("#!/bin/bash\n"))
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertIn("inspect incomplete worktree recovery", self.out)
        self.assertIn("git worktree list --porcelain", self.out)
        self.assertNotIn("next: to delete:", self.out)
        self.assertFalse(wt.exists())
        self.assertTrue(wt.with_name("rehearsal.saved").is_dir())
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_recovery_never_follows_a_missing_git_file_into_an_enclosing_checkout(self):
        wt = self.repo / "nested-worktree"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        # Deliberately missing parent work must never be restored by a git -C
        # that discovers the enclosing checkout after the linked .git is gone.
        (self.repo / "harness.toml").unlink()
        stub = self.work / "bin/git"
        stub.write_text('''#!/bin/bash
if [ "$1 $2" = "worktree remove" ]; then
  rm -f "$3/harness.toml"
  touch "$REMOVAL_MARKER"
  echo 'error: failed to delete: simulated partial removal' >&2
  exit 1
fi
if [ "$1" = -C ] && [ "$2" = "$FIXTURE_WORKTREE" ] && [ "${7:-}" = status ] && [ -f "$REMOVAL_MARKER" ]; then
  /usr/bin/git "$@"
  result=$?
  rm -f "$2/.git"
  exit "$result"
fi
''' + stub.read_text().removeprefix("#!/bin/bash\n"))
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal",
                                           REMOVAL_MARKER=str(self.work / "removal-started"),
                                           FIXTURE_WORKTREE=os.path.realpath(wt)), 1, self.out)
        self.assertFalse((self.repo / "harness.toml").exists())
        self.assertFalse((wt / "harness.toml").exists())
        self.assertIn("inspect incomplete worktree recovery", self.out)
        self.assertIn("git worktree list --porcelain", self.out)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_abandoned_credentialed_origin_keeps_its_existing_refusal(self):
        self.git("branch", "rehearsal")
        self.git("remote", "set-url", "origin", "https://fixture-only@github.com/example/demo.git")
        self.assertEqual(self.run_abandoned("rehearsal"), 2, self.out)
        self.assertIn("origin is not a GitHub remote", self.out)
        self.assertNotIn("fixture-only", self.out)
        self.assertNotIn("next: to delete:", self.out)

    def test_recovery_preserves_a_file_blocking_a_tracked_parent_directory(self):
        self.write("payload/kept.txt", "tracked content")
        self.git("add", "payload/kept.txt")
        self.git("commit", "-qm", "tracked directory")
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        stub = self.work / "bin/git"
        stub.write_text('''#!/bin/bash
if [ "$1 $2" = "worktree remove" ]; then
  rm -f "$3/payload/kept.txt"
  rmdir "$3/payload"
  printf 'concurrent local work' > "$3/payload"
  echo 'error: failed to delete: simulated partial removal' >&2
  exit 1
fi
''' + stub.read_text().removeprefix("#!/bin/bash\n"))
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertEqual((wt / "payload").read_text(), "concurrent local work")
        self.assertIn("non-directory or symlink ancestor payload", self.out)
        self.assertIn("inspect incomplete worktree recovery", self.out)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_recovery_reports_an_ignored_blocker_and_inspection_shows_it(self):
        wt = self.work / "rehearsal"
        self.git("worktree", "add", "-qb", "rehearsal", str(wt))
        tip = self.git("rev-parse", "refs/heads/rehearsal")
        (self.repo / ".git/info/exclude").write_text("late-note.txt\n")
        self.git("config", "status.showUntrackedFiles", "no")
        stub = self.work / "bin/git"
        stub.write_text('''#!/bin/bash
if [ "$1 $2" = "worktree remove" ]; then
  rm -f "$3/harness.toml"
  printf 'keep' > "$3/late-note.txt"
  echo 'error: failed to delete: simulated partial removal' >&2
  exit 1
fi
''' + stub.read_text().removeprefix("#!/bin/bash\n"))
        self.assertEqual(self.run_abandoned("--delete", tip, "rehearsal"), 1, self.out)
        self.assertTrue((wt / "harness.toml").is_file())
        self.assertEqual((wt / "late-note.txt").read_text(), "keep")
        self.assertIn("including unverified ignored files", self.out)
        self.assertIn("status --short --ignored=matching", self.out)
        command = next(line.removeprefix("next: ") for line in self.out.splitlines() if line.startswith("next: "))
        inspection = subprocess.run(["bash", "-c", command], cwd=self.repo, env=self.env,
                                    capture_output=True, text=True)
        self.assertEqual(inspection.returncode, 0, inspection.stderr)
        self.assertIn("!! late-note.txt", inspection.stdout)
        self.assertEqual(self.git("rev-parse", "refs/heads/rehearsal"), tip)

    def test_online_commands_ignore_gh_on_the_caller_path(self):
        other = self.work / "caller"
        other.mkdir()
        (other / "gh").write_text("#!/bin/bash\nexit 99\n")
        (other / "gh").chmod(0o755)
        self.dependabot([])
        for args in (("dependabot",), ("next", "--online")):
            with self.subTest(args=args):
                self.assertEqual(
                    self.run_commands(*args, PATH=f"{other}:/usr/bin:/bin"), 0,
                    self.out + self.err,
                )

    def dependabot(self, queue):
        """Serve `queue`: one full REST pull request each, with its `reviews` answered at their own path."""
        rest = Path(self.env["GH_REST"])
        (rest / "pulls").write_text(json.dumps(queue))
        for pr in queue:
            (rest / f"pulls-{pr['number']}").write_text(json.dumps(pr))
            (rest / f"pulls-{pr['number']}-reviews").write_text(json.dumps(pr.get("reviews", [])))

    @staticmethod
    def pull_request(number, **changes):
        return {
            "number": number, "title": f"Bump fixture {number}", "user": {"login": "dependabot[bot]"},
            "html_url": f"https://example.invalid/pull/{number}", "head": {"sha": "a" * 40},
            "created_at": f"2026-11-{number:02d}T12:00:00Z", "draft": False,
            "mergeable": True, "mergeable_state": "clean", **changes,
        }

    def test_dependabot_queue_orders_only_reviewable_heads(self):
        def review(state, who="folotp"):
            return {"user": {"login": who}, "state": state}

        self.dependabot([
            self.pull_request(5, reviews=[review("CHANGES_REQUESTED"), review("APPROVED"), review("COMMENTED")]),
            self.pull_request(1, draft=True), self.pull_request(4),
            self.pull_request(2, mergeable_state="blocked"), self.pull_request(3),
            self.pull_request(6, reviews=[review("CHANGES_REQUESTED"), review("COMMENTED"), review("APPROVED", "x")]),
            self.pull_request(7, mergeable=None, mergeable_state="unknown"),
            self.pull_request(8, user={"login": "someone"}),
        ])
        before = self.git("status", "--short")
        self.assertEqual(self.run_commands("dependabot"), 0, self.err)
        self.assertEqual([line.split()[0] for line in self.group("Review in this order")],
                         ["#3", "#4", "#5"])
        self.assertIn("head " + "a" * 40, self.group("Review in this order")[0])
        waiting = self.group("Waiting")
        self.assertEqual([line.split()[0] for line in waiting], ["#1", "#2", "#6", "#7"])
        for line, reason in zip(waiting, ("draft", "merge state blocked", "changes requested", "mergeability unknown")):
            self.assertIn(reason, line)
        self.assertEqual(self.lines[-1], "next: /dev-merge-dependabot-prs")
        self.assertEqual(self.git("status", "--short"), before)

    def test_dependabot_queue_handles_missing_auth_and_partial_data(self):
        (self.work / "login").unlink()
        self.assertEqual(self.run_commands("dependabot"), 1)
        self.assertIn("gh auth login", self.err)
        (self.work / "login").write_text("folotp-agent\n")
        self.assertEqual(self.run_commands("dependabot"), 1)  # no answer at all
        self.assertIn("triage incomplete", self.err)
        self.dependabot([self.pull_request(3)])
        (self.work / "rest/pulls-3-reviews").unlink()
        self.assertEqual(self.run_commands("dependabot"), 1)
        self.assertNotIn("#3", self.out)
        (self.work / "rest/pulls").write_text(json.dumps([{}] * 100))
        self.assertEqual(self.run_commands("dependabot"), 1)
        self.assertIn("unexpected or incomplete queue", self.err)
        self.dependabot([])
        self.assertEqual(self.run_commands("dependabot"), 0)
        self.assertEqual(self.lines[-3:], [
            "done: no open Dependabot PRs on main", "left for PA: nothing", "next: /dev-help",
        ])
        self.dependabot([self.pull_request(1, draft=True)])
        self.assertEqual(self.run_commands("dependabot"), 0)
        self.assertIn("triage complete; no PR eligible", self.out)

    def test_usage_errors(self):
        for args in ((), ("bogus",), ("next", "--check"), ("list", "--check", "--online")):
            with self.subTest(args=args):
                self.assertEqual(self.run_commands(*args), 2)
                self.assertIn("done: refused; nothing changed", self.err)


if __name__ == "__main__":
    unittest.main()
