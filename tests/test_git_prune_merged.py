"""Tests of harness/git-prune-merged.sh (24g row H1), offline.

A scratch repository with a GitHub-looking origin URL and worktrees, and a stub `gh` on PATH that
answers "merged pull requests from BRANCH" from a fixture table. Cases A to K are the eleven of
the script's first home (a live repository's tests/git-prune-merged/), with the protected name
now coming from harness.toml; the rest cover what the core version adds: `protected_branches`
read through conf.awk, --all, and the output rule's three last lines.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from repo_fixtures import clone_local, install_gh_graphql_stub

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "harness" / "git-prune-merged.sh"
CONF_AWK = ROOT / "harness" / "conf.awk"

# Batched reads go to the GraphQL stub; the REST commit list is the fallback for a long PR.
GH_STUB = """#!/usr/bin/env bash
[ -n "${GH_FAIL:-}" ] && { echo "HTTP 401: Bad credentials" >&2; exit 1; }
printf '%s\n' "$1 $2 $3" >>"$GH_CALLS"
case "$1 $2" in
  "api graphql") exec "$(dirname "$0")/gh-graphql" "$@" ;;
  "api --paginate") awk -v endpoint="$3" 'index(endpoint, "/pulls/" $1 "/commits?") {print $2}' "$GH_PR_COMMITS" ;;
  *) echo "stub gh: unexpected $*" >&2; exit 1 ;;
esac
"""


class PruneTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="prune-test."))
        self.addCleanup(shutil.rmtree, self.work, True)
        bin_dir = self.work / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text(GH_STUB)
        (bin_dir / "gh").chmod(0o755)
        self.fixture = self.work / "fixture"
        self.fixture.write_text("")
        self.commits = self.work / "commits"
        self.commits.write_text("")
        self.env = {
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": str(self.work),
            # The script's scratch index goes under TMPDIR; the agent sandbox refuses /tmp itself.
            "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
            "GH_MERGED_PRS": str(self.fixture), "GH_PR_COMMITS": str(self.commits),
            "GH_OPEN_HEADS": str(self.work / "open"), "GH_CALLS": str(self.work / "calls"),
            **install_gh_graphql_stub(bin_dir),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
        }
        self.repo = self.work / "repo"
        self.git(self.work, "init", "-q", "-b", "main", str(self.repo))
        (self.repo / "harness.toml").write_text('profile = "plugin"\ntools = ["git"]\nprotected_branches = ["standing"]\n')
        self.git(self.repo, "add", "harness.toml")
        self.git(self.repo, "commit", "-q", "-m", "init")
        self.git(self.repo, "remote", "add", "origin", "https://github.com/example/demo.git")

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def wt(self, name):
        return self.work / ("wt-" + name.replace("/", "-"))

    def new_branch(self, name, worktree=False):
        """Create NAME from main (with a worktree and one commit in it, if asked); return its tip."""
        self.git(self.repo, "branch", name, "main")
        if worktree:
            self.git(self.repo, "worktree", "add", "-q", str(self.wt(name)), name)
            self.git(self.wt(name), "commit", "-q", "--allow-empty", "-m", f"work on {name}")
        else:
            self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "x")  # keep main moving
        return self.git(self.repo, "rev-parse", f"refs/heads/{name}")

    def merged(self, branch, pr, oid):
        with self.fixture.open("a") as f:
            f.write(f"{branch} {pr} {oid}\n")

    def prune(self, *args, cwd=None, **extra_env):
        result = subprocess.run(["bash", str(SCRIPT), *args], cwd=cwd or self.repo,
                                env={**self.env, **extra_env}, capture_output=True, text=True, timeout=60)
        self.out = result.stdout + result.stderr
        self.stdout_lines = result.stdout.splitlines()
        return result.returncode

    def has_branch(self, name):
        return subprocess.run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{name}"], cwd=self.repo,
                              env=self.env, capture_output=True).returncode == 0

    def rebased_and_squashed(self, *, pr_branch="feature"):
        """Make GitHub's rewritten commits reachable only through the remote's PR ref."""
        branch = "feature"
        wt = self.wt(branch)
        shared_file = "feature.txt"
        base_text = "old header\n" + "unchanged context\n" * 8 + "old footer\n"
        (self.repo / shared_file).write_text(base_text)
        self.git(self.repo, "add", shared_file)
        self.git(self.repo, "commit", "-qm", "add a shared file")
        self.git(self.repo, "worktree", "add", "-qb", branch, str(wt))
        local_commits = []
        for name, content in [(shared_file, base_text.replace("old header", "feature header")),
                              ("follow-up.txt", "follow-up.txt\n")]:
            (wt / name).write_text(content)
            self.git(wt, "add", name)
            self.git(wt, "commit", "-qm", f"add {name}")
            local_commits.append(self.git(wt, "rev-parse", "HEAD"))

        bare = self.work / "origin.git"
        upstream = self.work / "github"
        clone_local(self.git, self.work, self.repo, bare, bare=True)
        clone_local(self.git, self.work, bare, upstream)
        (upstream / shared_file).write_text(base_text.replace("old footer", "upstream footer"))
        self.git(upstream, "add", shared_file)
        self.git(upstream, "commit", "-qm", "update base")
        self.git(upstream, "switch", "-qc", "rewritten")
        rewritten = []
        for oid in local_commits:
            self.git(upstream, "cherry-pick", oid)
            rewritten.append(self.git(upstream, "rev-parse", "HEAD"))
        self.git(upstream, "push", "-q", "origin", "HEAD:refs/pull/138/head")
        self.git(upstream, "switch", "-q", "main")
        self.git(upstream, "merge", "--squash", "rewritten")
        self.git(upstream, "commit", "-qm", "Squash-merge PR #138")
        self.git(upstream, "push", "-q", "origin", "main", ":refs/heads/feature")
        self.assertNotEqual(self.git(upstream, "rev-parse", "main"), rewritten[-1])
        self.assertEqual(self.git(upstream, "rev-parse", "main^{tree}"),
                         self.git(upstream, "rev-parse", "rewritten^{tree}"))

        # Redirect Git transport to the bare fixture while preserving the GitHub URL for gh.
        self.git(self.repo, "config", f"url.{bare}.insteadOf", "https://github.com/example/demo.git")
        shim = self.work / "bin/git"
        shim.write_text("""#!/bin/bash
