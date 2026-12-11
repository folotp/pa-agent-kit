"""The traceability check: acceptance IDs against tests and pending entries (ADR D17, plan 1.1)."""

import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import triage_support as support

sys.path.insert(0, str(support.ROOT / "tools" / "workshop"))
import check_triage  # noqa: E402

TABLE = "| ID | Scenario | Expected result |\n|---|---|---|\n%s\n"
ROW = "| %s | scenario | result |"


def make_root(rows, covered=(), pending=(), extra_tests="", guide=True):
    """A scratch repository: an acceptance table of `rows` (IDs or full lines), a test citing `covered`, and a
    pending list `pending` of (session, ids)."""
    root = Path(tempfile.mkdtemp(prefix="triage-trace."))
    (root / "harness" / "docs").mkdir(parents=True)
    (root / "tests").mkdir()
    lines = [r if r.startswith("|") else ROW % r for r in rows]
    (root / "harness" / "docs" / "issue-triage-acceptance.md").write_text("# T\n\n" + TABLE % "\n".join(lines))
    cites = "".join('@covers("%s")\ndef test_%d(): pass\n' % (i, n) for n, i in enumerate(covered))
    (root / "tests" / "test_issue_triage_a.py").write_text("from triage_ids import covers\n" + cites + extra_tests)
    calls = "".join('pending(%s)\n' % ", ".join(repr(a) for a in (s, *ids)) for s, ids in pending)
    (root / "tests" / "triage_pending.py").write_text("from triage_ids import pending\n" + calls)
    if guide:
        (root / "harness" / "issue-triage.md").write_text(support.GUIDE.read_text())
    return root


