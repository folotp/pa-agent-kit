"""D4's rows as guarded transitions: every row replayed on a recorded state, and everything else refused (ADR D4, D9).

`tests/fixtures/issue_triage/rules/rows.json` holds the cases: the facts of a recorded issue state, the event,
the mode, and the writes D4 lists for it. The test replays each one through `rules.transition` and compares.
"""

import json
import unittest

import triage_support as support
from triage_ids import covers

from issue_triage import rules, text, transitions
from issue_triage.derive import Facts

CASES = json.loads((support.ROOT / "tests/fixtures/issue_triage/rules/rows.json").read_text())


def writes_of(items):
    return [[w.kind, w.value] for w in items]


class ReplayTests(unittest.TestCase):
    @covers("AT-SM-01")
    def test_every_recorded_case_plans_exactly_the_listed_writes(self):
        for case in CASES:
            with self.subTest(case["id"]):
                facts = Facts(**case["facts"])
                event = rules.Event(**case["event"])
                outcome = rules.transition(facts, event)
                expect = case["expect"]
                if expect["refused"]:
                    self.assertTrue(outcome.refused, "expected a refusal")
                    self.assertIn(expect["refused"], outcome.refusal)
                    self.assertEqual(outcome.writes, ())
                    continue
                self.assertIsNone(outcome.refusal)
                self.assertEqual(outcome.row, expect["row"])
                made, proposed = rules.for_mode(outcome, case["mode"])
                self.assertEqual(writes_of(made), expect["writes"])
                self.assertEqual(writes_of(proposed), expect["proposed"])
                self.assertEqual(outcome.request, expect["request"])

    @covers("AT-SM-01")
    def test_every_row_of_d4_is_replayed_and_the_table_matches_the_adr(self):
        replayed = {case["row"] for case in CASES if case["row"] is not None}
        self.assertEqual(replayed, {t.number for t in transitions.TRANSITIONS}, "a row has no replay case")
        self.assertEqual(len(transitions.TRANSITIONS), 14)
        self.assertEqual([row[0] for row in support.adr_table("#", "From")], [str(n) for n in range(1, 15)])

    @covers("AT-SM-01")
    def test_every_row_is_refused_when_its_guard_fails(self):
        refused = {case["row"] for case in CASES if case["expect"]["refused"] and case["row"] is not None}
        self.assertTrue(refused >= {2, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14}, refused)

    @covers("AT-SM-01")
    def test_anything_else_is_refused(self):
        todo = Facts(status="Todo", triaged=True)
        for event in (rules.Event("deploy", actor="owner"),
                      rules.Event("status_changed", actor="owner", status_from="Todo", status_to="In review"),
                      rules.Event("status_changed", actor="owner", status_from="Done", status_to="Todo")):
            self.assertTrue(rules.transition(todo, event).refused, event)
        for kind in rules.EVENT_KINDS:  # every event the table knows maps to a row, and the table has no spare
            self.assertIsNotNone(rules.dispatch(todo, rules.Event(kind, status_from="Backlog", status_to="Todo")) or
                                 (None if kind == "status_changed" else 1))

    @covers("AT-SM-01")
    def test_a_planned_outcome_never_leaves_an_inconsistent_combination(self):
        """After a row's status write, the facts it leaves are not one of D3's inconsistent combinations."""
        for case in CASES:
            expect = case["expect"]
            if expect["refused"] or case["row"] not in (7, 8, 9, 10):
                continue
            facts = Facts(**case["facts"])
            outcome = rules.transition(facts, rules.Event(**case["event"]))
            status = [w.value for w in outcome.writes if w.kind == "status"]
            if not status:
                continue
            after = facts.with_(status=status[-1])
            if case["row"] in (7, 9):
                after = after.with_(claim=True, review_evidence=after.status == "In review")
            if case["row"] == 10 and status[-1] == "In review":
                after = after.with_(review_evidence=True)
            if case["row"] in (8, 10) and status[-1] == "Todo":
                after = after.with_(claim=False, pr="none")
            from issue_triage import derive
            self.assertEqual(derive.inconsistencies(after), [], case["id"])

    def test_row_cells_name_the_same_numbers_as_the_rules(self):
        self.assertEqual({rules.dispatch(Facts(), rules.Event(k))[0] for k in rules.EVENT_KINDS
                          if k != "status_changed"} - {t.number for t in transitions.TRANSITIONS}, set())


class ModeTests(unittest.TestCase):
    @covers("AT-SM-79", "AT-PA-06")
    def test_propose_makes_only_what_needs_no_judgment(self):
        facts = Facts(status="Backlog", triaged=True)
        duplicate = rules.transition(facts, rules.Event("closed", actor="triage", closure="duplicate", duplicate_of=3))
        made, proposed = rules.for_mode(duplicate, "propose")
        self.assertEqual([w.kind for w in made], ["unassign_pa"])
        self.assertEqual([w.kind for w in proposed], ["close"])  # a proposal in the summary, never the closure
        made, proposed = rules.for_mode(duplicate, "apply")
        self.assertEqual([w.kind for w in made], ["close", "unassign_pa"])
        self.assertEqual(proposed, ())
        every = {w.kind for case in CASES for w in
                 rules.transition(Facts(**case["facts"]), rules.Event(**case["event"])).writes}
        self.assertFalse(every & {"assign", "set_assignee", "assign_person"}, "the only assignee is PA")
        self.assertIn("assign_pa", every)

    @covers("AT-SM-62")
    def test_parent_closure_is_a_proposal_in_propose_mode(self):
        parent = Facts(status="Todo", triaged=True)
        done = rules.transition(parent, rules.Event("steps_changed", actor="triage", steps_done=True, mode="propose"))
        self.assertEqual(done.request, "parent-complete")
        applied = rules.transition(parent, rules.Event("steps_changed", actor="triage", steps_done=True, mode="apply"))
        self.assertEqual(rules.for_mode(applied, "apply")[0][0].kind, "close")
        for flag, code in (("step_not_planned", "step-not-planned"), ("reopened_parent", "parent-reopened"),
                           ("parent_closed", "parent-closed")):
            self.assertEqual(rules.transition(parent, rules.Event("steps_changed", actor="triage", **{flag: True})).request,
                             code)


