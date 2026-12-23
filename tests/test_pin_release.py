"""pin-release.py against a bare repository and a stand-in for GitHub's API, no network."""
import contextlib
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from release_fixtures import FakeGitHub, disposable_checkout, git

SPEC = importlib.util.spec_from_file_location(
    "pin_release", Path(__file__).resolve().parents[1] / "scripts" / "pin-release.py")
pin = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = pin
SPEC.loader.exec_module(pin)


class PinReleaseTests(unittest.TestCase):
    """Two published releases of one plugin, alpha/v1.0.0 (`old`) and alpha/v1.1.0 (`new`), on main."""

    def setUp(self):
        self.remote, self.repo = disposable_checkout(self)
        self.github = FakeGitHub(self.remote)
        api = mock.patch.object(pin.tag_release, "api", self.github.api)
        api.start()
        self.addCleanup(api.stop)
        self.old = self.release("1.0.0")
        self.new = self.release("1.1.0")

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

    def writes(self):
        return [call for call in self.github.calls if call[0] != "GET"]

    def assert_refused(self, reason, **kwargs):
        before = self.stable()
        status, out = self.run_main(**kwargs)
        self.assertEqual((status, self.writes(), self.stable()), (1, [], before), out)
        self.assertIn(reason, out)

    def test_creates_stable_when_it_is_absent(self):
        status, out = self.run_main()
        self.assertEqual((status, self.stable()), (0, self.new), out)
        self.assertEqual(self.writes(), [("POST", "git/refs", {"ref": "refs/tags/stable", "sha": self.new})])

    def test_moves_forward_without_force(self):
        self.set_stable(self.old)
        status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.stable()), (0, self.new), out)
        self.assertIn("forward", out)
        self.assertEqual(self.writes(), [("PATCH", "git/refs/tags/stable", {"sha": self.new, "force": False})])

    def test_a_return_to_an_older_release_says_so_and_forces(self):
        self.set_stable(self.new)
        status, out = self.run_main(tag="alpha/v1.0.0", commit=self.old, stable=self.new)
        self.assertEqual((status, self.stable()), (0, self.old), out)
        self.assertIn("BACK", out)
        self.assertEqual(self.writes(), [("PATCH", "git/refs/tags/stable", {"sha": self.old, "force": True})])

    def test_replaces_an_annotated_stable(self):
        git(self.repo, "tag", "-a", "-m", "stable", "stable", self.old)
        git(self.repo, "push", "-q", "origin", "refs/tags/stable")
        status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.stable()), (0, self.new), out)

    def test_dry_run_and_a_pin_already_in_place_write_nothing(self):
        self.set_stable(self.old)
        status, out = self.run_main("--dry-run", stable=self.old)
        self.assertEqual((status, self.writes(), self.stable()), (0, [], self.old), out)
        self.set_stable(self.new)
        status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.writes()), (0, []), out)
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
        self.assertEqual((status, self.writes(), self.stable()), (1, [], ""), out)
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
        self.assert_refused("not for the approved commit", commit=self.old)
        self.assert_refused("stands for nothing", tag="alpha/v9.0.0")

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
        self.github.failure, self.github.applied = "HTTP 500", True
        self.assertEqual(self.run_main(stable=self.old)[0], 0)
        self.set_stable(self.old)
        self.github.failure, self.github.applied = "Repository rule violations found (HTTP 422)", False
        status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.stable()), (1, self.old), out)
        self.assertIn("bypass list", out)

    def test_a_move_by_someone_else_during_the_write_is_not_overwritten_going_forward(self):
        """The unforced update is what GitHub checks for us; REST offers no comparison with the old value."""
        self.set_stable(self.old)
        git(self.repo, "switch", "-q", "-c", "side", self.old)
        side = self.release("1.0.1", ref="side")
        real = pin.tag_release.is_ancestor

        def moved_meanwhile(*args):
            answer = real(*args)
            if args[1:] == (self.old, self.new):
                self.set_stable(side)
            return answer

        with mock.patch.object(pin.tag_release, "is_ancestor", moved_meanwhile):
            status, out = self.run_main(stable=self.old)
        self.assertEqual((status, self.stable()), (1, side), out)
        self.assertIn("fast forward", out)


if __name__ == "__main__":
    unittest.main()
