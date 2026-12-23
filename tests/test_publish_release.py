"""publish-release.py against a bare repository and a stand-in for GitHub's releases, no network."""
import contextlib
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from release_fixtures import FakeGitHub, disposable_checkout, git, workflow_arguments

SPEC = importlib.util.spec_from_file_location(
    "publish_release", Path(__file__).resolve().parents[1] / "scripts" / "publish-release.py")
pr = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = pr
SPEC.loader.exec_module(pr)


class PublishReleaseTests(unittest.TestCase):
    tag = "alpha/v1.0.0"

    def setUp(self):
        self.remote, self.repo = disposable_checkout(self)
        files = {
            ".claude-plugin/marketplace.json": json.dumps({"plugins": [{"name": "alpha", "source": "./plugins/alpha"}]}),
            "plugins/alpha/.claude-plugin/plugin.json": json.dumps({"name": "alpha", "version": "1.0.0"}),
            "plugins/alpha/skills/one/SKILL.md": "---\nname: one\ndescription: One.\n---\n",
        }
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.commit = self.push("base")
        self.set_tag(self.tag, self.commit)
        self.github = FakeGitHub(self.remote, self.workflow)
        self.github.releases["releases/7"] = {
            "id": 7, "tag_name": self.tag, "draft": True, "immutable": True, "html_url": "https://example.invalid/7",
            "assets": [{"name": name, "state": "uploaded", "size": 1} for name in ("alpha-v1.0.0.plugin", "one.zip")]}
        self.draft = self.github.releases["releases/7"]
        api = mock.patch.object(pr.tag_release, "api", self.github.api)
        api.start()
        self.addCleanup(api.stop)

    def workflow(self, inputs):
        script, *argv = workflow_arguments(self.repo.parent, inputs)
        self.assertEqual(script, "scripts/publish-release.py")
        return pr.main(argv, repo=self.repo)

    def push(self, message, ref="main"):
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", message)
        git(self.repo, "push", "-q", "origin", f"HEAD:{ref}")
        return git(self.repo, "rev-parse", "HEAD")

    def set_tag(self, tag, commit):
        git(self.remote, "update-ref", f"refs/tags/{tag}", commit)

    def run_main(self, *extra, tag=None, commit=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = pr.main([tag or self.tag, "--release-id", "7", "--expect-commit", commit or self.commit, *extra],
                             repo=self.repo)
        return status, out.getvalue()

    def assert_refused(self, reason, **kwargs):
        status, out = self.run_main(**kwargs)
        self.assertEqual((status, self.github.writes()), (1, []), out)
        self.assertIn(reason, out)

    def test_publishes_a_complete_draft_by_id_with_its_tag(self):
        status, out = self.run_main()
        self.assertEqual(status, 0, out)
        self.assertEqual(self.github.writes()[1:], [("PATCH", "releases/7", {"tag_name": self.tag, "draft": False})])
        self.assertEqual(self.github.writes()[0][:2], ("POST", "actions/workflows/release-write.yml/dispatches"))
        self.assertIn("published https://example.invalid/7", out)
        self.assertNotIn("WARNING", out)

    def test_dry_run_publishes_nothing(self):
        status, out = self.run_main("--dry-run")
        self.assertEqual((status, self.github.writes()), (0, []), out)
        self.assertIn("would publish", out)

    def test_refuses_another_release_than_the_approved_draft(self):
        self.draft["draft"] = False
        self.assert_refused("already published")
        self.draft.update(draft=True, tag_name="alpha/v0.9.0")
        self.assert_refused("is a draft of alpha/v0.9.0")

    def test_refuses_a_missing_or_moved_tag(self):
        self.assert_refused("not for the approved commit", commit="b" * 40)
        git(self.remote, "update-ref", "-d", f"refs/tags/{self.tag}")
        self.assert_refused("stands for nothing")

    def test_refuses_a_tag_off_main(self):
        git(self.repo, "checkout", "-qb", "side")
        (self.repo / "side.txt").write_text("x")
        side = self.push("on a branch", ref="side")
        self.set_tag("harness-v1.8", side)
        self.draft["tag_name"] = "harness-v1.8"
        self.assert_refused("is not on origin/main", tag="harness-v1.8", commit=side)

    def test_refuses_a_version_that_is_not_the_manifests(self):
        self.set_tag("alpha/v2.0.0", self.commit)
        self.draft["tag_name"] = "alpha/v2.0.0"
        self.assert_refused("1.0.0", tag="alpha/v2.0.0")

    def test_refuses_missing_unfinished_and_extra_assets(self):
        complete = self.draft["assets"]
        cases = {"one.zip": [complete[0]], "alpha-v1.0.0.plugin": [dict(complete[0], state="starter"), complete[1]],
                 "extra.zip": [*complete, {"name": "extra.zip", "state": "uploaded", "size": 1}]}
        for name, assets in cases.items():
            with self.subTest(name=name):
                self.draft["assets"] = assets
                self.assert_refused(name)

    def test_harness_release_needs_no_archive_and_sets_latest(self):
        self.set_tag("harness-v1.8", self.commit)
        self.draft.update(tag_name="harness-v1.8", assets=[])
        status, out = self.run_main("--make-latest", "false", tag="harness-v1.8")
        self.assertEqual(status, 0, out)
        self.assertEqual(self.github.writes()[1][2]["make_latest"], "false")

    def test_the_read_back_decides_after_an_unclear_answer(self):
        self.github.failure, self.github.applied = "HTTP 500", False
        status, out = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn("was not published: HTTP 500", out)
        self.github.failure, self.github.applied = "HTTP 500", True
        self.assertEqual(self.run_main()[0], 0)

    def test_warns_when_github_does_not_report_immutability(self):
        self.draft["immutable"] = False
        status, out = self.run_main()
        self.assertEqual(status, 0)
        self.assertIn("WARNING", out)


if __name__ == "__main__":
    unittest.main()