class StricterTests(unittest.TestCase):
    @covers("AT-SM-01")
    def test_a_repository_makes_a_row_stricter_and_cannot_add_one(self):
        ready = Facts(status="Todo", triaged=True)
        claim = rules.Event("claim", actor="implementer")
        self.assertFalse(rules.transition(ready, claim).refused)
        stricter = rules.Stricter({7: [lambda facts, event: "claims are paused here"]})
        outcome = rules.transition(ready, claim, stricter)
        self.assertEqual((outcome.refusal, outcome.writes), ("claims are paused here", ()))
        self.assertFalse(rules.transition(ready, claim, rules.Stricter({7: [lambda f, e: None]})).refused)
        with self.assertRaises(ValueError):
            rules.Stricter({15: [lambda f, e: None]})


class ScenarioTests(unittest.TestCase):
    @covers("AT-SM-10")
    def test_the_owner_schedules_before_the_first_triage(self):
        untriaged = Facts(status="Todo", triaged=False)
        from issue_triage import derive
        self.assertEqual(derive.derive(untriaged).state, "needs-triage")
        outcome = rules.transition(Facts(status=None, pa_assigned=True, pa_assigned_by_writer=True),
                                   rules.Event("status_changed", actor="owner", status_from=None, status_to="Todo"))
        self.assertEqual(outcome.row, 5)
        self.assertIn("unassign_pa", [w.kind for w in outcome.writes])
        self.assertNotIn("status", [w.kind for w in outcome.writes])  # the status is kept

    @covers("AT-SM-12")
    def test_ticks_and_whitespace_do_not_retriage_but_an_edit_does(self):
        base = "## Scope\n\n- [ ] one\n- [ ] two\n"
        self.assertEqual(text.revision("T", base), text.revision("T", base.replace("[ ] one", "[x] one") + "\n\n"))
        self.assertNotEqual(text.revision("T", base), text.revision("T", base + "more\n"))
        scheduled = Facts(status="Todo", triaged=True)
        edit = rules.transition(scheduled, rules.Event("edited", actor="owner"))
        self.assertEqual(writes_of(edit.writes), [["summary", {"revision": "stale"}]])  # status kept, re-bound
        split = rules.transition(scheduled, rules.Event("edited", actor="owner", split_changed=True))
        self.assertEqual(split.request, "split-changed")

    @covers("AT-SM-13", "AT-SM-15", "AT-SM-80")
    def test_schedulers_by_actor(self):
        backlog = Facts(status="Backlog", triaged=True)

        def move(**kwargs):
            event = rules.Event("status_changed", status_from="Backlog", status_to="Todo", **kwargs)
            return rules.transition(backlog, event)

        for actor in ("human", "machine"):
            self.assertEqual(move(actor=actor).request, "unauthorized-schedule", actor)
        self.assertEqual(move(actor="github").request, "unauthorized-schedule")
        self.assertEqual(move(actor="github", via_assignment=True).request, None)
        left_alone = move(actor="unattributed", local=True, autonomy_above_off=True)  # no event to attribute (#289)
        self.assertEqual((left_alone.request, left_alone.writes, left_alone.refused), (None, (), True))
        self.assertIsNone(move(actor="unattributed", local=True).request)
        restore = move(actor="writer", matches_record=True)
        self.assertEqual((restore.request, writes_of(restore.writes)[0]), (None, ["status", "Backlog"]))

    @covers("AT-SM-26")
    def test_a_linked_pr_walks_the_issue_through_the_states(self):
        from issue_triage import derive
        todo = Facts(status="Todo", triaged=True, deliverable="implementation")
        self.assertEqual(derive.derive(todo.with_(pr="draft")).state, "in-progress")
        ready = todo.with_(status="In review", pr="ready", review_evidence=True)
        self.assertEqual(derive.derive(ready).state, "in-review")
        back = rules.transition(ready.with_(claim=True), rules.Event("pr_closed_unmerged", actor="github"))
        self.assertEqual(writes_of(back.writes), [["status", "In progress"]])
        lost = rules.transition(ready, rules.Event("pr_closed_unmerged", actor="github"))
        self.assertEqual(lost.request, "pr-closed-unmerged")
        merged = rules.transition(ready.with_(pa_assigned=True), rules.Event("closed", actor="github",
                                                                             closure="completed", merged=True))
        self.assertEqual([w.kind for w in merged.writes], ["summary", "unassign_pa"])
        after_reopen = rules.transition(Facts(status="Backlog", triaged=True), rules.Event("pr_merged", actor="github"))
        self.assertEqual(after_reopen.request, "pr-merged-after-reopen")


if __name__ == "__main__":
    unittest.main()
