"""The six `TRIAGE_*` repository variables: defaults, clamping and model families (ADR D13, guide 4.2)."""

import unittest

import triage_support as support  # noqa: F401  (puts harness/lib on sys.path)
from triage_ids import covers

from issue_triage import limits, tables, variables


def one(name, raw):
    return {v.name: v for v in variables.effective({name: raw})}[name]


class DefaultsAndClampingTest(unittest.TestCase):
    @covers("AT-CC-07")
    def test_unset_uses_the_default_of_every_variable(self):
        for values in (None, {}, {"TRIAGE_UNKNOWN": "5"}):
            got = variables.effective(values)
            self.assertEqual([v.name for v in limits.VARIABLES], [g.name for g in got])
            self.assertEqual([v.default for v in limits.VARIABLES], [g.value for g in got])
            self.assertEqual({"default"}, {g.status for g in got})

    @covers("AT-CC-07")
    def test_a_blank_or_missing_value_is_unset(self):
        for raw in ("", "  ", None):
            self.assertEqual("default", one("TRIAGE_STALE_PA_DAYS", raw).status, raw)

    @covers("AT-CC-07")
    def test_a_value_that_is_not_text_is_refused_not_silently_dropped(self):
        got = one("TRIAGE_STALE_PA_DAYS", 500)
        self.assertEqual((14, "refused"), (got.value, got.status))

    @covers("AT-CC-07")
    def test_an_integer_out_of_bounds_is_clamped_to_the_nearest_bound(self):
        for variable in (v for v in limits.VARIABLES if v.choices is None):
            below, above = one(variable.name, str(variable.low - 1000)), one(variable.name, str(variable.high + 1000))
            self.assertEqual((variable.low, "clamped"), (below.value, below.status), variable.name)
            self.assertEqual((variable.high, "clamped"), (above.value, above.status), variable.name)

    @covers("AT-CC-07")
    def test_the_bounds_themselves_and_surrounding_spaces_are_accepted_as_given(self):
        for variable in (v for v in limits.VARIABLES if v.choices is None):
            for number in (variable.low, variable.default, variable.high):
                got = one(variable.name, " %d " % number)
                self.assertEqual((number, "set"), (got.value, got.status), variable.name)

    @covers("AT-CC-07")
    def test_a_value_that_is_not_a_whole_number_is_refused_and_the_default_applies(self):
        for raw in ("ten", "1.5", "1e2", "0x10", "٣", "--1", "5 5", "9" * 200 + "x"):
            got = one("TRIAGE_STALE_PA_DAYS", raw)
            self.assertEqual((limits.VARIABLES[4].default, "refused"), (got.value, got.status), raw)
            self.assertLessEqual(len(got.detail), 160, raw)

    @covers("AT-CC-07")
    def test_a_huge_number_is_clamped_not_overflowed_or_defaulted(self):
        for digits in (19, 60, 65, 100000):
            self.assertEqual((365, "clamped"), tuple(one("TRIAGE_STALE_PA_DAYS", "9" * digits)[i] for i in (1, 3)))
            self.assertEqual((1, "clamped"), tuple(one("TRIAGE_STALE_PA_DAYS", "-" + "9" * digits)[i] for i in (1, 3)))
            self.assertEqual((0, "clamped"), tuple(one("TRIAGE_MODEL_RUNS_PER_DAY", "-" + "9" * digits)[i] for i in (1, 3)))
        # leading zeros are not digits of the number: a long run of them still reads as the small number
        self.assertEqual((5, "set"), tuple(one("TRIAGE_STALE_PA_DAYS", "0" * 100 + "5")[i] for i in (1, 3)))
        self.assertEqual((0, "set"), tuple(one("TRIAGE_MODEL_RUNS_PER_DAY", "0" * 100)[i] for i in (1, 3)))

    @covers("AT-CC-07")
    def test_the_report_carries_the_default_and_the_bounds_the_guide_prints(self):
        for variable in limits.VARIABLES:
            got = one(variable.name, None)
            self.assertEqual(variable.default, got.default)
        _, rows = tables.find_table(support.GUIDE.read_text(), list(limits.VARIABLE_COLUMNS))
        self.assertEqual([limits.bounds_text(v) for v in limits.VARIABLES], [r[3] for r in rows])


class ModelFamilyTest(unittest.TestCase):
    @covers("AT-CC-08")
    def test_a_family_name_is_accepted_in_any_case(self):
        for name in ("TRIAGE_MODEL_CLASSIFY", "TRIAGE_MODEL_JUDGE"):
            for raw, family in (("haiku", "haiku"), ("Sonnet", "sonnet"), (" SONNET ", "sonnet")):
                got = one(name, raw)
                self.assertEqual((family, "set"), (got.value, got.status), (name, raw))

    @covers("AT-CC-08")
    def test_opus_fable_and_versioned_ids_are_refused_and_the_default_family_applies(self):
        defaults = {"TRIAGE_MODEL_CLASSIFY": "haiku", "TRIAGE_MODEL_JUDGE": "sonnet"}
        for name, default in defaults.items():
            for raw in ("opus", "fable", "claude-sonnet-5-5", "claude-haiku-5-5", "sonnet-5.5", "haiku\nopus",
                        "sonnet,opus", "claude-opus-5-5", "x" * 500):
                got = one(name, raw)
                self.assertEqual((default, "refused"), (got.value, got.status), (name, raw))
                self.assertIn("model family", got.detail)
                self.assertLessEqual(len(got.detail), 160, raw)

    @covers("AT-CC-08")
    def test_the_families_the_variables_allow_are_the_only_ones_the_core_names(self):
        self.assertEqual(("haiku", "sonnet"), limits.VARIABLES[2].choices)
        self.assertEqual(limits.VARIABLES[2].choices, limits.VARIABLES[3].choices)


class EffectiveMapTest(unittest.TestCase):
    def test_the_map_holds_the_six_values(self):
        got = variables.effective_map({"TRIAGE_MODEL_RUNS_PER_DAY": "0", "TRIAGE_MODEL_JUDGE": "opus"})
        self.assertEqual(6, len(got))
        self.assertEqual(0, got["TRIAGE_MODEL_RUNS_PER_DAY"])
        self.assertEqual("sonnet", got["TRIAGE_MODEL_JUDGE"])


if __name__ == "__main__":
    unittest.main()
