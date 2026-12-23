"""pin-release.py against a bare repository and a stand-in for GitHub's API, no network."""
import contextlib
import importlib.util
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from release_fixtures import FakeGitHub, disposable_checkout, git, workflow_arguments

SPEC = importlib.util.spec_from_file_location(
    "pin_release", Path(__file__).resolve().parents[1] / "scripts" / "pin-release.py")
pin = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = pin
SPEC.loader.exec_module(pin)


class PinReleaseTests(unittest.TestCase):
    """Two published releases of one plugin, alpha/v1.0.0 (`old`) and alpha/v1.1.0 (`new`), on main."""

    def setUp(self):
        self.remote, self.repo = disposable_checkout(self)
        self.github = FakeGitHub(self.remote, self.workflow)
        api = mock.patch.object(pin.tag_release, "api", self.github.api)
        api.start()
        self.addCleanup(api.stop)
        self.old = self.release("1.0.0")
        self.new = self.release("1.1.0")

    def workflow(self, inputs):
        """The job's step on GitHub: the arguments come from release-write.yml itself."""
        script, *argv = workflow_arguments(self.repo.parent, inputs)
        self.assertEqual(script, "scripts/pin-release.py")
        with contextlib.redirect_stdout(io.StringIO()):
            return pin.main(argv, repo=self.repo)

    def release(self, version, ref="main"):
        for name, value in ((".claude-plugin/marketplace.json", {"plugins": [{"name": "alpha", "source": "./plugins/alpha"}]}),
                            ("plugins/alpha/.claude-plugin/plugin.json", {"name": "alpha", "version": version})):
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(value))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", version)
        git(self.repo, "push", "-q", "origin", f"HEAD:{ref}")
        commit = git(self.repo, "rev-parse", "HEAD")
        self.publish(f"alpha/v{version}", commit)
        return commit

    def publish(self, tag, commit):
        git(self.remote, "update-ref", f"refs/tags/{tag}", commit)
        self.github.releases[f"releases/tags/{tag}"] = {"tag_name": tag, "draft": False, "immutable": True}

    def set_stable(self, commit):
        git(self.remote, "update-ref", "refs/tags/stable", commit)

    def stable(self):
        return git(self.remote, "for-each-ref", "--format=%(objectname)", "refs/tags/stable")

    def run_main(self, *extra, tag="alpha/v1.1.0", commit=None, stable="none"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = pin.main([tag, "--expect-commit", commit or self.new, "--expect-stable", stable, *extra],
                              repo=self.repo)
        return status, out.getvalue()

    def assert_refused(self, reason, extra=(), **kwargs):
        before = self.stable()
        status, out = self.run_main(*extra, **kwargs)
        self.assertEqual((status, self.github.writes(), self.stable()), (1, [], before), out)
        self.assertIn(reason, out)

    def test_creates_stable_when_it_is_absent(self):
        status, out = self.run_main()
        self.assertEqual((status, self.stable()), (0, self.new), out)
        (_, path, body), = self.github.writes()
        self.assertEqual(path, "actions/workflows/release-write.yml/dispatches")
        inputs = {key: value for key, value in body["inputs"].items() if key != "request"}
        self.assertEqual(inputs, {"operation": "pin", "target": "alpha/v1.1.0", "commit": self.new, "stable": "none"})

    def test_moves_forward(self):
        self.set_stable(self.old)
        status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.stable()), (0, self.new), out)
        self.assertIn("forward", out)

    def test_a_return_to_an_older_release_says_so(self):
        self.set_stable(self.new)
        status, out = self.run_main(tag="alpha/v1.0.0", commit=self.old, stable=self.new)
        self.assertEqual((status, self.stable()), (0, self.old), out)
        self.assertIn("BACK", out)

    def test_replaces_an_annotated_stable(self):
        git(self.repo, "tag", "-a", "-m", "stable", "stable", self.old)
        git(self.repo, "push", "-q", "origin", "refs/tags/stable")
        status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.stable()), (0, self.new), out)

    def test_dry_run_and_a_pin_already_in_place_write_nothing(self):
        self.set_stable(self.old)
        status, out = self.run_main("--dry-run", stable=self.old)
        self.assertEqual((status, self.github.writes(), self.stable()), (0, [], self.old), out)
        self.set_stable(self.new)
        status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.github.writes()), (0, []), out)
        self.assertIn("already", out)

    def test_refuses_when_stable_changed_since_the_plan(self):
        self.assert_refused("changed since the plan", stable=self.old)
        self.set_stable(self.old)
        self.assert_refused("changed since the plan")
        self.assert_refused("changed since the plan", stable="c" * 40)

    def test_refuses_when_stable_changes_while_the_release_is_checked(self):
        self.set_stable(self.old)

        def moved_meanwhile(*args):
            git(self.remote, "update-ref", "-d", "refs/tags/stable")
            return self.github.api(*args)

        with mock.patch.object(pin.tag_release, "api", moved_meanwhile):
            status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.github.writes(), self.stable()), (1, [], ""), out)
        self.assertIn("changed since the plan", out)

    def test_refuses_a_release_that_is_not_published_and_immutable(self):
        release = self.github.releases["releases/tags/alpha/v1.1.0"]
        for change in ({"immutable": False}, {"immutable": None}, {"draft": True}, {"tag_name": "alpha/v1.0.0"}):
            with self.subTest(change=change), mock.patch.dict(release, change):
                self.assert_refused("published immutable")

    def test_refuses_when_github_has_no_release_for_the_tag(self):
        with mock.patch.object(pin.tag_release, "api", side_effect=RuntimeError("HTTP 404")):
            self.assert_refused("HTTP 404")

    def test_refuses_another_commit_than_the_tag_stands_for(self):
        self.assert_refused("not at", commit=self.old)
        self.assert_refused("is not on origin", tag="alpha/v9.0.0")

    def test_refuses_a_commit_off_main(self):
        commit = self.release("1.2.0", ref="other")
        self.assert_refused("not on origin/main", tag="alpha/v1.2.0", commit=commit)

    def test_refuses_a_tag_that_is_not_a_plugin_release(self):
        for tag in ("harness-v1.8", "alpha/v3.0.0", "beta/v1.1.0"):
            with self.subTest(tag=tag):
                self.publish(tag, self.new)
                self.assert_refused(tag, tag=tag)

    def test_refuses_short_commits(self):
        self.assert_refused("--expect-commit needs", commit=self.new[:12])
        self.assert_refused("--expect-commit needs", commit="none")
        self.assert_refused("--expect-stable needs", stable=self.old[:12])

    def test_the_remote_decides_after_an_unclear_answer(self):
        self.set_stable(self.old)
        self.github.conclusion = "failure"
        self.assertEqual(self.run_main(stable=self.old)[0], 0)
        self.set_stable(self.old)
        with mock.patch.object(pin, "push_stable", side_effect=RuntimeError("refused by a ruleset")):
            status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.stable()), (1, self.old), out)
        self.assertIn("https://example.invalid/run", out)

    def test_a_move_by_someone_else_just_before_the_push_is_never_overwritten(self):
        """Creation, a move forward after a rollback to an ancestor, and a move back."""
        push, ancestor = pin.push_stable, self.old
        newest = self.release("1.2.0")
        for planned, other, tag, commit in (("none", ancestor, "alpha/v1.1.0", self.new),
                                            (self.new, ancestor, "alpha/v1.2.0", newest),
                                            (newest, self.new, "alpha/v1.0.0", self.old)):
            if planned != "none":
                self.set_stable(planned)

            def moved_meanwhile(*args, other=other):
                self.set_stable(other)
                push(*args)

            with self.subTest(planned=planned), mock.patch.object(pin, "push_stable", moved_meanwhile):
                status, out = self.run_main(tag=tag, commit=commit, stable=planned)
                self.assertEqual((status, self.stable()), (1, other), out)

    def test_a_re_run_of_an_old_approved_move_is_refused(self):
        """PA approved old to new, then went back to old: the first run's inputs fit again."""
        self.set_stable(self.old)
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "GITHUB_RUN_ATTEMPT": "2"}):
            self.assert_refused("re-run", stable=self.old, extra=("--in-workflow",))

    def test_the_direct_write_works_only_inside_github_actions(self):
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "", "GITHUB_RUN_ATTEMPT": "1"}):
            self.assert_refused("workflow only", extra=("--in-workflow",))


if __name__ == "__main__":
    unittest.main()
