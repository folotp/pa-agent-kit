"""draft-release.py against a bare repository and a stand-in for GitHub's releases, no network."""
import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

from release_fixtures import FakeGitHub, disposable_checkout, git, workflow_arguments

SPEC = importlib.util.spec_from_file_location(
    "draft_release", Path(__file__).resolve().parents[1] / "scripts" / "draft-release.py")
dr = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = dr
SPEC.loader.exec_module(dr)


class DraftReleaseTests(unittest.TestCase):
    tag = "harness-v1.8"

    def setUp(self):
        self.remote, self.repo = disposable_checkout(self)
        self.commit = self.push("base")
        git(self.remote, "update-ref", f"refs/tags/{self.tag}", self.commit)
        self.github = FakeGitHub(self.remote, self.workflow)
        api = mock.patch.object(dr.tag_release, "api", self.github.api)
        api.start()
        self.addCleanup(api.stop)

    def push(self, message, ref="main"):
        git(self.repo, "commit", "--allow-empty", "-qm", message)
        git(self.repo, "push", "-q", "origin", f"HEAD:{ref}")
        return git(self.repo, "rev-parse", "HEAD")

    def workflow(self, inputs):
        script, *argv = workflow_arguments(self.repo.parent, inputs)
        self.assertEqual(script, "scripts/draft-release.py")
        return dr.main(argv, repo=self.repo)

    def run_main(self, *text, tag=None, commit=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = dr.main([tag or self.tag, "--expect-commit", commit or self.commit, *(text or ("--body", "x"))], repo=self.repo)
        return status, out.getvalue()

    def test_drafts_through_the_workflow_with_the_notes_unchanged(self):
        notes = self.repo.parent / "notes.md"
        notes.write_text("- one `$(touch x)` \"quoted\"\n\n--in-workflow\n")
        status, out = self.run_main("--notes", str(notes))
        self.assertEqual(status, 0, out)
        self.assertIn("release 99", out)
        start, create = self.github.writes()
        self.assertEqual(start[1], "actions/workflows/release-write.yml/dispatches")
        self.assertEqual(create, ("POST", "releases", {
            "tag_name": self.tag, "name": self.tag, "body": notes.read_text(), "draft": True}))

    def test_refusals_write_nothing(self):
        side = self.push("side", ref="side")
        git(self.remote, "update-ref", "refs/tags/harness-v1.9", side)
        for reason, options in (("expected harness-vX.Y", {"tag": "alpha/v1.0.0"}), ("full SHA", {"commit": self.commit[:12]}),
                                ("is not on origin", {"tag": "harness-v2.0"}), ("not at", {"commit": side}),
                                ("not a merge commit", {"tag": "harness-v1.9", "commit": side})):
            with self.subTest(reason=reason):
                status, out = self.run_main(**options)
                self.assertEqual((status, self.github.writes()), (1, []), out)
                self.assertIn(reason, out)
        self.github.releases["releases/7"] = {"id": 7, "tag_name": self.tag}
        status, out = self.run_main()
        self.assertEqual((status, self.github.writes()), (1, []), out)
        self.assertIn("already has a release", out)

    def test_the_read_back_decides_after_an_unclear_answer(self):
        self.github.failure, self.github.applied = "HTTP 500", False
        status, out = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn("no draft of harness-v1.8", out)
        self.github.failure, self.github.applied = "HTTP 500", True
        self.assertEqual(self.run_main()[0], 0)


if __name__ == "__main__":
    unittest.main()