class TraceabilityTest(unittest.TestCase):
    def check(self, **kwargs):
        root = make_root(**kwargs)
        self.addCleanup(shutil.rmtree, root)
        return check_triage.traceability(root)

    def test_every_id_covered_or_pending_passes_and_is_counted(self):
        problems, covered, by_session, total = self.check(
            rows=["AT-CC-01", "AT-CC-02", "AT-CC-03"], covered=["AT-CC-01"],
            pending=[("S2.1", ["AT-CC-02"]), ("S1.2", ["AT-CC-03"])])
        self.assertEqual(([], ["AT-CC-01"], {"S2.1": ["AT-CC-02"], "S1.2": ["AT-CC-03"]}, 3),
                         (problems, covered, by_session, total))

    def test_an_id_with_no_test_and_no_pending_entry_fails(self):
        problems, *_ = self.check(rows=["AT-CC-01", "AT-CC-02"], covered=["AT-CC-01"])
        self.assertEqual(["AT-CC-02 has neither a test (@covers) nor a pending entry"], problems)

    def test_a_test_citing_an_unknown_id_fails(self):
        problems, *_ = self.check(rows=["AT-CC-01"], covered=["AT-CC-01", "AT-CC-99"])
        self.assertEqual(["test_issue_triage_a.py cites AT-CC-99, which is not an acceptance ID"], problems)

    def test_a_pending_entry_for_an_unknown_id_fails(self):
        problems, *_ = self.check(rows=["AT-CC-01"], covered=["AT-CC-01"], pending=[("S2.1", ["AT-CC-77"])])
        self.assertEqual(["triage_pending.py: pending AT-CC-77 is not an acceptance ID"], problems)

    def test_an_id_that_is_covered_and_still_pending_fails(self):
        problems, *_ = self.check(rows=["AT-CC-01"], covered=["AT-CC-01"], pending=[("S2.1", ["AT-CC-01"])])
        self.assertEqual(["AT-CC-01 is covered by test_issue_triage_a.py and still pending for S2.1"], problems)

    def test_a_duplicate_or_malformed_id_fails(self):
        problems, *_ = self.check(rows=["AT-CC-01", "AT-CC-01", "at-cc-2"], covered=["AT-CC-01"])
        self.assertIn("acceptance: duplicate ID AT-CC-01", problems)
        self.assertIn("acceptance: malformed ID 'at-cc-2'", problems)

    def test_a_retired_row_is_neither_required_nor_counted(self):
        problems, covered, _, total = self.check(
            rows=["AT-CC-01", "| AT-CC-02 | old | Retired: merged into AT-CC-01 |"], covered=["AT-CC-01"])
        self.assertEqual(([], ["AT-CC-01"], 1), (problems, covered, total))

    def test_a_bad_pending_call_fails(self):
        problems, *_ = self.check(rows=["AT-CC-01"], covered=["AT-CC-01"], pending=[("soon", ["AT-CC-01"])])
        self.assertTrue(any("pending() takes a session like S2.1" in p for p in problems), problems)

    def test_the_same_id_pending_in_two_sessions_fails(self):
        problems, *_ = self.check(rows=["AT-CC-01"], pending=[("S2.1", ["AT-CC-01"]), ("S3.1", ["AT-CC-01"])])
        self.assertEqual(["triage_pending.py:3: AT-CC-01 is pending twice"], problems)

    def test_covers_with_a_computed_argument_fails(self):
        problems, *_ = self.check(rows=["AT-CC-01"], covered=["AT-CC-01"],
                                  extra_tests='ID = "AT-CC-01"\n@covers(ID)\ndef test_x(): pass\n')
        self.assertTrue(any("covers() takes string literals only" in p for p in problems), problems)

    def test_covers_on_a_helper_or_a_bare_call_fails(self):
        problems, *_ = self.check(rows=["AT-CC-01"], extra_tests='@covers("AT-CC-01")\ndef helper(): pass\ncovers("AT-CC-01")\n')
        self.assertEqual(2, sum("covers() must decorate" in p for p in problems), problems)

    def test_an_unknown_section_code_and_a_table_without_an_id_column_fail(self):
        problems, *_ = self.check(rows=["AT-XX-01"], covered=[])
        self.assertIn("acceptance: malformed ID 'AT-XX-01'", problems)
        root = make_root(rows=["AT-CC-01"], covered=["AT-CC-01"])
        self.addCleanup(shutil.rmtree, root)
        doc = root / "harness" / "docs" / "issue-triage-acceptance.md"
        doc.write_text(doc.read_text() + "\n| Scenario | Expected result |\n|---|---|\n| x | y |\n")
        self.assertTrue(any("without an ID column" in p for p in check_triage.traceability(root)[0]))

    def test_covers_works_on_a_class_and_with_several_ids(self):
        problems, covered, _, _ = self.check(
            rows=["AT-CC-01", "AT-CC-02"],
            extra_tests='@covers("AT-CC-01", "AT-CC-02")\nclass T:\n    pass\n')
        self.assertEqual(([], ["AT-CC-01", "AT-CC-02"]), (problems, covered))


class RepositoryTest(unittest.TestCase):
    """The real acceptance document, tests and pending list."""

    def test_the_repository_passes_its_own_traceability_check(self):
        problems, covered, by_session, total = check_triage.traceability(support.ROOT)
        self.assertEqual([], problems)
        self.assertGreaterEqual(total, 190)
        self.assertEqual(total, len(covered) + sum(len(v) for v in by_session.values()))

    def test_every_pending_session_is_a_session_of_the_plan(self):
        plan = (support.HARNESS / "docs" / "issue-triage-implementation-plan.md").read_text()
        _, _, by_session, _ = check_triage.traceability(support.ROOT)
        for session in by_session:
            self.assertIn("**%s (" % session, plan, session)

    def test_the_summary_lines_report_counts_and_sessions(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, check_triage.main(["--no-tests"]))
        self.assertRegex(out.getvalue(), r"\d+/\d+ acceptance IDs have a test")
        _, _, by_session, _ = check_triage.traceability(support.ROOT)
        if by_session:  # the line is printed only while a session still has scenarios to prove
            self.assertRegex(out.getvalue(), r"pending by session: S\d\.\d \d+")


if __name__ == "__main__":
    unittest.main()
