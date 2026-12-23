"""tag-release.py in disposable repositories: a bare directory stands in for GitHub, no network. Also
the Release workflow's own refusals, by running its `release` step on tags made there."""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from release_fixtures import FakeGitHub, disposable_checkout, git

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "tag_release", ROOT / "scripts" / "tag-release.py")
tr = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = tr
SPEC.loader.exec_module(tr)


class ReleaseFixture(unittest.TestCase):
    def setUp(self):
        self.remote, self.repo = disposable_checkout(self)
        self.github = FakeGitHub(self.remote)
        api = mock.patch.object(tr, "api", self.github.api)
        api.start()
        self.addCleanup(api.stop)
        (self.repo / ".claude-plugin").mkdir()
        manifest = {"plugins": [{"name": "alpha", "source": "./plugins/alpha"},
                                {"name": "beta", "source": "./plugins/beta"}]}
        (self.repo / ".claude-plugin/marketplace.json").write_text(json.dumps(manifest))
        self.write("alpha", "1.0.0")
        self.write("beta", "2.0.0")
        self.commit("base")
        git(self.repo, "push", "-q", "origin", "HEAD:main")

    def write(self, name, version):
        path = self.repo / "plugins" / name / ".claude-plugin/plugin.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"name": name, "version": version}))

    def commit(self, message):
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", message)
        return git(self.repo, "rev-parse", "HEAD")

    def merge(self, message):
        """Commit the working tree and publish it as the remote's main."""
        sha = self.commit(message)
        git(self.repo, "push", "-q", "origin", "HEAD:main")
        return sha

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = tr.main(list(argv), repo=self.repo)
        return status, out.getvalue()

    def remote_tags(self):
        return git(self.remote, "tag", "--list").split()


