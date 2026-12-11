"""tools/workshop/prose_only.py and tools/workshop/run_tests.py (#257).

The prose-only verdict lets CI skip the unit-test suites, so a wrong "yes" hides a failing test:
these tests pin what may be called prose and that the runner fails on any failed module.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "workshop"))
import prose_only  # noqa: E402

RUN_TESTS = ROOT / "tools" / "workshop" / "run_tests.py"


class WhyNotProseTest(unittest.TestCase):
    TESTS = 'ADR = HARNESS / "docs" / "named-by-a-test.md"'

    def verdict(self, path):
        return prose_only.why_not_prose(path, self.TESTS)

    # Fixture names are made up on purpose: a real document's name here would make it "named by
    # a unit test", so never prose-only.
    def test_markdown_under_the_docs_roots_is_prose(self):
        for path in ("docs/fixture-257-a.md", "harness/docs/fixture-257-b.md", "docs/sub/fixture-257-c.md"):
            with self.subTest(path=path):
                self.assertIsNone(self.verdict(path))

    def test_everything_else_is_not(self):
        cases = {
            "docs/fixture-257.py": "not Markdown",
            "fixture-257.md": "outside docs/ and harness/docs/",
            "harness/fixture-257.md": "outside docs/ and harness/docs/",
            "plugins/p/docs/fixture-257.md": "outside docs/ and harness/docs/",
            "docs/adr/fixture-257.md": "an ADR, compared with code constants",
            "harness/docs/adr/fixture-257.md": "an ADR, compared with code constants",
            "harness/docs/named-by-a-test.md": "named by a unit test",
        }
        for path, reason in cases.items():
            with self.subTest(path=path):
                self.assertEqual(self.verdict(path), reason)

    def test_the_scan_covers_both_unit_test_suites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel, word in (("tests/test_a.py", "one"), ("tests/helper.py", "two"),
                              ("tools/new-repo/test_b.py", "three"), ("tools/new-repo/b.py", "four")):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(word)
            text = prose_only.test_text(root)
        # Helpers of tests/ count (a support module may name a document); tools' non-test code does not.
        self.assertEqual(sorted(text.split()), ["one", "three", "two"])


class ChangedPathsTest(unittest.TestCase):
    """The verdict on a real diff, in a disposable repository."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.git("init", "-q", "-b", "main")
        (self.tmp / "docs").mkdir()
        (self.tmp / "docs" / "a.md").write_text("a\n")
        self.commit("base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def tearDown(self):
        subprocess.run(["rm", "-rf", str(self.tmp)], check=True)

    def git(self, *args):
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull}
        return subprocess.run(["git", "-C", str(self.tmp), *args], capture_output=True, text=True, check=True, env=env).stdout

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def paths(self):
        original = prose_only.ROOT
        prose_only.ROOT = self.tmp
        try:
            return prose_only.changed_paths(self.base, "HEAD")
        finally:
            prose_only.ROOT = original

    def test_a_rename_lists_both_names(self):
        self.git("mv", "docs/a.md", "docs/b.md")
        self.commit("rename")
        self.assertEqual(sorted(self.paths()), ["docs/a.md", "docs/b.md"])

    def test_a_rename_out_of_docs_is_not_prose(self):
        self.git("mv", "docs/a.md", "a.md")
        self.commit("move out")
        reasons = [prose_only.why_not_prose(p, "") for p in self.paths()]
        self.assertIn("outside docs/ and harness/docs/", reasons)

    def test_an_empty_change_is_not_prose_only(self):
        self.commit("empty")
        result = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "workshop" / "prose_only.py"), "--base", "HEAD"],
                                capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no changed file", result.stdout)

    def test_a_bad_base_is_an_error_not_a_yes(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "workshop" / "prose_only.py"), "--base", "0" * 40],
                                capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


class RunTestsTest(unittest.TestCase):
    def run_suite(self, files, **env):
        with tempfile.TemporaryDirectory() as tmp:
            for name, body in files.items():
                Path(tmp, name).write_text(body)
            env = {k: v for k, v in os.environ.items() if k != "PROSE_ONLY_CHANGE"} | env
            return subprocess.run([sys.executable, "-B", str(RUN_TESTS), tmp, "--jobs", "2"],
                                  capture_output=True, text=True, env=env, timeout=120)

    PASS = "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): pass\n"
    FAIL = "import unittest\nclass T(unittest.TestCase):\n    def test_bad(self): self.fail('red')\n"

    def test_all_modules_pass(self):
        result = self.run_suite({"test_a.py": self.PASS, "test_b.py": self.PASS})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("2 modules passed", result.stdout)

    def test_one_failed_module_fails_the_run_and_is_named(self):
        result = self.run_suite({"test_a.py": self.PASS, "test_b.py": self.FAIL})
        self.assertEqual(result.returncode, 1)
        self.assertIn("1 of 2 modules failed", result.stderr)
        self.assertIn("test_b.py", result.stderr)
        self.assertIn("red", result.stdout)

    def test_an_import_error_fails_the_run(self):
        result = self.run_suite({"test_a.py": "import no_such_module_257\n"})
        self.assertEqual(result.returncode, 1)

    def test_no_module_fails(self):
        result = self.run_suite({"helper.py": self.PASS})
        self.assertEqual(result.returncode, 1)
        self.assertIn("no test_*.py module", result.stderr)

    def test_the_prose_only_skip_needs_the_exact_value(self):
        skipped = self.run_suite({"test_b.py": self.FAIL}, PROSE_ONLY_CHANGE="true")
        self.assertEqual(skipped.returncode, 0)
        self.assertIn("skipped: the change is prose-only", skipped.stdout)
        for value in ("", "false", "True", "1"):
            with self.subTest(value=value):
                self.assertEqual(self.run_suite({"test_b.py": self.FAIL}, PROSE_ONLY_CHANGE=value).returncode, 1)


if __name__ == "__main__":
    unittest.main()
