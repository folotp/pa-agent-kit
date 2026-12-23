"""Exercise the planner without contacting GitHub, modifying tags, or invoking owner mode."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.workshop import harness_release as planner


class CoreReleaseTest(unittest.TestCase):
    tag = "harness-v1.4"
    sha = "1" * 40

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.notes = Path(self.directory.name)
        self.remote = ""
        self.pr = dict(state="MERGED", baseRefName="main", mergeCommit={"oid": self.sha}, number=123)
        self.runs = [dict(headSha=self.sha, event="workflow_dispatch", headBranch="main", databaseId=1,
                          workflowName="Marketplace validation", conclusion="success")]
        self.releases = []
        self.latest = "harness-v1.3"
        def git(*args):
            if args[0] == "ls-remote":
                return self.remote
            self.assertIn(args[0], ("merge-base", "tag"))
            return ""
        mock_git = patch.object(planner, "git", side_effect=git)
        mock_git.start()
        self.addCleanup(mock_git.stop)
        check = patch.object(planner.tag_release, "check_harness_tag")
        self.check_tag = check.start()
        self.addCleanup(check.stop)

    def plan(self, choice="unchanged", expected_latest=None, owner=False):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            planner.inspect(self.tag, self.pr, self.runs, [self.releases], self.latest, choice, self.notes, expected_latest, owner)
        return output.getvalue()

    def tagged(self):
        ref = "refs/tags/" + self.tag
        self.remote = f"{'2'*40}\t{ref}\n{self.sha}\t{ref}^{{}}"

    def test_annotated_tag_on_exact_merge(self):
        command = f"python3 -B scripts/tag-release.py {self.tag} --expect-commit {self.sha}\n"
        self.assertIn("ask: " + command, self.plan())
        self.assertIn("harness/gh-token.sh owner -- " + command, self.plan(owner=True))
        self.check_tag.side_effect = ValueError("not a merge commit")
        with self.assertRaisesRegex(ValueError, "not a merge commit"):
            self.plan()  # never print a command that the tag script then refuses
        self.check_tag.side_effect = None
        self.runs[0]["event"] = "pull_request"
        with self.assertRaisesRegex(ValueError, "validation"):
            self.plan()
        with self.assertRaisesRegex(ValueError, "PA starts it with harness/gh-token.sh owner -- gh api"):
            self.plan(owner=True)
        self.runs[0]["event"] = "push"
        self.runs[0]["conclusion"] = "failure"
        with self.assertRaisesRegex(ValueError, "validation"):
            self.plan()

    def test_refuses_lightweight_tag(self):
        self.remote = f"{self.sha}\trefs/tags/{self.tag}"
        with self.assertRaisesRegex(ValueError, "annotated"):
            self.plan()

    def test_reinspect_after_http_500_creating_draft(self):
        self.tagged()
        notes = self.notes / f"folotp-harness-core-release-notes-{self.tag}.md"
        notes.write_text("Changes reviewed for release.")
        recovery = self.plan()
        self.assertIn(f"draft: python3 -B scripts/draft-release.py {self.tag} --expect-commit {self.sha} --notes ", recovery)
        self.assertIn("draft: harness/gh-token.sh owner -- python3 -B scripts/draft-release.py", self.plan(owner=True))
        self.assertIn(str(notes), recovery)
        self.assertIn("/new?tag=" + self.tag, recovery)
        self.releases.append(dict(tag_name=self.tag, draft=True, id=42, name=self.tag))
        resumed = self.plan()
        self.assertNotIn("draft: ", resumed)
        self.assertIn("--release-id 42", resumed)
        self.assertIn("--make-latest false", resumed)
        self.assertIn("--make-latest true", self.plan("yes"))

    def test_reinspect_after_empty_publication_response(self):
        self.tagged()
        self.releases.append(dict(tag_name=self.tag, draft=True, id=42, name=self.tag))
        self.assertIn(f"ask: python3 -B scripts/publish-release.py {self.tag} ", self.plan())
        self.releases[0].update(draft=False, immutable=True)
        with self.assertRaisesRegex(ValueError, "expected-latest"):
            self.plan()
        with self.assertRaisesRegex(ValueError, "Latest read-back"):
            self.plan(expected_latest=self.tag)
        result = self.plan(expected_latest=self.latest)
        self.assertNotIn("ask: ", result)
        self.assertIn("Latest harness-v1.3", result)
        self.assertIn("next: /dev-harness-sync " + self.tag, result)
        self.releases[0]["immutable"] = False
        with self.assertRaisesRegex(ValueError, "immutable"):
            self.plan()