class TagReleaseTests(ReleaseFixture):
    def test_tags_the_bump_commit_on_the_remote_without_a_local_tag(self):
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        status, out = self.run_main("alpha", "--expect-commit", bump)
        self.assertEqual(status, 0, out)
        self.assertEqual(self.remote_tags(), ["alpha/v1.1.0"])
        self.assertEqual(git(self.remote, "rev-parse", "alpha/v1.1.0^{commit}"), bump)
        self.assertEqual(git(self.repo, "tag", "--list", "alpha/v1.1.0"), "", "no local tag is created")

    def test_tags_the_bump_not_main_tip_when_another_plugin_merged_after(self):
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        (self.repo / "plugins/beta/notes.txt").write_text("x")
        self.write("beta", "2.1.0")
        self.merge("bump beta")
        status, out = self.run_main("alpha", "--expect-commit", bump)
        self.assertEqual(status, 0, out)
        self.assertEqual(git(self.remote, "rev-parse", "alpha/v1.1.0^{commit}"), bump)

    def test_dry_run_creates_nothing(self):
        self.write("alpha", "1.1.0")
        self.merge("bump alpha")
        status, out = self.run_main("alpha", "--dry-run")
        self.assertEqual(status, 0, out)
        self.assertIn("would create alpha/v1.1.0", out)
        self.assertEqual(self.github.calls, [])

    def test_refuses_when_the_approved_bump_commit_changed(self):
        approved = git(self.repo, "rev-parse", "HEAD")
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        status, out = self.run_main("alpha", "--expect-commit", approved)
        self.assertEqual(status, 1)
        self.assertIn(bump, out)
        self.assertEqual(self.remote_tags(), [])
        self.assertEqual(self.run_main("alpha", "--expect-commit", bump)[0], 0)

    def test_refuses_a_tag_that_exists_on_the_remote(self):
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        self.assertEqual(self.run_main("alpha", "--expect-commit", bump)[0], 0)
        status, out = self.run_main("alpha", "--expect-commit", bump)
        self.assertEqual(status, 1)
        self.assertIn("already exists", out)

    def test_refuses_when_the_latest_change_did_not_bump(self):
        (self.repo / "plugins/alpha/notes.txt").write_text("x")
        change = self.merge("content without a bump")
        status, out = self.run_main("alpha", "--expect-commit", change)
        self.assertEqual(status, 1)
        self.assertIn("did not change its version", out)
        self.assertEqual(self.remote_tags(), [])

    def test_refuses_an_unlisted_plugin(self):
        status, out = self.run_main("gamma", "--dry-run")
        self.assertEqual(status, 1)
        self.assertIn("not a plugin of this marketplace", out)

    def test_refuses_a_local_tag_that_points_elsewhere(self):
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        git(self.repo, "tag", "alpha/v1.1.0", "HEAD~1")
        status, out = self.run_main("alpha", "--expect-commit", bump)
        self.assertEqual(status, 1)
        self.assertIn("git tag -d alpha/v1.1.0", out)
        self.assertEqual(self.remote_tags(), [])

    def test_a_local_tag_left_by_a_failed_push_does_not_block_the_release(self):
        merged = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "tag", "-a", "harness-v1.8", "-m", "harness-v1.8", merged)
        self.assertEqual(self.run_main("harness-v1.8", "--expect-commit", merged)[0], 0)

    def test_a_stale_local_copy_of_the_moving_stable_tag_does_not_matter(self):
        git(self.repo, "tag", "stable")
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        git(self.remote, "update-ref", "refs/tags/stable", bump)
        status, out = self.run_main("alpha", "--expect-commit", bump)
        self.assertEqual(status, 0, out)

    def test_only_unpublished_local_work_is_ignored(self):
        """A bump committed locally but not on the remote's main is not tagged."""
        self.write("alpha", "1.1.0")
        self.commit("bump alpha, not pushed")
        status, out = self.run_main("alpha", "--dry-run")
        self.assertIn("alpha/v1.0.0", out, "the remote's main still says 1.0.0")
        self.assertNotIn("1.1.0", out)

    def test_creating_needs_the_full_approved_commit(self):
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        for extra in ((), ("--expect-commit", bump[:12])):
            with self.subTest(extra=extra):
                status, out = self.run_main("alpha", *extra)
                self.assertEqual(status, 1)
                self.assertIn("needs --expect-commit", out)
        self.assertEqual(self.github.calls, [])

    def test_harness_tag_is_annotated_on_a_commit_of_main(self):
        merged = git(self.repo, "rev-parse", "HEAD")
        status, out = self.run_main("harness-v1.8", "--expect-commit", merged)
        self.assertEqual(status, 0, out)
        self.assertEqual(git(self.remote, "cat-file", "-t", "refs/tags/harness-v1.8"), "tag")
        self.assertEqual(git(self.remote, "rev-parse", "harness-v1.8^{commit}"), merged)

    def test_refuses_a_harness_tag_off_main(self):
        """No workflow checks a harness tag, so this refusal is the only one. A branch merged into main
        is off it too: only the merge commit itself holds what was reviewed."""
        git(self.repo, "checkout", "-qb", "side")
        (self.repo / "side.txt").write_text("x")
        side = self.commit("on a branch")
        status, out = self.run_main("harness-v1.8", "--expect-commit", side)
        self.assertEqual((status, self.github.calls), (1, []), out)
        self.assertIn("not a merge commit on origin/main", out)
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", "side")
        git(self.repo, "push", "-q", "origin", "HEAD:main")
        status, out = self.run_main("harness-v1.8", "--expect-commit", side)
        self.assertEqual((status, self.github.calls), (1, []), out)

    def test_the_remote_decides_after_an_unclear_answer(self):
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        self.github.failure, self.github.applied = "HTTP 500", False
        status, out = self.run_main("alpha", "--expect-commit", bump)
        self.assertEqual(status, 1)
        self.assertIn("alpha/v1.1.0 was not created: HTTP 500", out)
        self.github.failure, self.github.applied = "HTTP 500", True
        status, out = self.run_main("alpha", "--expect-commit", bump)
        self.assertEqual(status, 0, out)
        self.assertEqual(self.remote_tags(), ["alpha/v1.1.0"])

    def test_a_shallow_clone_still_finds_the_bump(self):
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        (self.repo / "other.txt").write_text("x")
        self.merge("unrelated change")
        shallow = self.repo.parent / "shallow"
        git(self.repo.parent, "clone", "-q", "--depth", "1", f"file://{self.remote}", str(shallow))
        self.repo = shallow
        status, out = self.run_main("alpha", "--dry-run")
        self.assertEqual(status, 0, out)
        self.assertIn(bump[:12], out)

    def test_a_ruleset_refusal_names_the_bypass_list(self):
        self.write("alpha", "1.1.0")
        bump = self.merge("bump alpha")
        self.github.failure = "Repository rule violations found (HTTP 422)"
        status, out = self.run_main("alpha", "--expect-commit", bump)
        self.assertEqual(status, 1)
        self.assertIn("does not admit this account", out)