if [ "$*" = "remote get-url origin" ]; then
  exec /usr/bin/git config --get remote.origin.url
fi
exec /usr/bin/git "$@"
""")
        shim.chmod(0o755)
        self.git(self.repo, "update-ref", "refs/remotes/origin/feature", local_commits[-1])
        self.merged(pr_branch, 138, rewritten[-1])
        self.commits.write_text("".join(f"138 {oid}\n" for oid in rewritten))
        return branch, local_commits[-1]

    def test_rebased_merged_pr_proves_every_commit_without_the_remote_branch(self):
        branch, tip = self.rebased_and_squashed()
        refs_before = self.git(self.repo, "show-ref")
        self.assertEqual(self.prune("--dry-run", branch), 0, self.out)
        self.assertIn(f"PR #138 merged; equivalent commit changes through local tip {tip[:7]}", self.out)
        self.assertEqual(self.git(self.repo, "show-ref"), refs_before)
        self.assertTrue(self.wt(branch).is_dir())
        self.assertEqual(self.prune(branch), 0, self.out)
        self.assertFalse(self.has_branch(branch))
        self.assertFalse(self.wt(branch).exists())

    def test_equivalent_commits_match_a_merged_pr_from_another_branch(self):
        branch, tip = self.rebased_and_squashed(pr_branch="different-pr-head")
        self.assertEqual(self.prune("--all", "--dry-run"), 0, self.out)
        self.assertIn(f"PR #138 merged from another branch; equivalent commit changes through local tip {tip[:7]}",
                      self.out)
        self.assertTrue(self.wt(branch).is_dir())
        self.assertEqual(self.prune(branch), 0, self.out)
        self.assertFalse(self.has_branch(branch))
        self.assertFalse(self.wt(branch).exists())

    def test_cross_branch_equivalence_keeps_a_whitespace_only_local_difference(self):
        branch, _ = self.rebased_and_squashed(pr_branch="different-pr-head")
        wt = self.wt(branch)
        (wt / "follow-up.txt").write_text("follow-up.txt \n")
        self.git(wt, "add", "follow-up.txt")
        self.git(wt, "commit", "--amend", "--no-edit")
        self.assertEqual(self.prune(branch), 1, self.out)
        self.assertIn("no merged pull request matches this branch", self.out)
        self.assertTrue(self.has_branch(branch))
        self.assertTrue(wt.is_dir())

    def test_cross_branch_equivalence_keeps_a_branch_with_an_open_pr(self):
        branch, _ = self.rebased_and_squashed(pr_branch="different-pr-head")
        (self.work / "open").write_text(f"{branch} 139\n")
        self.assertEqual(self.prune(branch), 1, self.out)
        self.assertIn("open pull request #139", self.out)
        self.assertTrue(self.has_branch(branch))
        self.assertTrue(self.wt(branch).is_dir())

    def test_rebased_merged_pr_keeps_extra_local_commits_even_when_net_tree_matches(self):
        branch, original_tip = self.rebased_and_squashed()
        wt = self.wt(branch)
        (wt / "extra").write_text("keep local work\n")
        self.git(wt, "add", "extra")
        self.git(wt, "commit", "-qm", "add local-only work")
        self.git(wt, "revert", "--no-edit", "HEAD")
        self.assertEqual(self.git(wt, "rev-parse", "HEAD^{tree}"),
                         self.git(wt, "rev-parse", f"{original_tip}^{{tree}}"))
        self.assertEqual(self.prune(branch), 1, self.out)
        self.assertIn("full commit history could not be matched", self.out)
        self.assertTrue(self.has_branch(branch))
        self.assertTrue(wt.is_dir())

        self.fixture.write_text(self.fixture.read_text().replace("feature", "different-pr-head"))
        self.assertEqual(self.prune(branch), 1, self.out)
        self.assertIn("no merged pull request matches this branch", self.out)
        self.assertTrue(self.has_branch(branch))
        self.assertTrue(wt.is_dir())

    def test_rebased_merged_pr_keeps_branch_when_the_pr_commit_list_is_incomplete(self):
        branch, _ = self.rebased_and_squashed()
        first, _ = self.commits.read_text().splitlines()
        self.commits.write_text(first + "\n")
        self.assertEqual(self.prune(branch), 1, self.out)
        self.assertTrue(self.has_branch(branch))
        self.assertTrue(self.wt(branch).is_dir())

    # --- the cost of a run (#355): a few requests, whatever the number of branches and merged PRs

    def calls(self):
        log = self.work / "calls"
        lines = log.read_text().splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return lines

    def unrelated_prs(self, count):
        """Merged PRs of other branches whose objects are local and whose paths match no local commit."""
        base = self.git(self.repo, "rev-parse", "main")
        for number in range(1000, 1000 + count):
            blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=self.repo, env=self.env, check=True,
                                  input=str(number), capture_output=True, text=True).stdout.strip()
            tree = subprocess.run(["git", "mktree"], cwd=self.repo, env=self.env, check=True, capture_output=True,
                                  text=True, input=f"100644 blob {blob}\tother-{number}\n").stdout.strip()
            oid = self.git(self.repo, "commit-tree", tree, "-p", base, "-m", str(number))
            with self.fixture.open("a") as f:
                f.write(f"other-{number} {number} {oid}\n")
            with self.commits.open("a") as f:
                f.write(f"{number} {oid}\n")

    def test_unmatched_branches_share_batched_reads(self):
        branch, tip = self.rebased_and_squashed(pr_branch="different-pr-head")
        self.unrelated_prs(12)
        for name in ("wip/a", "wip/b", "wip/c"):
            self.new_branch(name, worktree=True)
        self.assertEqual(self.prune("--all", "--dry-run"), 0, self.out)
        self.assertIn(f"would prune {branch} (PR #138 merged from another branch", self.out)
        self.assertIn("3 without a merged pull request, left alone", self.out)
        calls = self.calls()
        self.assertEqual(len(calls), 2, calls)
        self.assertTrue(all(call.startswith("api graphql") for call in calls), calls)

    def test_branch_already_in_main_needs_no_repository_wide_read(self):
        self.unrelated_prs(3)
        self.git(self.repo, "branch", "fix/fresh", "main")
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertTrue(self.has_branch("fix/fresh"))
        self.assertEqual(len(self.calls()), 1)

    def test_repository_wide_read_stops_at_prs_older_than_the_tip(self):
        self.new_branch("wip/new", worktree=True)
        old = self.git(self.repo, "rev-parse", "main")
        self.fixture.write_text("".join(f"old-{n} {n} {old} 1000000000\n" for n in range(101)))
        self.commits.write_text("".join(f"{n} {old}\n" for n in range(101)))
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertEqual(len(self.calls()), 2)
        # A tip as old as those PRs could be in any of them: every page is read.
        self.env["GIT_AUTHOR_DATE"] = "1000000000 +0000"
        self.new_branch("wip/old", worktree=True)
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertEqual(len(self.calls()), 3)

    def test_the_date_limit_holds_for_prs_already_read(self):
        """The first page always holds older PRs too: the limit must not depend on what was read."""
        branch, _ = self.rebased_and_squashed(pr_branch="different-pr-head")
        self.fixture.write_text(self.fixture.read_text().strip() + " 1000000000\n")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertTrue(self.has_branch(branch))
        self.assertIn("1 without a merged pull request, left alone", self.out)

    def test_more_than_one_chunk_of_branches_is_read(self):
        for number in range(22):
            self.git(self.repo, "branch", f"many/{number:02}", "main")
        self.merged("many/21", 7, self.git(self.repo, "rev-parse", "main"))
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertFalse(self.has_branch("many/21"))
        self.assertTrue(self.has_branch("many/00"))
        self.assertEqual(len(self.calls()), 2)

    def test_commit_list_longer_than_a_page_is_read_in_full(self):
        """GraphQL returns 100 commits of a PR; a longer one falls back to the paginated list."""
        branch, tip = self.rebased_and_squashed(pr_branch="different-pr-head")
        bare = self.work / "origin.git"
        head = self.commits.read_text().split()[-1]
        rows = self.commits.read_text()
        for number in range(100):
            head = self.git(bare, "commit-tree", f"{head}^{{tree}}", "-p", head, "-m", str(number))
            rows += f"138 {head}\n"
        self.git(bare, "update-ref", "refs/pull/138/head", head)
        self.fixture.write_text(f"different-pr-head 138 {head}\n")
        self.commits.write_text(rows)
        self.assertEqual(self.prune(branch, "--dry-run"), 0, self.out)
        self.assertIn(f"equivalent commit changes through local tip {tip[:7]}", self.out)
        self.assertEqual(sum("/pulls/138/commits" in call for call in self.calls()), 1)

    def test_failed_repository_wide_read_keeps_the_branch(self):
        self.new_branch("wip/a", worktree=True)
        self.assertEqual(self.prune("--all", GH_MERGED_LIST_FAIL="1"), 1, self.out)
        self.assertIn("KEEP wip/a: could not list merged pull requests from other branches", self.out)
        self.assertTrue(self.has_branch("wip/a"))

    # --- the eleven cases of the script's first home

    def test_a_merged_tip_matches_clean_worktree(self):
        self.merged("fix/a", 101, self.new_branch("fix/a", worktree=True))
        self.assertEqual(self.prune("fix/a"), 0)
        self.assertFalse(self.has_branch("fix/a"))
        self.assertFalse(self.wt("fix/a").exists())

    def test_b_commit_after_the_merge_is_kept(self):
        self.merged("fix/b", 102, self.new_branch("fix/b", worktree=True))
        self.git(self.wt("fix/b"), "commit", "-q", "--allow-empty", "-m", "late work")
        self.assertEqual(self.prune("fix/b"), 1)
        self.assertTrue(self.has_branch("fix/b"))
        self.assertTrue(self.wt("fix/b").exists())
        self.assertIn("full commit history could not be matched", self.out)

    def test_c_no_merged_pull_request_is_kept(self):
        self.new_branch("fix/c")
        self.assertEqual(self.prune("fix/c"), 1)
        self.assertTrue(self.has_branch("fix/c"))
        self.assertIn("no merged pull request", self.out)

    def test_d_protected_name_from_harness_toml_is_kept(self):
        self.merged("standing", 104, self.new_branch("standing"))
        self.assertEqual(self.prune("standing"), 1)
        self.assertTrue(self.has_branch("standing"))
        self.assertIn("KEEP standing: protected branch name", self.out)

    def test_e_untracked_file_in_the_worktree_is_kept(self):
        self.merged("fix/e", 105, self.new_branch("fix/e", worktree=True))
        (self.wt("fix/e") / "notes.txt").write_text("scratch\n")
        self.assertEqual(self.prune("fix/e"), 1)
        self.assertTrue(self.has_branch("fix/e"))
        self.assertTrue((self.wt("fix/e") / "notes.txt").exists())
        self.assertIn("uncommitted or untracked", self.out)

    def test_ignored_marker_survives_preview_named_and_bulk_cleanup(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        info = Path(self.git(wt, "rev-parse", "--git-common-dir"))
        (wt / info / "info/exclude").write_text("local-note.txt\n")
        marker = wt / "local-note.txt"
        marker.write_text("kept\n")
        for args in [("--dry-run", "feature"), ("feature",), ("--all",)]:
            self.assertEqual(self.prune(*args), 1, self.out)
            self.assertEqual(marker.read_text(), "kept\n")
            self.assertTrue(self.has_branch("feature"))

    def test_ignored_file_created_during_verification_is_kept(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        (self.repo / ".git/info/exclude").write_text("late-note.txt\n")
        marker = wt / "late-note.txt"
        git_path = shutil.which("git", path=self.env["PATH"])
        stub = self.work / "bin/git"
        stub.write_text('''#!/bin/bash
if [ "$1" = -C ] && [ "$2" = "$FIXTURE_WORKTREE" ] && [ "${7:-}" = status ] &&
    [ ! -e "$FIXTURE_MARKER" ]; then
  "$REAL_GIT" "$@" || exit $?
  printf 'keep' > "$FIXTURE_MARKER"
  exit
fi
exec "$REAL_GIT" "$@"
''')
        stub.chmod(0o755)
        self.env.update(REAL_GIT=git_path, FIXTURE_WORKTREE=os.path.realpath(wt), FIXTURE_MARKER=str(marker))
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertIn("worktree status changed", self.out)
        self.assertEqual(marker.read_text(), "keep")
        self.assertTrue(self.has_branch("feature"))

    def disposable_artifacts(self, wt, *, with_pip=False):
        (self.repo / ".git/info/exclude").write_text(".DS_Store\n.venv/\nlocal-note.txt\n")
        nested = wt / "nested with spaces"
        nested.mkdir()
        (nested / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
        args = [] if with_pip else ["--without-pip"]
        subprocess.run([sys.executable, "-m", "venv", *args, str(wt / ".venv")],
                       check=True, capture_output=True, timeout=45)
        return nested / ".DS_Store", wt / ".venv"

    def test_verified_ignored_artifacts_preview_and_cleanup(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        finder, environment = self.disposable_artifacts(wt, with_pip=True)
        self.assertEqual(self.prune("--dry-run", "feature"), 0, self.out)
        self.assertIn("would prune feature", self.out)
        self.assertIn(".DS_Store", self.out)
        self.assertIn(".venv", self.out)
        self.assertTrue(finder.is_file())
        self.assertTrue(environment.is_dir())
        self.assertTrue(self.has_branch("feature"))
        self.assertEqual(self.prune("feature"), 0, self.out)
        self.assertFalse(wt.exists())
        self.assertFalse(self.has_branch("feature"))

    def test_link_farm_home_like_homebrew_is_a_verified_environment(self):
        # Homebrew's `home` holds links into the framework, so the venv links resolve two levels
        # away from `home`. Rebuild that layout from any interpreter, whatever runs the tests.
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        _, environment = self.disposable_artifacts(wt)
        farm = self.work / "farm/bin"
        farm.mkdir(parents=True)
        for name in ("python", "python3", f"python{sys.version_info.major}.{sys.version_info.minor}"):
            link = environment / "bin" / name
            (farm / name).symlink_to(link.resolve(strict=True))
            link.unlink()
            link.symlink_to(farm / name)
        config = environment / "pyvenv.cfg"
        config.write_text("".join(
            f"home = {farm}\n" if line.startswith("home = ") else line + "\n"
            for line in config.read_text().splitlines()))
        self.assertEqual(self.prune("--dry-run", "feature"), 0, self.out)
        self.assertIn(".venv", self.out)
        self.assertEqual(self.prune("feature"), 0, self.out)
        self.assertFalse(wt.exists())

    def test_link_outside_home_keeps_the_environment(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        _, environment = self.disposable_artifacts(wt)
        elsewhere = self.work / "elsewhere/bin"
        elsewhere.mkdir(parents=True)
        link = environment / "bin" / "python3"
        (elsewhere / "python3").symlink_to(link.resolve(strict=True))
        link.unlink()
        link.symlink_to(elsewhere / "python3")
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertTrue(environment.is_dir())

    def test_other_local_files_keep_all_merged_worktree_artifacts(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        finder, environment = self.disposable_artifacts(wt)
        for marker in (wt / "local-note.txt", wt / "untracked.txt", environment / "bin/draft.txt"):
            with self.subTest(marker=marker.name):
                marker.write_text("local work\n")
                for args in (("--dry-run", "feature"), ("--all",)):
                    self.assertEqual(self.prune(*args), 1, self.out)
                    self.assertEqual(marker.read_text(), "local work\n")
                    self.assertTrue(finder.is_file())
                    self.assertTrue(environment.is_dir())
                    self.assertTrue(self.has_branch("feature"))
                marker.unlink()

    def test_verified_artifacts_require_a_merged_pr_at_the_local_tip(self):
        tip = self.new_branch("feature", worktree=True)
        wt = self.wt("feature")
        finder, environment = self.disposable_artifacts(wt)
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.merged("feature", 5, tip)
        self.git(wt, "commit", "-q", "--allow-empty", "-m", "after merge")
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertIn("full commit history could not be matched", self.out)
        self.assertTrue(finder.is_file())
        self.assertTrue(environment.is_dir())
        self.assertTrue(self.has_branch("feature"))

    def test_same_size_edit_to_installed_source_keeps_worktree(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        _, environment = self.disposable_artifacts(wt, with_pip=True)
        source = next(environment.glob("lib/python*/site-packages/pip/__init__.py"))
        record = next(environment.glob("lib/python*/site-packages/pip-*.dist-info/RECORD"))
        source.write_bytes(b" " * source.stat().st_size)
        edited = record.stat().st_mtime_ns + 1_000_000_000
        os.utime(source, ns=(edited, edited))
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertTrue(source.is_file())
        self.assertTrue(self.has_branch("feature"))

    def test_cleanup_preserves_namesake_files_and_symlinks(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        (self.repo / ".git/info/exclude").write_text(".DS_Store\n.venv\n")
        other = self.work / "elsewhere"
        other.mkdir()
        (other / "draft.txt").write_text("elsewhere\n")
        (wt / ".venv").symlink_to(other, target_is_directory=True)
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertEqual((other / "draft.txt").read_text(), "elsewhere\n")
        (wt / ".venv").unlink()
        (wt / ".venv").mkdir()
        (wt / ".venv/notes").write_text("work\n")
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertEqual((wt / ".venv/notes").read_text(), "work\n")
        (wt / ".venv/notes").unlink()
        (wt / ".venv").rmdir()
        (wt / ".DS_Store").write_text("user data\n")
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertEqual((wt / ".DS_Store").read_text(), "user data\n")
        self.assertTrue(self.has_branch("feature"))

    def bytecode_caches(self, wt):
        """Leave ignored bytecode caches as a test run does; return their directories."""
        (self.repo / ".git/info/exclude").write_text("__pycache__\n")
        caches = [wt / "tests/__pycache__", wt / "pkg/sub/__pycache__"]
        for cache in caches:
            cache.mkdir(parents=True)
            (cache / "module.cpython-312.pyc").write_bytes(b"\xcb\r\r\n")
        return caches

    def test_bytecode_caches_preview_and_cleanup(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        caches = self.bytecode_caches(wt)
        self.assertEqual(self.prune("--dry-run", "feature"), 0, self.out)
        self.assertIn("would prune feature", self.out)
        self.assertIn("__pycache__", self.out)
        self.assertTrue(all(cache.is_dir() for cache in caches))
        self.assertEqual(self.prune("feature"), 0, self.out)
        self.assertFalse(wt.exists())
        self.assertFalse(self.has_branch("feature"))

    def test_bytecode_cache_beside_a_verified_artifact_is_pruned(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        self.bytecode_caches(wt)
        self.disposable_artifacts(wt)
        (self.repo / ".git/info/exclude").write_text("__pycache__\n.DS_Store\n.venv/\n")
        self.assertEqual(self.prune("feature"), 0, self.out)
        self.assertFalse(wt.exists())

    def test_bytecode_cache_with_anything_else_keeps_the_worktree(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        cache = self.bytecode_caches(wt)[0]
        elsewhere = self.work / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "draft.txt").write_text("elsewhere\n")
        (cache / "notes.txt").write_text("work\n")
        (cache / "nested").mkdir()
        (cache / "nested/inner.pyc").write_bytes(b"work")
        (cache / "linked.pyc").symlink_to(elsewhere / "draft.txt")
        spoilers = {"a file that is not bytecode": cache / "notes.txt",
                    "a nested directory": cache / "nested",
                    "a linked bytecode file": cache / "linked.pyc"}
        stash = self.work / "stash"
        stash.mkdir()
        for label, spoiler in spoilers.items():
            # Keep only this spoiler in the cache so that each case stands alone.
            others = [other for other in spoilers.values() if other != spoiler]
            for other in others:
                other.rename(stash / other.name)
            with self.subTest(label):
                for args in (("--dry-run", "feature"), ("--all",)):
                    self.assertEqual(self.prune(*args), 1, self.out)
                    self.assertIn("unverified ignored files", self.out)
                    self.assertTrue(spoiler.exists() or spoiler.is_symlink())
                    self.assertTrue(self.has_branch("feature"))
            for other in others:
                (stash / other.name).rename(other)
        self.assertEqual((elsewhere / "draft.txt").read_text(), "elsewhere\n")

    def test_namesake_and_linked_bytecode_cache_keeps_the_worktree(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        (self.repo / ".git/info/exclude").write_text("__pycache__\n")
        elsewhere = self.work / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "module.pyc").write_bytes(b"work")
        (wt / "tests").mkdir()
        (wt / "tests/__pycache__").symlink_to(elsewhere, target_is_directory=True)
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertEqual((elsewhere / "module.pyc").read_bytes(), b"work")
        (wt / "tests/__pycache__").unlink()
        (wt / "tests/__pycache__").write_text("a file, not a directory\n")
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertEqual((wt / "tests/__pycache__").read_text(), "a file, not a directory\n")
        self.assertTrue(self.has_branch("feature"))

    def test_tracked_bytecode_beside_an_ignored_one_keeps_the_worktree(self):
        self.new_branch("feature", worktree=True)
        wt = self.wt("feature")
        cache = wt / "tests/__pycache__"
        cache.mkdir(parents=True)
        (cache / "kept.pyc").write_bytes(b"tracked")
        self.git(wt, "add", "-f", "tests/__pycache__/kept.pyc")
        self.git(wt, "commit", "-q", "-m", "track a bytecode file")
        self.merged("feature", 5, self.git(self.repo, "rev-parse", "refs/heads/feature"))
        (self.repo / ".git/info/exclude").write_text("__pycache__\n")
        (cache / "new.pyc").write_bytes(b"ignored")
        self.assertEqual(self.prune("feature"), 1, self.out)
        self.assertEqual((cache / "kept.pyc").read_bytes(), b"tracked")
        self.assertTrue(self.has_branch("feature"))

    def claude_session_folder(self, wt):
        """Leave the empty ignored folder that a Claude Code session leaves when it enters a worktree (#198)."""
        (self.repo / ".git/info/exclude").write_text("**/.claude/.cc-writes/\n")
        folder = wt / ".claude/.cc-writes"
        folder.mkdir(parents=True)
        return folder

    def test_empty_claude_session_folder_preview_and_cleanup(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        folder = self.claude_session_folder(wt)
        self.assertEqual(self.prune("--dry-run", "feature"), 0, self.out)
        self.assertIn("would prune feature", self.out)
        self.assertIn(".claude/.cc-writes", self.out)
        self.assertTrue(folder.is_dir())
        self.assertEqual(self.prune("feature"), 0, self.out)
        self.assertFalse(wt.exists())
        self.assertFalse(self.has_branch("feature"))

    def test_nested_empty_claude_session_folders_are_pruned(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        self.claude_session_folder(wt)
        for nested in ("tests/.claude/.cc-writes", "harness/lib/pkg/.claude/.cc-writes"):
            (wt / nested).mkdir(parents=True)
        self.assertEqual(self.prune("--dry-run", "feature"), 0, self.out)
        self.assertIn("tests/.claude/.cc-writes", self.out)
        self.assertEqual(self.prune("feature"), 0, self.out)
        self.assertFalse(wt.exists())
        self.assertFalse(self.has_branch("feature"))

    def test_claude_session_folder_beside_other_artifacts_is_pruned(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        self.bytecode_caches(wt)
        self.claude_session_folder(wt)
        (self.repo / ".git/info/exclude").write_text("__pycache__\n**/.claude/.cc-writes/\n")
        self.assertEqual(self.prune("feature"), 0, self.out)
        self.assertFalse(wt.exists())

    def test_claude_session_folder_with_contents_or_elsewhere_keeps_the_worktree(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature")
        folder = self.claude_session_folder(wt)
        (self.repo / ".git/info/exclude").write_text("**/.claude/.cc-writes\n")
        elsewhere = self.work / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "draft.txt").write_text("elsewhere\n")

        def check(label, survivor):
            with self.subTest(label):
                for args in (("--dry-run", "feature"), ("--all",)):
                    self.assertEqual(self.prune(*args), 1, self.out)
                    self.assertIn("unverified ignored files", self.out)
                    self.assertTrue(survivor.exists() or survivor.is_symlink())
                    self.assertTrue(self.has_branch("feature"))

        (folder / "pending.txt").write_text("work\n")
        check("a file inside", folder / "pending.txt")
        (folder / "pending.txt").unlink()
        (folder / "nested").mkdir()
        (folder / "nested/.venv").mkdir()
        check("a nested directory, even one named like another artifact", folder / "nested")
        shutil.rmtree(folder / "nested")
        folder.rmdir()
        folder.write_text("a file, not a directory\n")
        check("a file of that name", folder)
        folder.unlink()
        (wt / ".claude").rmdir()
        (wt / ".claude").symlink_to(elsewhere, target_is_directory=True)
        (elsewhere / ".cc-writes").mkdir()
        check("a linked .claude directory", elsewhere / ".cc-writes")
        (wt / ".claude").unlink()
        (wt / "sub/.claude/.cc-writes").mkdir(parents=True)
        (wt / "sub/.claude/.cc-writes/pending.txt").write_text("work\n")
        check("a nested copy holding a file", wt / "sub/.claude/.cc-writes/pending.txt")
        (wt / "sub/.claude/.cc-writes/pending.txt").unlink()
        shutil.rmtree(wt / "sub")
        (wt / "sub").mkdir()
        (wt / "sub/.cc-writes").mkdir()
        (self.repo / ".git/info/exclude").write_text("**/.cc-writes\n")
        check("a folder outside a .claude directory", wt / "sub/.cc-writes")
        shutil.rmtree(wt / "sub")
        (wt / "linked").mkdir()
        (wt / "linked/.claude").symlink_to(elsewhere, target_is_directory=True)
        check("a nested linked .claude directory", elsewhere / ".cc-writes")
        self.assertEqual((elsewhere / "draft.txt").read_text(), "elsewhere\n")

    def test_unreadable_status_preserves_branch_and_worktree(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        stub = self.work / "bin/git"
        stub.write_text('#!/bin/sh\ncase " $* " in *" status "*) exit 2 ;; esac\nexec /usr/bin/git "$@"\n')
        stub.chmod(0o755)
        self.assertEqual(self.prune("feature"), 1)
        self.assertIn("cannot read worktree status", self.out)
        self.assertTrue(self.wt("feature").is_dir())
        self.assertTrue(self.has_branch("feature"))

    def test_failed_removal_ends_with_the_exact_terminal_command(self):
        """Outside the agent sandbox a failed `git worktree remove` keeps the branch: the ending gives
        the command to run again, naming only the blocked branches, as the agent's bot."""
        self.merged("fix/l", 112, self.new_branch("fix/l", worktree=True))
        self.new_branch("fix/open")  # no merged PR: an ordinary KEEP, left to PA's decision
        stub = self.work / "bin/git"
        stub.write_text('#!/bin/sh\ncase " $* " in *" worktree remove "*) echo "error: Operation not permitted" >&2; exit 1 ;; esac\n'
                        'exec /usr/bin/git "$@"\n')
        stub.chmod(0o755)
        self.assertEqual(self.prune("fix/l", "fix/open", HARNESS_BOT="claude"), 1)
        self.assertTrue(self.has_branch("fix/l"))
        self.assertTrue(self.wt("fix/l").is_dir())
        left, next_line = self.stdout_lines[-2:]
        self.assertTrue(left.startswith("left for PA: run the cleanup in your own terminal"), left)
        self.assertTrue(left.endswith("; decide each other KEEP line above"), left)
        self.assertTrue(next_line.startswith('next: cd "') and '/repo" && ' in next_line, next_line)
        self.assertTrue(next_line.endswith(" && harness/gh-token.sh claude -- harness/git-prune-merged.sh fix/l"), next_line)
        # Without a known bot, the placeholder stays for PA to fill.
        self.prune("fix/l")
        self.assertIn("harness/gh-token.sh <bot> -- harness/git-prune-merged.sh fix/l", self.stdout_lines[-1])

    def test_sandbox_refuses_removal_before_deleting_anything(self):
        """Issue #203: in the agent sandbox `git worktree remove` deleted tracked files, then stopped
        at a protected agent path. The prune refuses there before removing anything and hands the
        agent the same command to run with the sandbox off."""
        tip = self.new_branch("fix/n", worktree=True)
        (self.wt("fix/n") / "tracked.txt").write_text("tracked\n")
        self.git(self.wt("fix/n"), "add", "tracked.txt")
        self.git(self.wt("fix/n"), "commit", "-qm", "add a tracked file")
        self.merged("fix/n", 114, self.git(self.repo, "rev-parse", "refs/heads/fix/n"))
        self.assertNotEqual(tip, self.git(self.repo, "rev-parse", "refs/heads/fix/n"))
        calls = self.work / "remove-calls"
        stub = self.work / "bin/git"
        stub.write_text(f'#!/bin/sh\ncase " $* " in *" worktree remove "*) echo called >> "{calls}" ;; esac\n'
                        'exec /usr/bin/git "$@"\n')
        stub.chmod(0o755)
        for marker in ({"SANDBOX_RUNTIME": "1"}, {"CODEX_SANDBOX": "seatbelt"}):
            with self.subTest(marker=marker):
                self.assertEqual(self.prune("--dry-run", "fix/n", **marker), 0, self.out)
                self.assertIn("removing worktree", self.out)
                self.assertIn("(outside ", self.out)
                self.assertEqual(self.prune("fix/n", HARNESS_BOT="claude", **marker), 1, self.out)
                self.assertFalse(calls.exists(), "git worktree remove ran in the sandbox")
                self.assertIn("KEEP fix/n: removing worktree", self.out)
                self.assertTrue(self.has_branch("fix/n"))
                self.assertEqual(self.git(self.wt("fix/n"), "status", "--porcelain"), "")
                left, next_line = self.stdout_lines[-2:]
                self.assertTrue(left.startswith(
                    "left for PA: approve the agent running the cleanup outside its sandbox"), left)
                self.assertTrue(next_line.endswith(
                    " && harness/gh-token.sh claude -- harness/git-prune-merged.sh fix/n"), next_line)
        # With the sandbox off, the same command removes the worktree and the branch.
        self.assertEqual(self.prune("fix/n"), 0, self.out)
        self.assertFalse(self.has_branch("fix/n"))
        self.assertFalse(self.wt("fix/n").exists())

    def test_removal_that_fails_part_way_restores_the_tracked_files(self):
        """A removal that deletes tracked files and then fails leaves the worktree as it was."""
        self.new_branch("fix/o", worktree=True)
        (self.wt("fix/o") / "tracked.txt").write_text("tracked\n")
        self.git(self.wt("fix/o"), "add", "tracked.txt")
        self.git(self.wt("fix/o"), "commit", "-qm", "add a tracked file")
        self.merged("fix/o", 115, self.git(self.repo, "rev-parse", "refs/heads/fix/o"))
        stub = self.work / "bin/git"
        stub.write_text('#!/bin/sh\ncase " $* " in *" worktree remove "*) rm -f "$3/tracked.txt"\n'
                        '  echo "error: failed to delete: Operation not permitted" >&2; exit 1 ;; esac\n'
                        'exec /usr/bin/git "$@"\n')
        stub.chmod(0o755)
        self.assertEqual(self.prune("fix/o"), 1, self.out)
        self.assertIn("KEEP fix/o: git worktree remove failed", self.out)
        self.assertTrue((self.wt("fix/o") / "tracked.txt").is_file())
        self.assertEqual(self.git(self.wt("fix/o"), "status", "--porcelain"), "")
        self.assertTrue(self.has_branch("fix/o"))

    def test_tip_change_during_verification_preserves_worktree(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        # The first index read comes after the tip was matched to its PR and before any removal.
        stub = self.work / "bin/git"
        stub.write_text("""#!/bin/bash
if [ "$3 $4" = "ls-files -v" ] && [ ! -e "$MOVED" ]; then
  touch "$MOVED"
  /usr/bin/git -C "$2" commit --allow-empty -qm later
fi
exec /usr/bin/git "$@"
""")
        stub.chmod(0o755)
        self.assertEqual(self.prune("feature", MOVED=str(self.work / "moved")), 1)
        self.assertIn("tip changed", self.out)
        self.assertTrue(self.wt("feature").is_dir())
        self.assertTrue(self.has_branch("feature"))

    def test_ambiguous_registration_keeps_one_branch_and_continues_the_batch(self):
        for number, branch in enumerate(("first", "ambiguous", "last"), 1):
            self.merged(branch, number, self.new_branch(branch, worktree=True))
        duplicate = self.work / "duplicate"
        self.git(self.repo, "worktree", "add", "-q", "--force", str(duplicate), "ambiguous")
        self.assertEqual(self.prune("first", "ambiguous", "last"), 1, self.out)
        self.assertFalse(self.has_branch("first"))
        self.assertFalse(self.has_branch("last"))
        self.assertTrue(self.has_branch("ambiguous"))
        self.assertTrue(self.wt("ambiguous").is_dir())
        self.assertTrue(duplicate.is_dir())
        self.assertIn("pruned 2: first, last; kept 1: ambiguous", self.out)
        self.assertNotIn("refused; nothing changed", self.out)

    def test_locked_worktree_is_kept_in_preview_and_execution(self):
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        self.git(self.repo, "worktree", "lock", str(self.wt("feature")))
        for args in (("--dry-run", "feature"), ("feature",)):
            self.assertEqual(self.prune(*args), 1, self.out)
            self.assertIn("worktree is locked", self.out)
            self.assertTrue(self.wt("feature").is_dir())
            self.assertTrue(self.has_branch("feature"))

    def test_origin_userinfo_is_supported_and_never_echoed_on_refusal(self):
        self.merged("feature", 5, self.new_branch("feature"))
        self.git(self.repo, "remote", "set-url", "origin", "https://fixture-only@github.com/example/demo.git")
        self.assertEqual(self.prune("--dry-run", "feature"), 0, self.out)
        self.assertNotIn("fixture-only", self.out)
        self.git(self.repo, "remote", "set-url", "origin", "ssh://github.com/example/demo.git")
        self.assertEqual(self.prune("--dry-run", "feature"), 0, self.out)
        self.git(self.repo, "remote", "set-url", "origin", "https://fixture-only@example.invalid/demo.git")
        self.assertEqual(self.prune("--dry-run", "feature"), 2, self.out)
        self.assertNotIn("fixture-only", self.out)

    def test_in_use_worktree_with_trailing_newline_is_kept_from_nested_directory(self):
        wt = self.work / "worktree\n"
        self.git(self.repo, "worktree", "add", "-qb", "feature", str(wt))
        self.merged("feature", 5, self.git(wt, "rev-parse", "HEAD"))
        nested = wt / "nested"
        nested.mkdir()
        for args in (("--dry-run", "feature"), ("feature",)):
            self.assertEqual(self.prune(*args, cwd=nested), 1, self.out)
            self.assertIn("run from another checkout", self.out)
            self.assertTrue(wt.is_dir())
            self.assertTrue(self.has_branch("feature"))

    def test_f_dry_run_deletes_nothing(self):
        self.merged("fix/f", 106, self.new_branch("fix/f", worktree=True))
        self.assertEqual(self.prune("--dry-run", "fix/f"), 0)
        self.assertTrue(self.has_branch("fix/f"))
        self.assertTrue(self.wt("fix/f").exists())
        self.assertIn("would prune fix/f", self.out)
        self.assertEqual(self.stdout_lines[-1], "next: /dev-delete-merged-branches fix/f (without --dry-run)")

    def test_half_removed_worktree_ends_with_the_terminal_command(self):
        """Issue #169: the directory is gone but the sandbox keeps its record in .git/worktrees, which
        `git worktree prune` cannot drop (silently). The branch is kept as blocked, with PA's command."""
        self.merged("fix/m", 113, self.new_branch("fix/m", worktree=True))
        shutil.rmtree(self.wt("fix/m"))
        stub = self.work / "bin/git"
        stub.write_text('#!/bin/sh\ncase " $* " in *" worktree prune"*) exit 0 ;; esac\nexec /usr/bin/git "$@"\n')
        stub.chmod(0o755)
        self.assertEqual(self.prune("fix/m", HARNESS_BOT="claude", SANDBOX_RUNTIME="1"), 1)
        self.assertTrue(self.has_branch("fix/m"))
        self.assertIn("KEEP fix/m: the record of removed worktree", self.out)
        self.assertTrue(self.stdout_lines[-2].startswith(
            "left for PA: approve the agent running the cleanup outside its sandbox"), self.stdout_lines[-2])
        self.assertTrue(self.stdout_lines[-1].endswith(" && harness/gh-token.sh claude -- harness/git-prune-merged.sh fix/m"),
                        self.stdout_lines[-1])
        stub.unlink()  # In PA's terminal the record can be dropped, and the same command prunes.
        self.assertEqual(self.prune("fix/m"), 0, self.out)
        self.assertFalse(self.has_branch("fix/m"))

    def test_g_one_good_one_bad(self):
        self.merged("fix/g1", 107, self.new_branch("fix/g1"))
        self.new_branch("fix/g2")
        self.assertEqual(self.prune("fix/g1", "fix/g2"), 1)
        self.assertFalse(self.has_branch("fix/g1"))
        self.assertTrue(self.has_branch("fix/g2"))
        self.assertEqual(self.stdout_lines[-3], "done: pruned 1: fix/g1; kept 1: fix/g2")

    def test_h_no_such_local_branch(self):
        self.assertEqual(self.prune("fix/nope"), 1)
        self.assertIn("no such local branch", self.out)

    def test_i_run_from_inside_the_branch_worktree(self):
        self.merged("fix/i", 109, self.new_branch("fix/i", worktree=True))
        self.assertEqual(self.prune("fix/i", cwd=self.wt("fix/i")), 1)
        self.assertTrue(self.has_branch("fix/i"))
        self.assertTrue(self.wt("fix/i").exists())
        self.assertIn("run from another checkout", self.out)

    def test_j_worktree_directory_already_gone(self):
        self.merged("fix/j", 110, self.new_branch("fix/j", worktree=True))
        shutil.rmtree(self.wt("fix/j"))
        self.assertEqual(self.prune("fix/j"), 0)
        self.assertFalse(self.has_branch("fix/j"))
        self.assertNotIn("branch refs/heads/fix/j", self.git(self.repo, "worktree", "list", "--porcelain"))

    def test_k_github_unreachable(self):
        self.merged("fix/k", 111, self.new_branch("fix/k"))
        self.assertEqual(self.prune("fix/k", GH_FAIL="1"), 1)
        self.assertTrue(self.has_branch("fix/k"))
        self.assertIn("could not ask GitHub (HTTP 401: Bad credentials", self.out)

    def test_silent_github_failure_is_not_read_as_no_pull_request(self):
        branch, _ = self.rebased_and_squashed(pr_branch="different-pr-head")
        (self.work / "open").write_text(f"{branch} 139\n")
        stub = self.work / "bin/gh"
        failed = self.work / "failed-once"
        stub.write_text(stub.read_text().replace(
            "case ", f'[ -e "{failed}" ] || {{ touch "{failed}"; exit 1; }}\ncase ', 1))
        self.assertEqual(self.prune("--all"), 1, self.out)
        self.assertIn(f"KEEP {branch}: could not ask GitHub (gh failed without a message)", self.out)
        self.assertTrue(self.has_branch(branch))

    # --- what the core version adds

    def test_main_and_master_are_protected_without_harness_toml(self):
        self.git(self.repo, "rm", "-q", "harness.toml")
        self.git(self.repo, "commit", "-q", "-m", "no harness.toml")
        self.merged("main", 120, self.git(self.repo, "rev-parse", "main"))
        self.assertEqual(self.prune("main"), 1)
        self.assertIn("KEEP main: protected branch name", self.out)
        # Without harness.toml, a standing branch of another repository is an ordinary name.
        self.merged("standing", 121, self.new_branch("standing"))
        self.assertEqual(self.prune("standing"), 0)

    def test_a_refused_harness_toml_stops_before_anything(self):
        (self.repo / "harness.toml").write_text('profile = "plugin"\nprotected_branches = "standing"\n')
        self.merged("fix/t", 122, self.new_branch("fix/t"))
        self.assertEqual(self.prune("fix/t"), 2)
        self.assertTrue(self.has_branch("fix/t"))
        self.assertIn("unknown key, or wrong type: protected_branches", self.out)
        self.assertIn("done: refused; nothing changed", self.out)

    def test_all_prunes_merged_branches_and_leaves_open_ones_quietly(self):
        self.merged("fix/m", 130, self.new_branch("fix/m", worktree=True))
        self.new_branch("fix/open")
        self.merged("standing", 131, self.new_branch("standing"))
        self.assertEqual(self.prune("--all"), 0)
        self.assertFalse(self.has_branch("fix/m"))
        self.assertTrue(self.has_branch("fix/open"))
        self.assertTrue(self.has_branch("standing"))
        self.assertTrue(self.has_branch("main"))
        self.assertNotIn("KEEP", self.out)
        self.assertEqual(self.stdout_lines[-3:], [
            "done: pruned 1: fix/m; 1 without a merged pull request, left alone",
            "left for PA: nothing",
            "next: /dev-status",
        ])

    def test_all_reports_a_merged_branch_it_must_keep(self):
        self.merged("fix/late", 132, self.new_branch("fix/late", worktree=True))
        self.git(self.wt("fix/late"), "commit", "-q", "--allow-empty", "-m", "late work")
        self.assertEqual(self.prune("--all"), 1)
        self.assertIn("KEEP fix/late:", self.out)
        self.assertEqual(self.stdout_lines[-1], "next: fix what a KEEP line names, then /dev-delete-merged-branches <branch>")

    def test_usage_errors_end_with_the_output_rule(self):
        for args in ((), ("--all", "fix/x"), ("--bogus",)):
            with self.subTest(args=args):
                self.assertEqual(self.prune(*args), 2)
                self.assertIn("done: refused; nothing changed", self.out)
                self.assertIn("next: /dev-delete-merged-branches", self.out)

    def test_not_a_github_origin_is_refused(self):
        self.git(self.repo, "remote", "set-url", "origin", "https://example.invalid/demo.git")
        self.new_branch("fix/o")
        self.assertEqual(self.prune("fix/o"), 2)
        self.assertIn("origin is not a GitHub remote", self.out)


class ProtectedBranchesConfTest(unittest.TestCase):
    """conf.awk accepts `protected_branches` as a top-level array, and only as one."""

    def parse(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
            f.write(text)
        self.addCleanup(os.unlink, f.name)
        return subprocess.run(["awk", "-f", str(CONF_AWK), f.name], capture_output=True, text=True)

    def test_an_array_is_accepted(self):
        result = self.parse('profile = "plugin"\nprotected_branches = ["one", "two"]\n')
        self.assertEqual(result.returncode, 0)
        self.assertIn("conf\tprotected_branches\tone two", result.stdout)

    def test_a_string_or_a_table_key_is_refused(self):
        for text in ('protected_branches = "one"\n', '[gate]\nprotected_branches = ["one"]\n'):
            with self.subTest(text=text):
                result = self.parse(text)
                self.assertEqual(result.returncode, 1)
                self.assertIn("protected_branches", result.stderr)


if __name__ == "__main__":
    unittest.main()
