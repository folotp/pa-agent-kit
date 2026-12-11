"""The core constants of issue triage agree with ADR 0001 (D2, D3, D4, D13, D16) and with themselves."""

import re
import unittest

import triage_support as support

from issue_triage import limits, phrases, reasons, transitions, vocabulary


class DecisionRecordAgreementTest(unittest.TestCase):
    """Each constant is a word-for-word copy of the ADR table it comes from."""

    def test_transition_table_is_the_adr_d4_table(self):
        adr = support.adr_table("#", "From", "To", "Actor", "Writes", "Guard")
        self.assertEqual(33, len(adr))
        self.assertEqual(adr, transitions.rows())
        self.assertEqual(list(range(1, 34)), [t.number for t in transitions.TRANSITIONS])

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
        self.assertEqual(27, len(reasons.REASON_CODES))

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
        self.assertEqual(support.adr_table("Limit", "Value"),
                         [[l.label, l.display] for l in limits.ENGINEERING_LIMITS])

    def test_thresholds_are_the_adr_scorer_bands(self):
        bands = support.adr_table("Score", "Treatment")
        self.assertEqual(["Below 0.35", "0.35 to 0.6", "0.6 or more"], [r[0] for r in bands])
        self.assertEqual((0.35, 0.6), (limits.DUPLICATE_DROP_BELOW, limits.DUPLICATE_JUDGE_AT))
        self.assertEqual(10, limits.SETTLE_DELAY_SECONDS)

    def test_markers_are_the_three_the_adr_defines(self):
        for marker in vocabulary.MARKERS.values():
            self.assertIn("`%s`" % marker, support.adr_text())
        self.assertEqual({"summary", "claim", "release"}, set(vocabulary.MARKERS))


class InternalConsistencyTest(unittest.TestCase):
    def test_names_are_unique(self):
        for names in (vocabulary.STATE_NAMES, vocabulary.DELIVERABLE_NAMES, vocabulary.CATEGORY_NAMES,
                      vocabulary.PRIORITY_LEVEL_NAMES, reasons.REASON_CODES, limits.VARIABLE_NAMES):
            self.assertEqual(len(names), len(set(names)))

    def test_precedence_runs_from_one_without_gaps(self):
        self.assertEqual(list(range(1, 11)), [s.precedence for s in vocabulary.STATES])

    def test_every_name_in_a_transition_endpoint_is_a_core_state_or_reason_code(self):
        known = set(vocabulary.STATE_NAMES) | set(reasons.REASON_CODES)
        for t in transitions.TRANSITIONS:
            for name in re.findall(r"`([a-z]+(?:-[a-z]+)*)`", t.from_state + " " + t.to_state):
                self.assertIn(name, known, "transition %d" % t.number)

    def test_every_reason_has_text_in_both_languages(self):
        for r in reasons.REASONS:
            for text in (r.why, r.do_next, r.why_fr, r.do_next_fr):
                self.assertTrue(text.strip(), r.code)
                self.assertNotIn("`%s`" % r.code, text, "a reason's text never shows its code")
                self.assertNotRegex(text, r"(?<![\w-])%s(?![\w-])" % re.escape(r.code))

    def test_french_table_has_every_english_phrase(self):
        self.assertEqual(set(phrases.HEADLINES["en"]), set(phrases.HEADLINES["fr"]))
        self.assertEqual(set(phrases.SUMMARY_LABELS["en"]), set(phrases.SUMMARY_LABELS["fr"]))
        self.assertEqual(set(phrases.REVIEW_WHAT["en"]), set(phrases.REVIEW_WHAT["fr"]))
        self.assertEqual(set(phrases.LANGUAGES), set(phrases.STUB_SUMMARY))
        self.assertEqual(set(phrases.LANGUAGES), set(phrases.NOTIFICATION))

    def test_headlines_cover_every_state_and_use_the_same_fields_in_both_languages(self):
        keys = set(phrases.HEADLINES["en"])
        self.assertTrue({s.split(".")[0] for s in keys} >= set(vocabulary.STATE_NAMES))
        for key in keys:
            fields = lambda lang: set(re.findall(r"{(\w+)}", phrases.HEADLINES[lang][key]))
            self.assertEqual(fields("en"), fields("fr"), key)

    def test_english_headlines_start_as_the_state_table_says(self):
        for state in vocabulary.STATES:
            headline = phrases.HEADLINES["en"].get(state.name) or phrases.HEADLINES["en"]["in-review.owner"]
            literal = re.split(r"[:{]", headline)[0].rstrip()
            self.assertTrue(state.headline_start.startswith(literal), state.name)

    def test_render_fills_fields_and_refuses_an_unknown_language(self):
        self.assertEqual("In progress: bot since 2026-12-11",
                         phrases.render(phrases.HEADLINES, "in-progress", claimant="bot", date="2026-12-11"))
        self.assertEqual("FERMÉ : fait", phrases.render(phrases.HEADLINES, "closed", "fr", reason="fait"))
        with self.assertRaises(ValueError):
            phrases.render(phrases.HEADLINES, "closed", "de", reason="x")

    def test_variable_defaults_lie_inside_their_bounds(self):
        for v in limits.VARIABLES:
            if v.choices is None:
                self.assertTrue(v.low <= v.default <= v.high, v.name)
            else:
                self.assertIn(v.default, v.choices)

    def test_limits_dictionary_matches_the_table(self):
        self.assertEqual({l.key: l.value for l in limits.ENGINEERING_LIMITS}, limits.LIMITS)


if __name__ == "__main__":
    unittest.main()
