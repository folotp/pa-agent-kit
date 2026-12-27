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

from repo_fixtures import clone_local, install_gh_graphql_stub, install_macos_grep

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "harness" / "git-prune-merged.sh"
CONF_AWK = ROOT / "harness" / "conf.awk"
CLEANUP_LIB = ROOT / "harness" / "lib" / "branch-cleanup.sh"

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

    def test_branch_already_in_main_is_pruned_without_a_repository_wide_read(self):
        self.unrelated_prs(3)
        self.git(self.repo, "branch", "fix/fresh", "main")
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertTrue(self.has_branch("fix/fresh"))  # less than 24 hours old
        self.assertEqual(len(self.calls()), 1)
        self.age("fix/fresh")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertFalse(self.has_branch("fix/fresh"))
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

    # --- merged work that a replay, a PR or a branch name does not show (issue #357)

    ROWS = [f"| row {n} | value {n} |\n" for n in range(6)]

    def commit_file(self, cwd, content, message="edit the table", name="table.md"):
        (cwd / name).write_bytes(content if isinstance(content, bytes) else content.encode())
        self.git(cwd, "add", name)
        self.git(cwd, "commit", "-qm", message)
        return self.git(cwd, "rev-parse", "HEAD")

    def rebased_with_changed_context(self, *, local=None, merged=None):
        """A one-commit branch, and the merged PR's copy of it over edits to the adjacent rows.

        LOCAL and MERGED replace row 3 on each side (the same new row by default). The PR commit
        keeps the author date, as a rebase does. Returns the branch's tip and the PR's commit.
        """
        rows, new_row = self.ROWS, "| row 3 | changed |\n"
        self.commit_file(self.repo, "".join(rows), "add the table")
        self.git(self.repo, "worktree", "add", "-qb", "feature", str(self.wt("feature")))
        tip = self.commit_file(self.wt("feature"), "".join([*rows[:3], local or new_row, *rows[4:]]))
        moved = ["| row 2 | moved |\n", merged or new_row, "| row 4 | moved |\n"]
        base = self.commit_file(self.repo, "".join([*rows[:2], moved[0], rows[3], moved[2], rows[5]]), "move rows")
        date = self.git(self.repo, "show", "-s", "--format=%ad", "--date=raw", tip)
        self.git(self.repo, "switch", "-qc", "rewritten")
        self.commit_file(self.repo, "".join([*rows[:2], *moved, rows[5]]))
        self.git(self.repo, "commit", "-q", "--amend", "--no-edit", "--date", date)
        head = self.git(self.repo, "rev-parse", "HEAD")
        self.git(self.repo, "switch", "-q", "main")
        self.git(self.repo, "branch", "-qD", "rewritten")
        self.assertEqual(self.git(self.repo, "rev-parse", f"{head}^"), base)
        self.record_pr(head)
        return tip, head

    def record_pr(self, *commits, number=350):
        self.fixture.write_text(f"other-name {number} {commits[-1]}\n")
        self.commits.write_text("".join(f"{number} {oid}\n" for oid in commits))

    def assert_kept(self, branch="feature"):
        self.assertEqual(self.prune(branch), 1, self.out)
        self.assertIn(f"KEEP {branch}: no merged pull request matches this branch", self.out)
        self.assertTrue(self.has_branch(branch))
        self.assertTrue(self.wt(branch).is_dir())

    def age(self, *branches, worktrees=()):
        """Move refs and worktree HEADs past the 24-hour window that --all leaves alone."""
        for path in [*(self.repo / ".git/refs/heads" / b for b in branches),
                     *(self.repo / ".git/worktrees" / w.name.replace(" ", "-") / "HEAD" for w in worktrees)]:
            os.utime(path, (0, 0))

    def origin_main(self, commit="main"):
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", commit)

    def detached(self, name="spare", commit="main"):
        wt = self.work / name
        self.git(self.repo, "worktree", "add", "-q", "--detach", str(wt), commit)
        return wt.resolve()

    def test_rebase_over_changed_context_is_proved_without_a_replay(self):
        tip, head = self.rebased_with_changed_context()
        # The fixture must defeat the replay, or it would not exercise the fallback.
        patch = subprocess.run(["git", "diff", f"{tip}^", tip], cwd=self.repo, env=self.env,
                               check=True, capture_output=True).stdout
        self.git(self.repo, "switch", "-q", "--detach", f"{head}^")
        replay = subprocess.run(["git", "apply", "--check"], cwd=self.repo, env=self.env, input=patch, capture_output=True)
        self.assertNotEqual(replay.returncode, 0)
        self.git(self.repo, "switch", "-q", "main")
        self.assertEqual(self.prune("--dry-run", "feature"), 0, self.out)
        self.assertIn(f"PR #350 merged from another branch; equivalent commit changes through local tip {tip[:7]}", self.out)
        self.assertTrue(self.has_branch("feature"))
        self.assertEqual(self.prune("feature"), 0, self.out)
        self.assertFalse(self.has_branch("feature"))
        self.assertFalse(self.wt("feature").exists())

    def test_rebase_over_changed_context_keeps_a_local_change_and_its_revert(self):
        tip, head = self.rebased_with_changed_context()
        wt = self.wt("feature")
        self.commit_file(wt, "local only\n", "local-only work", "extra")
        self.git(wt, "revert", "--no-edit", "HEAD")
        self.assertEqual(self.git(wt, "rev-parse", "HEAD^{tree}"), self.git(wt, "rev-parse", f"{tip}^{{tree}}"))
        self.assert_kept()
        # The same pair before the merged change must not shift the pairing either.
        self.git(wt, "reset", "-q", "--hard", f"{tip}^")
        self.commit_file(wt, "local only\n", "local-only work", "extra")
        self.git(wt, "revert", "--no-edit", "HEAD")
        self.git(wt, "cherry-pick", tip)
        self.assert_kept()

    def test_rebase_fallback_keeps_any_other_difference(self):
        for label, local, merged in (
                ("whitespace", "| row 3 | changed | \n", None),
                ("text", "| row 3 | local |\n", None)):
            with self.subTest(label):
                self.setUp()
                self.rebased_with_changed_context(local=local, merged=merged)
                self.assert_kept()

    def test_rebase_fallback_keeps_text_hidden_after_a_nul_byte(self):
        """Shell variables and git patch-id drop text after a NUL byte; the comparison must not."""
        # Git calls a file binary only when a NUL is in its first 8000 bytes.
        self.ROWS = ["x" * 9000 + "\n", *PruneTest.ROWS[1:]]
        self.rebased_with_changed_context(local="row\0local\n", merged="row\0merged\n")
        self.assert_kept()

    def test_rebase_fallback_requires_the_same_author_date_and_mode(self):
        for label, change in (("author date", ["--date", "2001-02-03T04:05:06Z"]), ("author", ["--author", "Other <o@example.invalid>"]),
                              ("mode", [])):
            with self.subTest(label):
                self.setUp()
                self.rebased_with_changed_context()
                wt = self.wt("feature")
                if label == "mode":
                    (wt / "table.md").chmod(0o755)
                    self.git(wt, "add", "table.md")
                self.git(wt, "commit", "-q", "--amend", "--no-edit", *change)
                self.assert_kept()

    def test_ancestor_of_origin_main_is_merged_without_a_pull_request(self):
        self.git(self.repo, "worktree", "add", "-qb", "leftover", str(self.wt("leftover")))
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "main moves on")
        self.assertEqual(self.prune("leftover"), 1, self.out)  # no origin/main yet: no proof
        self.origin_main()
        self.age("leftover", worktrees=[self.wt("leftover")])
        self.assertEqual(self.prune("--all", "--dry-run"), 0, self.out)
        self.assertIn("would prune leftover (no commits beyond origin/main), removing worktree", self.out)
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertFalse(self.has_branch("leftover"))
        self.assertFalse(self.wt("leftover").exists())

    def test_one_commit_beyond_origin_main_keeps_the_branch(self):
        self.origin_main()
        self.new_branch("feature", worktree=True)
        self.age("feature", worktrees=[self.wt("feature")])
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("1 without a merged pull request, left alone", self.out)
        self.assert_kept()

    def test_ancestor_of_origin_main_with_an_open_pr_is_kept(self):
        self.git(self.repo, "branch", "leftover")
        self.origin_main()
        self.age("leftover")
        (self.work / "open").write_text("leftover 139\n")
        self.assertEqual(self.prune("leftover"), 1, self.out)
        self.assertIn("open pull request #139", self.out)
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertTrue(self.has_branch("leftover"))

    def test_all_leaves_a_checkout_a_session_just_created(self):
        """A branch made for a session has no commits yet, so it is an ancestor of main too."""
        self.origin_main()
        self.git(self.repo, "worktree", "add", "-qb", "fresh", str(self.wt("fresh")))
        spare = self.detached()
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("skipped fresh (no commits beyond origin/main): created or moved in the last 24 hours", self.out)
        self.assertIn(f" && harness/git-prune-merged.sh --worktree {spare}\n", self.out)
        self.assertIn("nothing pruned; 2 changed in the last 24 hours, left alone", self.out)
        self.assertTrue(self.wt("fresh").is_dir())
        self.assertTrue(spare.is_dir())
        # An old branch checked out today is in use as well.
        self.age("fresh")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertTrue(self.has_branch("fresh"))
        self.assertEqual(self.prune("--dry-run", "--worktree", str(spare)), 0, self.out)
        self.assertIn("created or moved in the last 24 hours, so a session may be using it)", self.out)
        self.assertEqual(self.prune("fresh", "--worktree", str(spare)), 0, self.out)  # named: PA's choice
        self.assertFalse(self.has_branch("fresh"))
        self.assertFalse(spare.exists())

    def test_local_claude_settings_keep_the_worktree_and_say_why(self):
        self.git(self.repo, "worktree", "add", "-qb", "leftover", str(self.wt("leftover")))
        self.origin_main()
        self.age("leftover", worktrees=[self.wt("leftover")])
        (self.repo / ".git/info/exclude").write_text(".DS_Store\n.claude/settings.local.json\n")
        settings = self.wt("leftover") / ".claude/settings.local.json"
        settings.parent.mkdir()
        settings.write_text("private-marker\n")
        (settings.parent / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("KEEP leftover: worktree", self.out)
        self.assertIn("left for PA: decide each KEEP line above", self.out)
        self.assertEqual(self.prune("leftover"), 1, self.out)
        self.assertIn(".claude/settings.local.json is always kept because it can hold local permissions", self.out)
        self.assertNotIn("private-marker", self.out)
        self.assertTrue(settings.exists())
        settings.unlink()
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertFalse(self.wt("leftover").exists())

    def test_detached_worktree_of_a_merged_pr_is_removed(self):
        first = self.new_branch("feature", worktree=True)
        second = self.commit_file(self.wt("feature"), "more\n")
        self.git(self.repo, "worktree", "remove", str(self.wt("feature")))
        self.git(self.repo, "branch", "-qD", "feature")
        self.record_pr(first, second, number=322)
        spare = self.detached("spare copy", first)  # not the PR's last commit
        self.age(worktrees=[spare])
        quoted = str(spare).replace(" ", "\\ ")
        self.assertEqual(self.prune("--all", "--dry-run"), 0, self.out)
        self.assertIn(f"would prune --worktree {quoted} (detached; PR #322 merged;", self.out)
        self.assertIn(f"next: /dev-delete-merged-branches --worktree {quoted} (without --dry-run)", self.out)
        self.assertTrue(spare.is_dir())
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertFalse(spare.exists())
        self.assertNotIn("spare", self.git(self.repo, "worktree", "list"))

    def test_detached_worktree_with_unmerged_commits_goes_to_pa_with_exact_commands(self):
        self.origin_main()
        spare = self.detached()
        self.git(spare, "commit", "-q", "--allow-empty", "-m", "only here")
        self.age(worktrees=[spare])
        self.assertEqual(self.prune("--all"), 0, self.out)  # reported, and the run does not fail
        self.assertIn(f"KEEP --worktree {spare}: detached at", self.out)
        tip = self.git(spare, "rev-parse", "HEAD")
        self.assertIn(f"git log --oneline {tip} --not --remotes=origin", self.out)
        self.assertIn(f"git worktree remove {spare}", self.out)
        self.assertIn("nothing pruned; 1 left alone with a KEEP line", self.out)
        self.assertIn("left for PA: decide each KEEP line above", self.out)
        self.assertEqual(self.prune("--worktree", str(spare)), 1, self.out)
        self.assertTrue(spare.is_dir())

    def test_detached_worktree_passes_the_same_local_checks(self):
        self.origin_main()
        spare = self.detached()
        (spare / "notes.txt").write_text("scratch\n")
        self.assertEqual(self.prune("--worktree", str(spare)), 1, self.out)
        self.assertIn("uncommitted or untracked files", self.out)
        (spare / "notes.txt").unlink()
        self.assertEqual(self.prune("--worktree", ".", cwd=spare), 1, self.out)
        self.assertIn("run from another checkout", self.out)
        self.git(spare, "bisect", "start")
        self.assertEqual(self.prune("--worktree", str(spare)), 1, self.out)
        self.assertIn("a Git operation is in progress", self.out)
        self.git(spare, "bisect", "reset")
        self.assertEqual(self.prune("--worktree", str(spare), SANDBOX_RUNTIME="1"), 1, self.out)
        self.assertIn("must run outside Claude Code's sandbox", self.out)
        self.assertTrue(self.stdout_lines[-1].endswith(
            f" && harness/git-prune-merged.sh --worktree {spare}"), self.out)
        self.assertTrue((spare / "harness.toml").exists())

    def test_detached_head_moved_during_verification_is_kept(self):
        self.origin_main()
        spare = self.detached()
        shim = self.work / "bin/git"
        # The first status read happens after the proof: move HEAD to an unproven commit there.
        shim.write_text(f"""#!/bin/bash
case " $* " in *" status "*)
  if [ ! -e "{self.work}/moved" ]; then
    touch "{self.work}/moved"
    /usr/bin/git -C "{spare}" commit -q --allow-empty -m late
  fi ;;
esac
exec /usr/bin/git "$@"
""")
        shim.chmod(0o755)
        self.assertEqual(self.prune("--worktree", str(spare)), 1, self.out)
        self.assertTrue((self.work / "moved").exists())
        self.assertTrue(spare.is_dir())

    def test_worktree_option_refuses_a_branch_checkout_the_primary_and_an_unknown_path(self):
        self.origin_main()
        self.git(self.repo, "worktree", "add", "-qb", "leftover", str(self.wt("leftover")))
        self.git(self.repo, "switch", "-q", "--detach")
        for path in (self.wt("leftover"), self.repo, self.work / "missing"):
            with self.subTest(path=path):
                self.assertEqual(self.prune("--worktree", str(path)), 1, self.out)
                self.assertIn("not a linked worktree with a detached HEAD", self.out)
        self.assertTrue(self.wt("leftover").is_dir())
        self.assertEqual(self.prune("--worktree"), 2)
        self.assertEqual(self.prune("--all", "--worktree", str(self.repo)), 2)

    def test_only_the_proved_stale_record_of_a_detached_worktree_is_dropped(self):
        self.origin_main()
        merged, unmerged = self.detached("merged-spare"), self.detached("unmerged-spare")
        self.git(unmerged, "commit", "-q", "--allow-empty", "-m", "only here")
        tip = self.git(unmerged, "rev-parse", "HEAD")
        self.age(worktrees=[merged, unmerged])
        shutil.rmtree(merged)
        shutil.rmtree(unmerged)
        # A missing directory is not proof of recent use, and --all must not sweep other records.
        self.assertEqual(self.prune("--all"), 0, self.out)
        records = self.git(self.repo, "worktree", "list")
        self.assertNotIn("/merged-spare", records)
        self.assertIn("/unmerged-spare", records)  # the last reference to its commit
        self.assertIn(f"git log --oneline {tip} --not --remotes=origin", self.out)

    def rebased_text(self, base, local, moved, merged):
        """Whole-file version of rebased_with_changed_context: BASE and its local edit LOCAL, then
        main's rewrite MOVED and the PR commit MERGED on it, with the local author date."""
        self.commit_file(self.repo, base, "add the file")
        self.git(self.repo, "worktree", "add", "-qb", "feature", str(self.wt("feature")))
        tip = self.commit_file(self.wt("feature"), local)
        date = self.git(self.repo, "show", "-s", "--format=%ad", "--date=raw", tip)
        self.commit_file(self.repo, moved, "change the context")
        self.git(self.repo, "switch", "-q", "--detach")
        self.commit_file(self.repo, merged)
        self.git(self.repo, "commit", "-q", "--amend", "--no-edit", "--date", date)
        self.record_pr(self.git(self.repo, "rev-parse", "HEAD"))
        self.git(self.repo, "switch", "-q", "main")

    def test_rebase_fallback_keeps_the_same_lines_changed_in_another_section(self):
        """Equal changed lines are no proof when the file repeats them: the text must settle the place."""
        def section(name, enabled="false", mode="a", retries=3):
            return f"[{name}]\nmode = {mode}\nenabled = {enabled}\nretries = {retries}\n\n"
        s0, s1 = section("s0"), section("s1")
        cases = {
            "other section": (s0 + s1, s0 + section("s1", "true"),
                              section("n42") + s0 + section("s1", mode="b", retries=4),
                              section("n42") + section("s0", "true") + section("s1", mode="b", retries=4)),
            "swapped sections": (s0 + s1, s0 + section("s1", "true"), s1 + s0, s1 + section("s0", "true")),
            "insertion after a repeated line": ("a\nx\nb\nx\nc\n", "a\nx\nb\nx\nnew\nc\n",
                                                "a\nx\nb2\nx\nc2\n", "a\nx\nnew\nb2\nx\nc2\n"),
        }
        for label, texts in cases.items():
            with self.subTest(label):
                self.setUp()
                self.rebased_text(*texts)
                self.assert_kept()

    def test_rebase_fallback_accepts_an_insertion_beside_one_unique_line(self):
        self.rebased_text("a\nb\nc\n", "a\nb\nnew\nc\n", "a2\nb\nc2\n", "a2\nb\nnew\nc2\n")
        self.assertEqual(self.prune("--dry-run", "feature"), 0, self.out)
        self.assertIn("PR #350 merged", self.out)

    def test_all_fails_when_a_check_cannot_be_made_after_a_lenient_target(self):
        """A target with no commits to lose must not make the next target's failure informational."""
        self.git(self.repo, "worktree", "add", "-qb", "aaa", str(self.wt("aaa")))
        self.origin_main()
        self.age("aaa", worktrees=[self.wt("aaa")])
        self.new_branch("bbb", worktree=True)  # its commit needs the repository-wide read, which fails
        (self.wt("aaa") / "draft.txt").write_text("work\n")
        self.env["GH_MERGED_LIST_FAIL"] = "1"
        self.assertEqual(self.prune("--all"), 1, self.out)
        self.assertIn("KEEP aaa: worktree", self.out)
        self.assertIn("KEEP bbb: could not list merged pull requests", self.out)
        self.assertIn("kept 1: bbb; 1 left alone with a KEEP line", self.out)
        # Local files beside commits of a merged PR are a failure, also right after a lenient target.
        self.merged("ccc", 5, self.new_branch("ccc", worktree=True))
        (self.wt("ccc") / "draft.txt").write_text("work\n")
        self.assertEqual(self.prune("--all"), 1, self.out)
        self.assertIn("kept 2: bbb, ccc; 1 left alone with a KEEP line", self.out)

    def test_all_fails_when_git_cannot_list_the_worktrees(self):
        self.detached()
        (self.repo / ".git/worktrees/spare/locked").mkdir()  # git reads this file while listing
        self.assertEqual(self.prune("--all"), 1, self.out)
        self.assertIn("KEEP detached worktrees: cannot read worktree registrations", self.out)

    def test_all_fails_on_an_unverifiable_checkout_of_main(self):
        self.origin_main()
        spare = self.detached()
        self.age(worktrees=[spare])
        (self.repo / ".git/worktrees/spare/index").write_bytes(b"corrupt")
        self.assertEqual(self.prune("--all"), 1, self.out)
        self.assertIn("cannot read worktree index", self.out)

    def test_rebase_fallback_keeps_a_unique_line_that_sits_in_another_section(self):
        def text(s0, s1, mode):
            return f"[s0]\nenabled = {s0}\nmode = {mode}\n[s1]\nenabled = {s1}\nmode = {mode}\n[end]\n"
        self.rebased_text(text("true", "false", "a"), text("true", "true", "a"),
                          text("false", "true", "b"), text("true", "true", "b"))
        self.assert_kept()

    def test_an_alias_of_main_never_deletes_main(self):
        self.origin_main()
        self.git(self.repo, "symbolic-ref", "refs/heads/trunk", "refs/heads/main")
        self.age("main", "trunk")
        for args, status in ((["--all"], 0), (["trunk"], 1)):
            with self.subTest(args=args):
                self.assertEqual(self.prune(*args), status, self.out)
                self.assertIn("KEEP trunk: alias of refs/heads/main", self.out)
                self.assertTrue(self.has_branch("main"))

    def test_another_spelling_of_a_branch_is_not_that_branch(self):
        """On a case-insensitive disk Git resolves MAIN to main, past the protected-name check."""
        self.origin_main()
        self.git(self.repo, "worktree", "add", "-qb", "feature", str(self.wt("feature")))
        for name in ("MAIN", "Feature"):
            with self.subTest(name):
                self.assertEqual(self.prune(name), 1, self.out)
                self.assertIn(f"KEEP {name}: no such local branch", self.out)
        self.assertTrue(self.has_branch("main"))
        self.assertTrue(self.has_branch("feature"))

    def test_missing_directory_is_found_with_relative_worktree_paths(self):
        """Git 2.48 and later removes the leftovers; an older Git must refuse and delete nothing.

        `worktree.useRelativePaths` came with Git 2.48, which marks such a repository with an
        extension that an older Git (2.43 in the cloud containers, #388) refuses to open.
        """
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        wt = self.wt("feature").resolve()
        record = self.repo.resolve() / ".git/worktrees" / wt.name
        (record / "gitdir").write_text(os.path.relpath(wt / ".git", record) + "\n")
        shutil.rmtree(wt)
        # The lookup is the core's own code: check it on every version, before the extension is set.
        lookup = subprocess.run(["bash", "-c", 'source "$1" && worktree_git_dir "$2"', "lookup", str(CLEANUP_LIB), str(wt)],
                                cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual((lookup.returncode, lookup.stdout), (0, f"{record}\n"), lookup.stderr)

        self.git(self.repo, "config", "core.repositoryFormatVersion", "1")
        self.git(self.repo, "config", "extensions.relativeWorktrees", "true")
        # Ask Git itself, not the code under test, whether it can open such a repository.
        opened = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=self.repo, env=self.env,
                                capture_output=True, text=True)
        if opened.returncode == 0:
            self.assertEqual(self.prune("feature"), 0, self.out)
            self.assertFalse(record.exists())
            self.assertFalse(self.has_branch("feature"))
        else:
            self.assertIn("relativeworktrees", opened.stderr)
            self.assertNotEqual(self.prune("feature"), 0, self.out)
            self.assertTrue(record.exists())
            # `has_branch` asks Git, which refuses here: look at the branch's file instead.
            self.assertTrue((self.repo / ".git/refs/heads/feature").is_file())

    def test_history_of_another_merged_pr_goes_to_pa_without_failing_all(self):
        spare = self.detached()
        self.git(spare, "commit", "-q", "--allow-empty", "-m", "first PR")
        first = self.git(spare, "rev-parse", "--short", "HEAD")
        self.git(spare, "switch", "-q", "--detach", "main")
        self.git(spare, "commit", "-q", "--allow-empty", "-m", "second PR")
        self.record_pr(self.git(spare, "rev-parse", "HEAD"))
        (self.repo / ".git/info/exclude").write_text("private.txt\n")
        (spare / "private.txt").write_text("keep\n")
        self.age(worktrees=[spare])
        # Git would delete the ignored file, so no removal command until it is settled.
        self.assertEqual(self.prune("--all"), 1, self.out)
        self.assertIn("uncommitted or untracked files", self.out)
        self.assertNotIn("git worktree remove", self.out)
        (spare / "private.txt").unlink()
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn(f"git show -s --oneline {first}; then, to remove it, PA runs: ", self.out)
        self.assertIn(f"git worktree remove {spare}", self.out)
        self.assertTrue(spare.is_dir())

    def test_missing_directory_keeps_staged_work_in_the_record(self):
        self.origin_main()
        spare = self.detached()
        (spare / "staged.txt").write_text("work\n")
        self.git(spare, "add", "staged.txt")
        self.age(worktrees=[spare])
        spare.rename(self.work / "moved")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("its record holds staged changes", self.out)
        self.assertTrue((self.repo / ".git/worktrees/spare").is_dir())

    def test_detached_worktree_goes_before_the_merged_branch_it_came_from(self):
        """Its history reaches the branch's commits, which nothing references once the branch is gone."""
        self.merged("feature", 5, self.new_branch("feature", worktree=True))
        self.origin_main()
        wt = self.wt("feature")
        self.git(wt, "switch", "-q", "--detach", "main")
        self.age(worktrees=[wt])
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertNotIn("KEEP", self.out)
        self.assertFalse(wt.exists())
        self.assertFalse(self.has_branch("feature"))

    def test_a_replace_ref_does_not_hide_head_history(self):
        spare = self.detached()
        self.git(spare, "commit", "-q", "--allow-empty", "-m", "only in the reflog")
        lost = self.git(spare, "rev-parse", "HEAD")
        self.git(spare, "switch", "-q", "--detach", "main")
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "main moves on")
        self.origin_main()
        self.git(self.repo, "replace", "--graft", "main", lost)
        self.age(worktrees=[spare])
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("only the HEAD history of worktree", self.out)
        self.assertTrue(spare.is_dir())

    def test_unreadable_pull_request_is_a_failure_not_unmerged_work(self):
        self.origin_main()
        spare = self.detached()
        self.git(spare, "commit", "-q", "--allow-empty", "-m", "work")
        self.age(worktrees=[spare])
        self.fixture.write_text("long-pr 350 " + "0" * 39 + "1\n")  # no commit rows: read over REST
        gh = self.work / "bin/gh"
        gh.write_text(GH_STUB.replace('"api --paginate") awk', '"api --paginate") exit 1; awk'))
        self.assertEqual(self.prune("--all"), 1, self.out)
        self.assertIn("could not read every merged pull request", self.out)
        self.assertNotIn("git worktree remove", self.out)

    def test_branch_checked_out_under_another_spelling_is_kept(self):
        """Git on a case-insensitive disk registers `worktree add <path> FEAT` for loose branch feat."""
        self.origin_main()
        self.git(self.repo, "config", "core.ignorecase", "true")
        self.git(self.repo, "worktree", "add", "-qb", "feat", str(self.wt("feat")))
        (self.repo / ".git/worktrees" / self.wt("feat").name / "HEAD").write_text("ref: refs/heads/FEAT\n")
        self.age("feat", worktrees=[self.wt("feat")])
        for args, status in ((["--all"], 0), (["feat"], 1)):
            with self.subTest(args=args):
                self.assertEqual(self.prune(*args), status, self.out)
                self.assertIn("has it checked out as FEAT", self.out)
                self.assertTrue(self.has_branch("feat"))

    def test_history_of_a_branch_without_commits_is_kept(self):
        """A reset branch, or a detour on a detached HEAD, looks like a branch that never had work."""
        self.origin_main()
        for name in ("reset", "detour"):
            wt = self.wt(name)
            self.git(self.repo, "worktree", "add", "-qb", name, str(wt))
            if name == "detour":
                self.git(wt, "switch", "-q", "--detach")
            self.git(wt, "commit", "-q", "--allow-empty", "-m", f"lost {name}")
            lost = self.git(wt, "rev-parse", "--short", "HEAD")
            self.git(wt, *(("reset", "-q", "--hard", "main") if name == "reset" else ("switch", "-q", name)))
            self.age(name, worktrees=[wt])
            for args, status in ((["--all"], 0), ([name], 1)):
                with self.subTest(name=name, args=args):
                    self.assertEqual(self.prune(*args), status, self.out)
                    self.assertIn(f"git show -s --oneline {lost}; then, to delete it anyway: "
                                  f"/dev-delete-abandoned-branches {name}", self.out)
                    self.assertTrue(self.has_branch(name))
                    self.assertTrue(wt.is_dir())

    def test_history_proved_merged_in_the_same_run_does_not_keep_a_branch(self):
        """The preview and the real run agree, although the real one has deleted aaa by then."""
        self.origin_main()
        wt = self.wt("zzz")
        self.git(self.repo, "worktree", "add", "-qb", "zzz", str(wt))
        self.git(wt, "switch", "-qc", "aaa")
        self.git(wt, "commit", "-q", "--allow-empty", "-m", "work")
        self.merged("aaa", 5, self.git(wt, "rev-parse", "HEAD"))
        self.git(wt, "switch", "-q", "zzz")
        self.age("zzz", worktrees=[wt])
        for args in (["--all", "--dry-run"], ["--all"]):
            with self.subTest(args=args):
                self.assertEqual(self.prune(*args), 0, self.out)
                self.assertNotIn("KEEP", self.out)
        self.assertFalse(self.has_branch("aaa"))
        self.assertFalse(self.has_branch("zzz"))

    def test_recent_detached_worktree_is_skipped_before_any_pull_request_is_read(self):
        self.origin_main()
        spare = self.detached()
        self.git(spare, "commit", "-q", "--allow-empty", "-m", "work")
        self.fixture.write_text("long-pr 350 " + "0" * 39 + "1\n")  # no commit rows: read over REST
        gh = self.work / "bin/gh"
        gh.write_text(GH_STUB.replace('"api --paginate") awk', '"api --paginate") exit 1; awk'))
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("skipped --worktree", self.out)

    def test_reftable_storage_keeps_what_it_cannot_check(self):
        migrated = subprocess.run(["git", "refs", "migrate", "--ref-format=reftable"], cwd=self.repo,
                                  env=self.env, capture_output=True)
        if migrated.returncode != 0:
            self.skipTest("this Git cannot store refs as reftable")
        self.origin_main()
        spare = self.detached()
        self.git(self.repo, "branch", "leftover", "main")
        os.utime(self.repo / ".git/worktrees/spare/HEAD", (0, 0))
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("nothing pruned; 2 changed in the last 24 hours", self.out)
        self.assertEqual(self.prune("leftover", "--worktree", str(spare)), 1, self.out)
        self.assertIn("KEEP leftover: cannot read the history of branch leftover", self.out)
        self.assertIn("cannot read the HEAD history of worktree", self.out)
        self.assertTrue(spare.is_dir())
        self.assertTrue(self.has_branch("leftover"))

    def test_detached_worktrees_share_the_batched_reads(self):
        """Each one also applies the date limit to pages read for another target (#355)."""
        self.origin_main()
        tips = []
        for name in ("one", "two"):
            wt = self.detached(name)
            self.git(wt, "commit", "-q", "--allow-empty", "-m", name)
            tips.append(self.git(wt, "rev-parse", "HEAD"))
            self.age(worktrees=[wt])
        self.fixture.write_text(f"pr-one 1 {tips[0]}\npr-two 2 {tips[1]} 1000000000\n")
        self.commits.write_text(f"1 {tips[0]}\n2 {tips[1]}\n")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("PR #1 merged", self.out)
        self.assertNotIn("PR #2 merged", self.out)
        self.assertEqual(len(self.calls()), 1)

    def test_worktree_option_never_swallows_dry_run(self):
        self.merged("feature", 5, self.new_branch("feature"))
        self.assertEqual(self.prune("feature", "--worktree", "--dry-run"), 2, self.out)
        self.assertIn("--worktree needs a path", self.out)
        self.assertTrue(self.has_branch("feature"))

    def test_missing_directory_keeps_a_locked_or_paused_worktree(self):
        """The directory can be moved or on a drive that is away; the record still holds the state."""
        self.origin_main()
        spare = self.detached()
        self.age(worktrees=[spare])
        record = self.repo / ".git/worktrees/spare"
        shutil.rmtree(spare)
        for state, reason in (("locked", "worktree is locked"), ("MERGE_HEAD", "a Git operation is in progress")):
            with self.subTest(state):
                (record / state).write_text("")
                self.assertEqual(self.prune("--all"), 0, self.out)
                self.assertIn(reason, self.out)
                self.assertTrue(record.is_dir())
                (record / state).unlink()
        os.utime(record / "HEAD")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("skipped --worktree", self.out)
        self.age(worktrees=[spare])
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertFalse(record.exists())

    def test_commit_that_only_the_detached_head_history_reaches_keeps_the_worktree(self):
        self.origin_main()
        spare = self.detached()
        self.git(spare, "commit", "-q", "--allow-empty", "-m", "only in the reflog")
        lost = self.git(spare, "rev-parse", "--short", "HEAD")
        self.git(spare, "switch", "-q", "--detach", "main")
        self.age(worktrees=[spare])
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn(f"git show -s --oneline {lost}", self.out)
        self.assertEqual(self.prune("--worktree", str(spare)), 1, self.out)
        self.assertTrue(spare.is_dir())
        self.git(self.repo, "branch", "saved", lost)  # a ref reaches it now
        self.assertEqual(self.prune("--worktree", str(spare)), 0, self.out)

    def test_all_from_a_linked_worktree_does_not_fail_on_the_primary_checkout(self):
        self.git(self.repo, "switch", "-qc", "topic")
        self.origin_main()
        self.git(self.repo, "worktree", "add", "-q", str(self.wt("main")), "main")
        self.age("topic")
        os.utime(self.repo / ".git/HEAD", (0, 0))
        self.assertEqual(self.prune("--all", cwd=self.wt("main")), 0, self.out)
        self.assertIn("KEEP topic: the primary checkout must be preserved", self.out)
        self.assertTrue(self.has_branch("topic"))

    def test_removal_command_is_withheld_when_git_would_delete_ignored_files(self):
        self.origin_main()
        spare = self.detached()
        self.git(spare, "commit", "-q", "--allow-empty", "-m", "only here")
        (self.repo / ".git/info/exclude").write_text(".claude/settings.local.json\n")
        (spare / ".claude").mkdir()
        (spare / ".claude/settings.local.json").write_text("{}\n")
        self.age(worktrees=[spare])
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn(".claude/settings.local.json is always kept", self.out)
        self.assertNotIn("git worktree remove", self.out)

    def test_removal_command_is_withheld_while_an_unmerged_worktree_is_in_use(self):
        self.origin_main()
        spare = self.detached()
        self.git(spare, "commit", "-q", "--allow-empty", "-m", "only here")
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("skipped --worktree", self.out)
        self.assertNotIn("git worktree remove", self.out)
        self.assertEqual(self.prune("--worktree", str(spare)), 1, self.out)
        self.assertIn("it was created or moved in the last 24 hours", self.out)
        self.assertNotIn("git worktree remove", self.out)
        self.age(worktrees=[spare])
        (self.repo / ".git/worktrees/spare/rebase-merge").mkdir()
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("no removal command, because: a Git operation is in progress", self.out)
        self.assertNotIn("git worktree remove", self.out)

    def test_branch_that_a_paused_operation_returns_to_is_kept(self):
        """Git lists a worktree in a bisect or rebase as detached, so its branch looks free."""
        self.git(self.repo, "worktree", "add", "-qb", "leftover", str(self.wt("leftover")))
        self.origin_main()
        wt = self.wt("leftover")
        self.git(wt, "bisect", "start")
        self.git(wt, "switch", "-q", "--detach")
        self.age("leftover", worktrees=[wt])
        self.assertEqual(self.prune("leftover"), 1, self.out)
        self.assertIn("a rebase or bisect in progress will return to this branch", self.out)
        self.git(wt, "bisect", "reset")
        rebase = self.repo / ".git/worktrees" / wt.name / "rebase-merge"
        self.git(wt, "switch", "-q", "--detach")
        rebase.mkdir()
        (rebase / "head-name").write_text("refs/heads/leftover\n")
        self.assertEqual(self.prune("leftover"), 1, self.out)
        self.assertIn("a rebase or bisect in progress will return to this branch", self.out)
        self.assertTrue(self.has_branch("leftover"))

    def test_the_callers_grep_options_do_not_spare_a_refusal(self):
        """macOS's grep applies GREP_OPTIONS, where -x or -v changes what matches (#480)."""
        install_macos_grep(self.work / "bin")
        self.git(self.repo, "worktree", "add", "-qb", "hidden", str(self.wt("hidden")))
        self.git(self.repo, "worktree", "add", "-qb", "leftover", str(self.wt("leftover")))
        self.origin_main()
        self.git(self.wt("hidden"), "update-index", "--assume-unchanged", "harness.toml")
        self.git(self.wt("leftover"), "switch", "-q", "--detach")
        rebase = self.repo / ".git/worktrees" / self.wt("leftover").name / "rebase-merge"
        rebase.mkdir()
        (rebase / "head-name").write_text("refs/heads/leftover\n")
        self.age("hidden", "leftover", worktrees=[self.wt("hidden"), self.wt("leftover")])
        for options in ("-x", "-v"):
            for branch, reason in (("hidden", "index hides local changes"),
                                   ("leftover", "a rebase or bisect in progress will return to this branch")):
                with self.subTest(options=options, branch=branch):
                    self.assertEqual(self.prune(branch, GREP_OPTIONS=options), 1, self.out)
                    self.assertIn(reason, self.out)
        self.assertTrue(self.wt("hidden").is_dir())
        self.assertTrue(self.has_branch("leftover"))

    def test_all_reads_the_age_of_a_packed_branch(self):
        self.origin_main()
        self.git(self.repo, "branch", "fresh")
        self.git(self.repo, "pack-refs", "--all")
        self.assertFalse((self.repo / ".git/refs/heads/fresh").exists())
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("skipped fresh", self.out)
        log = self.repo / ".git/logs/refs/heads/fresh"
        log.write_text(log.read_text().replace(log.read_text().split("> ")[1].split()[0], "1000000000"))
        self.assertEqual(self.prune("--all", "--dry-run"), 0, self.out)
        self.assertIn("would prune fresh", self.out)
        log.unlink()  # without a reflog, the pack's own time is the bound
        self.assertEqual(self.prune("--all", "--dry-run"), 0, self.out)
        self.assertIn("skipped fresh", self.out)
        os.utime(self.repo / ".git/packed-refs", (0, 0))
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertFalse(self.has_branch("fresh"))

    def test_all_reports_uncommitted_work_without_failing_the_run(self):
        """A branch whose work is not committed yet has no commits of its own."""
        self.git(self.repo, "worktree", "add", "-qb", "wip", str(self.wt("wip")))
        self.origin_main()
        (self.wt("wip") / "draft.txt").write_text("work\n")
        self.age("wip", worktrees=[self.wt("wip")])
        self.assertEqual(self.prune("--all"), 0, self.out)
        self.assertIn("KEEP wip: worktree", self.out)
        self.assertEqual(self.prune("wip"), 1, self.out)
        self.assertTrue((self.wt("wip") / "draft.txt").exists())
        # A verified removal that is blocked is still a failure with its exact command.
        (self.wt("wip") / "draft.txt").unlink()
        self.assertEqual(self.prune("--all", SANDBOX_RUNTIME="1"), 1, self.out)
        self.assertTrue(self.stdout_lines[-1].endswith(" && harness/git-prune-merged.sh wip"), self.out)

    def test_a_local_replace_ref_cannot_invent_ancestry(self):
        tip = self.new_branch("feature", worktree=True)
        # Graft a later commit of main, not the branch's own parent: that would be a cycle.
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "main moves on")
        self.origin_main()
        self.git(self.repo, "replace", "--graft", "main", tip)
        self.assertEqual(self.git(self.repo, "merge-base", "main", tip), tip)
        self.assert_kept()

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
        the command to run again, naming only the blocked branches."""
        self.merged("fix/l", 112, self.new_branch("fix/l", worktree=True))
        self.new_branch("fix/open")  # no merged PR: an ordinary KEEP, left to PA's decision
        stub = self.work / "bin/git"
        stub.write_text('#!/bin/sh\ncase " $* " in *" worktree remove "*) echo "error: Operation not permitted" >&2; exit 1 ;; esac\n'
                        'exec /usr/bin/git "$@"\n')
        stub.chmod(0o755)
        self.assertEqual(self.prune("fix/l", "fix/open"), 1)
        self.assertTrue(self.has_branch("fix/l"))
        self.assertTrue(self.wt("fix/l").is_dir())
        left, next_line = self.stdout_lines[-2:]
        self.assertTrue(left.startswith("left for PA: run the cleanup in your own terminal"), left)
        self.assertTrue(left.endswith("; decide each other KEEP line above"), left)
        self.assertTrue(next_line.startswith('next: cd "') and '/repo" && ' in next_line, next_line)
        self.assertTrue(next_line.endswith(" && harness/git-prune-merged.sh fix/l"), next_line)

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
                self.assertEqual(self.prune("fix/n", **marker), 1, self.out)
                self.assertFalse(calls.exists(), "git worktree remove ran in the sandbox")
                self.assertIn("KEEP fix/n: removing worktree", self.out)
                self.assertTrue(self.has_branch("fix/n"))
                self.assertEqual(self.git(self.wt("fix/n"), "status", "--porcelain"), "")
                left, next_line = self.stdout_lines[-2:]
                self.assertTrue(left.startswith(
                    "left for PA: approve the agent running the cleanup outside its sandbox"), left)
                self.assertTrue(next_line.endswith(
                    " && harness/git-prune-merged.sh fix/n"), next_line)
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
        `git worktree remove` cannot drop (silently). The branch is kept as blocked, with PA's command."""
        self.merged("fix/m", 113, self.new_branch("fix/m", worktree=True))
        shutil.rmtree(self.wt("fix/m"))
        stub = self.work / "bin/git"
        stub.write_text('#!/bin/sh\ncase " $* " in *" worktree remove"*) exit 0 ;; esac\nexec /usr/bin/git "$@"\n')
        stub.chmod(0o755)
        self.assertEqual(self.prune("fix/m", SANDBOX_RUNTIME="1"), 1)
        self.assertTrue(self.has_branch("fix/m"))
        self.assertIn("KEEP fix/m: the record of removed worktree", self.out)
        self.assertTrue(self.stdout_lines[-2].startswith(
            "left for PA: approve the agent running the cleanup outside its sandbox"), self.stdout_lines[-2])
        self.assertTrue(self.stdout_lines[-1].endswith(" && harness/git-prune-merged.sh fix/m"),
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