class ReleaseWorkflowTests(ReleaseFixture):
    """The ruleset admits the agent, so the Release workflow is the second check on a plugin tag."""

    def release_job(self, tag):
        """Run the `release` step's script on `tag` as Actions does, with a `gh` that only records."""
        text = (ROOT / ".github/workflows/release.yml").read_text()
        step = re.search(r"- name: Draft the release of the pushed tag\n.*?run: \|\n((?: {10}.*\n)+)", text, re.S)
        self.assertIsNotNone(step, "release.yml no longer has the release step this test runs")
        # Copies, not a link: the script takes the repository it stands in.
        shutil.copytree(ROOT / "scripts", self.repo / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        tools = self.repo.parent / "bin"
        tools.mkdir(exist_ok=True)
        log = self.repo.parent / "gh.log"
        log.write_text("")
        (tools / "gh").write_text(f'#!/bin/sh\necho "$*" >> "{log}"\ncase "$1" in api) echo "[[]]" ;; esac\n')
        (tools / "gh").chmod(0o755)
        git(self.repo, "fetch", "-q", "--tags", "origin")
        git(self.repo, "checkout", "-q", "--detach", tag)
        result = subprocess.run(
            ["bash", "-c", textwrap.dedent(step[1])], cwd=self.repo, capture_output=True, text=True, timeout=60,
            env={**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "TAG": tag, "GITHUB_SHA": git(self.repo, "rev-parse", "HEAD")})
        return result.returncode, result.stdout + result.stderr, log.read_text()

    def create(self, tag, commit):
        tr.create_tag(self.repo, tag, commit, annotated=False)

    def test_refuses_a_tag_off_main(self):
        git(self.repo, "checkout", "-qb", "side")
        self.write("alpha", "1.1.0")
        side = self.commit("bump on a branch")
        git(self.repo, "push", "-q", "origin", "side")
        self.create("alpha/v1.1.0", side)
        status, out, calls = self.release_job("alpha/v1.1.0")
        self.assertNotEqual(status, 0, out)
        self.assertIn("main", out)
        self.assertNotIn("release create", calls)

    def test_refuses_a_tag_whose_version_is_not_the_manifests(self):
        self.write("alpha", "1.1.0")
        self.create("alpha/v1.2.0", self.merge("bump alpha"))
        status, out, calls = self.release_job("alpha/v1.2.0")
        self.assertNotEqual(status, 0, out)
        self.assertIn("1.1.0", out)
        self.assertNotIn("release create", calls)

    def test_drafts_a_correct_tag(self):
        """The control: the same run passes for a tag on main with the manifest's version."""
        self.write("alpha", "1.1.0")
        self.create("alpha/v1.1.0", self.merge("bump alpha"))
        status, out, calls = self.release_job("alpha/v1.1.0")
        self.assertEqual(status, 0, out)
        self.assertIn("release create alpha/v1.1.0 --draft", calls)


if __name__ == "__main__":
    unittest.main()
