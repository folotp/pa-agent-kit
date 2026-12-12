"""`./dev check` compares the guide's tables with the core constants (ADR D1; acceptance AT-CC-11)."""

import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import triage_support as support
from triage_ids import covers

sys.path.insert(0, str(support.ROOT / "tools" / "workshop"))
import check_triage  # noqa: E402
from issue_triage import guide  # noqa: E402


def scratch_root(guide_text):
    """A disposable repository root with the real acceptance document and tests, and the given guide."""
    root = Path(tempfile.mkdtemp(prefix="triage-guide."))
    for path in [support.ACCEPTANCE, *sorted((support.ROOT / "tests").glob("test_issue_triage_*.py")),
                 support.ROOT / "tests" / "triage_pending.py"]:
        target = root / path.relative_to(support.ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, target)
    (root / "harness").mkdir(exist_ok=True)
    (root / "harness" / "issue-triage.md").write_text(guide_text)
    return root


def run_check(root):
    """Run the check against `root`; return (exit status, its output)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        status = check_triage.main(["--no-tests", "--root", str(root)])
    return status, out.getvalue()


class GuideComparisonTest(unittest.TestCase):
    def setUp(self):
        self.text = support.GUIDE.read_text()

    def edited(self, old, new):
        self.assertEqual(1, self.text.count(old), "the edit must hit one place")
        return self.text.replace(old, new)

    def test_the_guide_equals_the_constants(self):
        self.assertEqual([], guide.compare(self.text))

    def test_a_reworded_headline_is_reported(self):
        findings = guide.compare(self.edited("| `ready-for-implementation` | Scheduled: nobody has started |",
                                             "| `ready-for-implementation` | Scheduled: nobody started |"))
        self.assertEqual(1, len(findings))
        self.assertIn("ready-for-implementation", findings[0])

    def test_a_changed_who_acts_is_reported(self):
        findings = guide.compare(self.edited("| Any implementer |", "| Any agent |"))
        self.assertEqual(1, len(findings))
        self.assertIn("who acts", findings[0])

    def test_a_missing_and_an_extra_state_are_reported(self):
        findings = guide.compare(self.edited("| `closed` | CLOSED |", "| `finished` | CLOSED |"))
        self.assertEqual(["guide state table lacks closed",
                          "guide state table has finished, which is not a core state"], findings)

    def test_a_changed_default_bound_or_meaning_is_reported(self):
        row = "| `high` | `off`, `low`, `medium`, `high` |"
        for old, new, label in ((row, row.replace("`high` |", "`medium` |", 1), "default"),
                                (row, row.replace(", `high` |", " |"), "bounds"),
                                ("at most the configuration", "at most that of the configuration", "what it limits")):
            findings = guide.compare(self.edited(old, new))
            self.assertEqual(1, len(findings), label)
            self.assertIn(label, findings[0])

    def test_a_missing_variable_row_is_reported(self):
        row = next(l for l in self.text.split("\n") if l.startswith("| `TRIAGE_AUTONOMY`"))
        self.assertEqual(["guide variable table lacks TRIAGE_AUTONOMY"],
                         guide.compare(self.text.replace(row + "\n", "")))

    def test_a_duplicate_row_and_a_short_row_are_reported_not_raised(self):
        row = next(l for l in self.text.split("\n") if l.startswith("| `TRIAGE_AUTONOMY`"))
        self.assertEqual(["guide variable table lists TRIAGE_AUTONOMY twice"],
                         guide.compare(self.text.replace(row, row + "\n" + row)))
        short = guide.compare(self.text.replace(row, "| `TRIAGE_AUTONOMY` | When |"))
        self.assertTrue(any("has 2 cells, expected 4" in f for f in short), short)

    def test_a_renamed_table_header_is_a_failure_not_a_skip(self):
        findings = guide.compare(self.edited("| Variable | What it limits | Default | Bounds |",
                                             "| Variable | Limits | Default | Bounds |"))
        self.assertTrue(any("expected one table" in f for f in findings))


class DevCheckTest(unittest.TestCase):
    """The check that `./dev check` runs through harness.toml fails when the guide and constants differ."""

    @covers("AT-CC-11")
    def test_dev_check_fails_on_a_deliberately_edited_guide_row(self):
        text = support.GUIDE.read_text()
        root = scratch_root(text.replace("| `high` | `off`, `low`", "| `low` | `off`, `low`", 1))
        self.addCleanup(shutil.rmtree, root)
        status, output = run_check(root)
        self.assertEqual(1, status)
        self.assertIn("check_triage: guide: guide variable TRIAGE_AUTONOMY: default is 'low'", output)

    @covers("AT-CC-11")
    def test_dev_check_passes_when_the_guide_is_unedited(self):
        root = scratch_root(support.GUIDE.read_text())
        self.addCleanup(shutil.rmtree, root)
        status, output = run_check(root)
        self.assertEqual(0, status, output)
        self.assertIn("acceptance IDs have a test", output)

    @covers("AT-CC-11")
    def test_harness_toml_runs_the_check(self):
        conf = (support.ROOT / "harness.toml").read_text()
        line = next(l for l in conf.split("\n") if l.startswith("check ="))
        self.assertIn("tools/workshop/check_triage.py", line)


if __name__ == "__main__":
    unittest.main()
