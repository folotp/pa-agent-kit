"""`harness/issue-triage explain` prints the core's tables, reads nothing and writes nothing (ADR D4, D1)."""

import os
import subprocess
import tempfile
import unittest

import triage_support as support

from issue_triage import explain, tables, transitions, vocabulary


def run(*args, cwd=None):
    return subprocess.run([str(support.COMMAND), *args], cwd=cwd, capture_output=True, text=True, timeout=30)


class ExplainCommandTest(unittest.TestCase):
    def test_the_command_is_executable_with_the_isolated_interpreter(self):
        self.assertTrue(os.access(support.COMMAND, os.X_OK))
        self.assertEqual("#!/usr/bin/python3 -IB", support.COMMAND.read_text().split("\n")[0])

    def test_explain_prints_the_14_rows_identical_to_the_adr_d4_table(self):
        done = run("explain")
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        header, rows = tables.find_table(done.stdout, ["#", "From", "To", "Actor", "Writes", "Guard"])
        self.assertEqual(support.adr_table("#", "From", "To", "Actor", "Writes", "Guard"), rows)
        self.assertEqual(14, len(rows))
        self.assertEqual(list(transitions.COLUMNS), header)

    def test_explain_names_the_five_actors_before_the_table(self):
        out = run("explain").stdout
        for actor in "TIOHG":
            self.assertIn("- **%s:**" % actor, out)

    def test_explain_with_no_topic_equals_the_transitions_topic(self):
        self.assertEqual(run("explain").stdout, run("explain", "transitions").stdout)

    def test_every_topic_prints_a_table(self):
        for topic in explain.TOPICS:
            self.assertTrue(tables.find_tables(explain.text(topic)), topic)
        self.assertEqual(0, run("explain", "limits").returncode)

    def test_the_states_topic_lists_the_ten_states_in_precedence_order(self):
        _, rows = tables.find_table(explain.text("states"), ["#", "State"])
        self.assertEqual(list(vocabulary.STATE_NAMES), [r[1] for r in rows])

    def test_an_unknown_topic_or_operation_is_refused_with_status_2(self):
        for args in (("explain", "bogus"), ("unknown-operation", "1"), ("apply", "1", "--config", "x"), (),
                     ("explain", "states", "extra")):
            done = run(*args)
            self.assertEqual(2, done.returncode, args)
            self.assertEqual("", done.stdout, args)
            self.assertTrue(done.stderr.strip(), args)

    def test_explain_writes_nothing_and_works_from_any_directory(self):
        with tempfile.TemporaryDirectory() as scratch:
            done = run("explain", cwd=scratch)
            self.assertEqual(0, done.returncode)
            self.assertEqual([], os.listdir(scratch))


class TablesTest(unittest.TestCase):
    def test_render_and_find_tables_round_trip_a_pipe_inside_a_cell(self):
        text = tables.render(["A", "B"], [["x | y", "`z`"]])
        self.assertEqual((["A", "B"], [["x | y", "`z`"]]), tables.find_tables(text)[0])

    def test_a_table_inside_a_code_fence_is_not_a_table(self):
        text = "```\n| A | B |\n|---|---|\n| 1 | 2 |\n```\n"
        self.assertEqual([], tables.find_tables(text))

    def test_a_table_inside_a_tilde_fence_is_not_a_table_and_the_fence_closes(self):
        text = "~~~\n| A | B |\n|---|---|\n| 1 | 2 |\n~~~\n\n| C |\n|---|\n| 3 |\n"
        self.assertEqual([(["C"], [["3"]])], tables.find_tables(text))

    def test_find_table_refuses_zero_or_several_matches(self):
        twice = tables.render(["A"], [["1"]]) + "\n\n" + tables.render(["A"], [["2"]])
        for text, header in (("no table", ["A"]), (twice, ["A"])):
            with self.assertRaises(LookupError):
                tables.find_table(text, header)

    def test_split_row_refuses_a_line_that_is_not_a_row(self):
        with self.assertRaises(ValueError):
            tables.split_row("not a row")


if __name__ == "__main__":
    unittest.main()
