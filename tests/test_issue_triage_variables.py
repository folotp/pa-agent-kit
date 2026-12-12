"""The effective value of `TRIAGE_AUTONOMY` (ADR 0001 D13 and D15, guide section 4.2)."""

import unittest

import triage_support  # noqa: F401  (puts harness/lib on the path)
from triage_ids import covers
from issue_triage import limits, variables
from issue_triage.vocabulary import AUTONOMY_LEVELS

NAME = "TRIAGE_AUTONOMY"


def one(raw):
    return variables.effective({NAME: raw})[0]


class EffectiveVariableTest(unittest.TestCase):
    @covers("AT-CC-07")
    def test_there_is_one_variable_and_it_defaults_to_high(self):
        self.assertEqual((NAME,), limits.VARIABLE_NAMES)
        self.assertEqual("high", limits.VARIABLES[0].default)
        for raw in (None, ""):
            item = one(raw)
            self.assertEqual(("high", "default"), (item.value, item.status), raw)

    @covers("AT-CC-07")
    def test_each_level_is_accepted_ignoring_case_and_space(self):
        for level in AUTONOMY_LEVELS:
            for raw in (level, level.upper(), "  %s\n" % level.title()):
                item = one(raw)
                self.assertEqual((level, "set"), (item.value, item.status), raw)

    @covers("AT-CC-07")
    def test_anything_else_fails_closed_to_off(self):
        for raw in (" ", "\n\t", "sky-high", "3", "true", "opus", "off;high", "highest", 7, ["high"], True):
            item = one(raw)
            self.assertEqual(("off", "refused"), (item.value, item.status), raw)
            self.assertTrue(item.detail, raw)

    @covers("AT-CC-07")
    def test_an_unknown_name_is_ignored_and_a_long_value_is_not_echoed_in_full(self):
        self.assertEqual({NAME: "high"}, variables.effective_map({"TRIAGE_UNKNOWN": "off"}))
        item = one("x" * 500)
        self.assertLess(len(item.detail), 200)
        self.assertEqual("?", variables.effective({NAME: "a\x00b"})[0].detail.split("'")[1][1])

    @covers("AT-CC-07")
    def test_the_level_in_force_is_the_lower_of_the_ceiling_and_the_variable(self):
        cases = [
            ("medium", None, "medium"),      # unset lowers nothing
            ("medium", "low", "low"),
            ("medium", "high", "medium"),    # the variable never raises the ceiling
            ("high", "off", "off"),
            ("off", "high", "off"),
            ("low", "bad value", "off"),     # a refused value fails closed
        ]
        for ceiling, raw, want in cases:
            self.assertEqual(want, variables.effective_level(ceiling, {NAME: raw}), (ceiling, raw))

    @covers("AT-CC-07")
    def test_an_unreadable_variable_or_an_unknown_ceiling_is_off(self):
        self.assertEqual("off", variables.effective_level("high", {NAME: "high"}, unreadable=True))
        self.assertEqual("off", variables.effective_level("max", {NAME: "high"}))
        self.assertEqual("off", variables.effective_level(None, {NAME: "high"}))


if __name__ == "__main__":
    unittest.main()
