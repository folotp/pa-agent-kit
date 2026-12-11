"""tools/workshop/run_tests.py (#257): the parallel runner must fail whenever a module fails."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUN_TESTS = Path(__file__).resolve().parents[1] / "tools" / "workshop" / "run_tests.py"

PASS = "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): pass\n"
FAIL = "import unittest\nclass T(unittest.TestCase):\n    def test_bad(self): self.fail('red')\n"


class RunTestsTest(unittest.TestCase):
    def run_suite(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            for name, body in files.items():
                Path(tmp, name).write_text(body)
            return subprocess.run([sys.executable, "-B", str(RUN_TESTS), tmp, "--jobs", "2"],
                                  capture_output=True, text=True, timeout=120)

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


if __name__ == "__main__":
    unittest.main()
