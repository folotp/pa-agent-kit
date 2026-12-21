"""tools/workshop/run_tests.py (#257): the parallel runner must run every test exactly once and
fail whenever a test, a shard or a module fails."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUN_TESTS = Path(__file__).resolve().parents[1] / "tools" / "workshop" / "run_tests.py"

PASS = "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): pass\n"
FAIL = "import unittest\nclass T(unittest.TestCase):\n    def test_bad(self): self.fail('red')\n"


def recording_module(count, body="pass"):
    """A module of `count` tests in two classes; each test creates its own marker file next to the
    module, exclusively, so a test run twice errors and a test never run leaves no marker."""
    lines = ["import unittest", "from pathlib import Path", "RAN = Path(__file__).with_name('ran')", ""]
    for cls in ("A", "B"):
        lines.append(f"class {cls}(unittest.TestCase):")
        for i in range(count // 2 if cls == "A" else count - count // 2):
            lines.append(f"    def test_{i:02d}(self):")
            lines.append(f"        (RAN / '{cls}.{i:02d}').open('x').close()")
            lines.append(f"        {body}")
    return "\n".join(lines) + "\n"


class RunTestsTest(unittest.TestCase):
    def run_suite(self, files, *extra, starts=("",)):
        """Write files (paths relative to a fresh directory), run the runner on the start dirs."""
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        for name, body in files.items():
            Path(tmp, name).parent.mkdir(parents=True, exist_ok=True)
            Path(tmp, name).write_text(body)
        (Path(tmp) / "ran").mkdir()
        self.ran = Path(tmp) / "ran"
        return subprocess.run([sys.executable, "-B", str(RUN_TESTS), *[str(Path(tmp, s)) for s in starts],
                               "--jobs", "3", *extra], capture_output=True, text=True, timeout=120, cwd=tmp)

    def test_all_modules_pass(self):
        result = self.run_suite({"test_a.py": PASS, "test_b.py": PASS})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("2 modules passed", result.stdout)

    def test_one_failed_module_fails_the_run_and_is_named(self):
        result = self.run_suite({"test_a.py": PASS, "test_b.py": FAIL})
        self.assertEqual(result.returncode, 1)
        self.assertIn("1 of 2 modules failed", result.stderr)
        self.assertIn("test_b.py", result.stderr)
        self.assertIn("red", result.stdout)

    def test_an_import_error_fails_the_run(self):
        self.assertEqual(self.run_suite({"test_a.py": "import no_such_module_257\n"}).returncode, 1)

    def test_no_module_fails(self):
        result = self.run_suite({"helper.py": PASS})
        self.assertEqual(result.returncode, 1)
        self.assertIn("no test_*.py module", result.stderr)

    def test_a_module_without_tests_fails(self):
        result = self.run_suite({"test_a.py": PASS, "test_empty.py": "import unittest\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("test_empty.py has no test", result.stdout)

    def test_shards_run_every_test_of_a_module_exactly_once(self):
        result = self.run_suite({"test_many.py": recording_module(11)}, "--shard-size", "3")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("(11 tests in 4 shards)", result.stdout)
        for i in range(1, 5):
            self.assertIn(f"== test_many.py [{i}/4]", result.stdout)
        expected = {f"A.{i:02d}" for i in range(5)} | {f"B.{i:02d}" for i in range(6)}
        self.assertEqual({p.name for p in self.ran.iterdir()}, expected)

    def test_a_failure_in_one_shard_fails_the_run(self):
        module = recording_module(8, body="self.assertFalse(self.id().endswith('B.test_02'), 'red')")
        result = self.run_suite({"test_many.py": module}, "--shard-size", "2")
        self.assertEqual(result.returncode, 1)
        self.assertIn("1 of 1 modules failed", result.stderr)
        self.assertEqual(len(list(self.ran.iterdir())), 8, "the other shards still ran")

    def test_a_shard_that_ends_without_reporting_fails(self):
        # os._exit(0) leaves no unittest summary and exit status 0: only the missing report shows it.
        module = recording_module(4, body="__import__('os')._exit(0) if self.id().endswith('B.test_01') else None")
        result = self.run_suite({"test_many.py": module}, "--shard-size", "1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the shard ended before its tests finished", result.stdout)

    def test_a_shard_refuses_a_module_whose_tests_changed_since_the_listing(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_a.py").write_text(PASS)
            result = subprocess.run([sys.executable, "-B", str(RUN_TESTS), "--shard", str(Path(tmp, "out")), tmp,
                                     "test_a.py", "0", "1", "2"],
                                    capture_output=True, text=True, timeout=60, cwd=tmp)
        self.assertEqual(result.returncode, 1)
        self.assertIn("has 1 tests, the listing found 2", result.stdout)

    def test_a_start_directory_without_modules_fails_next_to_one_with_tests(self):
        # Code review: the two suites run in one call, so an emptied or misspelled directory must
        # not pass because the other one has tests.
        for missing in ("empty", "nonexistent"):
            with self.subTest(missing=missing):
                result = self.run_suite({"one/test_a.py": PASS, "empty/helper.py": PASS}, starts=("one", missing))
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"{missing}: no test_*.py module", result.stderr)

    def test_a_class_skipped_by_its_fixture_passes_as_under_unittest(self):
        # Code review: setUpClass raising SkipTest runs none of the class's tests; that is a skip.
        skip = ("import unittest\nclass T(unittest.TestCase):\n"
                "    @classmethod\n    def setUpClass(cls): raise unittest.SkipTest('no tool')\n"
                "    def test_a(self): pass\n    def test_b(self): pass\n")
        result = self.run_suite({"test_a.py": PASS, "test_skip.py": skip})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("skipped 'no tool'", result.stdout)

    def test_output_after_the_tests_does_not_fail_a_shard(self):
        # Code review: the result travels in a file of its own, not on the output the tests share.
        late = "import atexit, sys\natexit.register(print, 'cleanup', file=sys.stderr)\n" + PASS
        result = self.run_suite({"test_a.py": late})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("cleanup", result.stdout)

    def test_two_start_directories_with_a_module_of_the_same_name_both_run(self):
        record = "import unittest\nfrom pathlib import Path\nclass T(unittest.TestCase):\n" \
                 "    def test_ok(self): (Path(__file__).parents[1] / 'ran' / Path(__file__).parent.name).touch()\n"
        result = self.run_suite({"one/test_same.py": record, "two/test_same.py": record}, starts=("one", "two"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual({p.name for p in self.ran.iterdir()}, {"one", "two"})

    def test_tests_import_from_the_working_directory_as_under_unittest(self):
        files = {"pkg_257/__init__.py": "VALUE = 7\n",
                 "suite/test_a.py": "import unittest, pkg_257\nclass T(unittest.TestCase):\n"
                                    "    def test_ok(self): self.assertEqual(pkg_257.VALUE, 7)\n"}
        result = self.run_suite(files, starts=("suite",))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
