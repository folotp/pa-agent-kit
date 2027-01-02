"""The core constants of issue triage agree with ADR 0001 (D2, D3, D4, D13, D16) and with themselves."""

import re
import unittest

import triage_support as support

from issue_triage import limits, phrases, reasons, tables, transitions, vocabulary


class DecisionRecordAgreementTest(unittest.TestCase):
    """Each constant is a word-for-word copy of the ADR table it comes from."""

    def test_transition_table_is_the_adr_d4_table(self):
        adr = support.adr_table("#", "From", "To", "Actor", "Writes", "Guard")
        self.assertEqual(14, len(adr))
        self.assertEqual(adr, transitions.rows())
        self.assertEqual(list(range(1, 15)), [t.number for t in transitions.TRANSITIONS])

    def test_actors_are_the_ones_the_transitions_use(self):
        used = {a for t in transitions.TRANSITIONS for a in re.findall(r"\b[TIOHG]\b", t.actor)}
        self.assertEqual(set(transitions.ACTORS), used)

    def test_derived_states_are_the_adr_d3_table_in_precedence_order(self):
        adr = support.adr_table("#", "State", "Rule", "Headline (what the owner reads)")
        core = [[str(s.precedence), s.name, s.rule, s.headline] for s in vocabulary.STATES]
        self.assertEqual([[r[0], support.plain(r[1]), support.plain(r[2]), r[3]] for r in adr],
                         [[r[0], r[1], support.plain(r[2]), r[3]] for r in core])

    def test_reason_codes_are_the_adr_list_in_order(self):
        self.assertEqual(support.adr_reason_codes(), list(reasons.REASON_CODES))
        self.assertEqual(23, len(reasons.REASON_CODES))

    def test_categories_deliverables_and_rubric_are_the_adr_tables(self):
        self.assertEqual([[support.plain(r[0]), r[1], r[2]] for r in support.adr_table("Category", "Meaning")],
                         [[c.name, c.meaning, c.readiness_evidence] for c in vocabulary.CATEGORIES])
        self.assertEqual([[support.plain(r[0]), r[1]] for r in support.adr_table("Deliverable", "Ends when")],
                         [[d.name, d.ends_when] for d in vocabulary.DELIVERABLES])
        self.assertEqual({support.plain(r[0]): r[1] for r in support.adr_table("Deliverable", "Review evidence")},
                         {d.name: d.review_evidence for d in vocabulary.DELIVERABLES})
        self.assertEqual(support.adr_table("Option", "Former", "Scheduling decision"),
                         [list(p) for p in vocabulary.PRIORITY_LEVELS])

    def test_variables_and_limits_are_the_adr_d13_tables(self):
        adr = support.adr_table("Variable", "Default", "Bounds")
        self.assertEqual([[support.plain(r[0]), support.plain(r[1]), support.plain(r[2])] for r in adr],
                         [[v.name, support.plain(limits.default_text(v)), support.plain(limits.bounds_text(v))]
                          for v in limits.VARIABLES])
        added, = (rows for header, rows in tables.find_tables(support.ADR_REQUESTS.read_text())
                  if header == ["Added limit", "Value"])
        changed, = (dict(rows) for header, rows in tables.find_tables(support.ADR_ANSWER.read_text())
                    if header == ["Changed limit", "Value"])
        first = support.adr_table("Limit", "Value")
        self.assertLessEqual(set(changed), {label for label, _ in first})
        self.assertEqual([[label, changed.get(label, value)] for label, value in first] + added,
                         [[l.label, l.display] for l in limits.ENGINEERING_LIMITS])

    def test_thresholds_are_the_adr_scorer_bands(self):
        bands = support.adr_table("Score", "Treatment")
        self.assertEqual(["Below 0.35", "0.35 to 0.6", "0.6 or more"], [r[0] for r in bands])
        self.assertEqual((0.35, 0.6), (limits.DUPLICATE_DROP_BELOW, limits.DUPLICATE_JUDGE_AT))

    def test_the_marker_is_the_one_the_adr_defines(self):
        for marker in vocabulary.MARKERS.values():
            self.assertIn("`%s`" % marker, support.adr_text())
        self.assertEqual({"summary"}, set(vocabulary.MARKERS))

    def test_task_classes_are_core_constants(self):
        self.assertEqual([("CLASSIFY", "haiku", "low"), ("JUDGE", "sonnet", "medium")],
                         [tuple(c) for c in vocabulary.TASK_CLASSES])


class InternalConsistencyTest(unittest.TestCase):
    def test_names_are_unique(self):
        for names in (vocabulary.STATE_NAMES, vocabulary.DELIVERABLE_NAMES, vocabulary.CATEGORY_NAMES,
                      vocabulary.PRIORITY_LEVEL_NAMES, reasons.REASON_CODES, limits.VARIABLE_NAMES):
            self.assertEqual(len(names), len(set(names)))

    def test_precedence_runs_from_one_without_gaps(self):
        self.assertEqual(list(range(1, 10)), [s.precedence for s in vocabulary.STATES])

    def test_every_name_in_a_transition_endpoint_is_a_core_state_or_reason_code(self):
        known = set(vocabulary.STATE_NAMES) | set(reasons.REASON_CODES) | {"take"}  # `take`: a command, named in row 7
        for t in transitions.TRANSITIONS:
            for name in re.findall(r"`([a-z]+(?:-[a-z]+)*)`", t.from_state + " " + t.to_state):
                self.assertIn(name, known, "transition %d" % t.number)

    def test_every_reason_has_text_that_never_shows_its_code(self):
        for r in reasons.REASONS:
            for text in (r.why, r.do_next):
                self.assertTrue(text.strip(), r.code)
                self.assertNotIn("`%s`" % r.code, text, "a reason's text never shows its code")
                self.assertNotRegex(text, r"(?<![\w-])%s(?![\w-])" % re.escape(r.code))

    def test_headlines_cover_every_state(self):
        self.assertTrue({s.split(".")[0] for s in phrases.HEADLINES} >= set(vocabulary.STATE_NAMES))

    def test_the_stub_is_the_adr_wording(self):
        self.assertIn(phrases.STUB_SUMMARY, " ".join(support.adr_text().split()))

    def test_headlines_start_as_the_state_table_says(self):
        for state in vocabulary.STATES:
            headline = phrases.HEADLINES.get(state.name) or phrases.HEADLINES["in-review.owner"]
            literal = re.split(r"[:{]", headline)[0].rstrip()
            self.assertTrue(state.headline_start.startswith(literal), state.name)

    def test_headline_templates_fill_their_fields(self):
        self.assertEqual("In progress: bot since 2026-12-11",
                         phrases.HEADLINES["in-progress"].format(claimant="bot", date="2026-12-11"))

    def test_variable_defaults_are_levels_and_the_ladder_is_ordered(self):
        for v in limits.VARIABLES:
            self.assertIn(v.default, v.choices)
        self.assertEqual(("off", "low", "medium", "high"), vocabulary.AUTONOMY_LEVELS)
        self.assertEqual(("Low", "Medium", "High"), vocabulary.RISK_LEVELS)

    def test_limits_dictionary_matches_the_table(self):
        self.assertEqual({l.key: l.value for l in limits.ENGINEERING_LIMITS}, limits.LIMITS)


if __name__ == "__main__":
    unittest.main()
