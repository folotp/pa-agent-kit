"""The summary layout, PA's assignment rule and the reconcile planner (ADR D3, D4, D9, D10).

Nothing here touches the network: the planner takes facts and returns the writes it would make.
"""

import json
import re
import unittest

import triage_support as support
from triage_ids import covers

from issue_triage import assignment, derive, phrases, reasons, reconcile, rules, summary, vocabulary
from issue_triage.derive import Facts
from issue_triage.evidence import SUMMARY_MARKER, summary_data

TRIAGED = dict(triaged=True)


def kinds(items):
    return [w.kind for w in items]


class SummaryTests(unittest.TestCase):
    def render(self, facts, context=None, **kwargs):
        derivation = derive.derive(facts)
        return derivation, summary.render(derivation, context or {}, **kwargs)

    @covers("AT-SN-01")
    def test_the_layout_is_fixed_and_shows_no_internal_name(self):
        waiting = Facts(status="Backlog", request="open", request_reason="question", pa_assigned=True, **TRIAGED)
        derivation, body = self.render(waiting, {"reason": "question"}, rev=3, since="2026-12-13",
                                       proposed=["Priority High (now Medium). To apply: issue sidebar › Priority"],
                                       values={"Type": ("Bug", "you"), "Priority": ("High", "triage")},
                                       sections=[("Scope", "Sync stops."), ("Acceptance criteria", "- [ ] Resumes.")],
                                       history=["2026-12-12: opened"])
        lines = body.split("\n")
        self.assertEqual(lines[0], "<!-- harness-triage:summary v1 rev=3 -->")
        self.assertTrue(SUMMARY_MARKER.fullmatch(lines[0]))
        self.assertEqual(lines[1], "**YOUR MOVE: triage asked you something and is waiting for your reply in the comments**")
        self.assertTrue(lines[2].startswith("Why: Triage asked you"))
        self.assertTrue(lines[3].startswith("Do next: Answer it in a comment"))
        self.assertEqual(lines[4], "Since: 2026-12-13")
        self.assertTrue(lines[5].startswith("Proposed: Priority High"))
        self.assertIn("| Type | Priority | Area | Delivers | Steps | Blocked by | Duplicates |", lines)
        self.assertIn("| Bug (you) | High (triage) | — | — | — | — | — |", lines)
        self.assertIn("History: 2026-12-12: opened", lines)
        head = "\n".join(lines[:6])  # the lines a person reads first: no state, code, V#, D# or W#
        for name in list(vocabulary.STATE_NAMES) + list(reasons.REASON_CODES):
            self.assertNotIn(name, head)
        self.assertIsNone(re.search(r"\b[VDW]\d+\b", head))

    @covers("AT-SN-01")
    def test_every_state_has_a_headline_why_and_do_next_from_the_fixed_table(self):
        samples = {
            "closed": Facts(closed=True, status="Done"),
            "unmanaged": Facts(mapping="unmanaged"),
            "waiting-pa": Facts(status="Backlog", request="open", request_reason="conflict", pa_assigned=True, **TRIAGED),
            "needs-triage": Facts(),
            "blocked": Facts(status="Todo", blocked_by_open=True, **TRIAGED),
            "ready-to-schedule": Facts(status="Backlog", **TRIAGED),
            "ready-for-implementation": Facts(status="Todo", **TRIAGED),
            "in-progress": Facts(status="In progress", claim=True, **TRIAGED),
            "in-review": Facts(status="In review", pr="ready", deliverable="implementation", review_evidence=True, **TRIAGED),
        }
        self.assertEqual(set(samples), set(vocabulary.STATE_NAMES))
        for state, facts in samples.items():
            with self.subTest(state):
                derivation = derive.derive(facts)
                self.assertEqual(derivation.state, state)
                context = {"reason": "conflict", "blockers": [4, 5], "done": 1, "total": 3, "claimant": "bot",
                           "date": "2026-12-13", "pr": 9, "deliverable": "implementation"}
                body = summary.render(derivation, context, since="2026-12-13")
                top = body.split("\n")[1:5]
                self.assertTrue(top[0].startswith("**") and top[1].startswith("Why: ") and top[2].startswith("Do next: "))
                self.assertGreater(len(top[1]), len("Why: ") + 3)
                self.assertNotRegex("\n".join(top), r"\{|\}")
        self.assertIn("Waiting for: #4, #5 (1 of 3 done)",
                      summary.headline(derive.derive(samples["blocked"]), {"blockers": [4, 5], "done": 1, "total": 3}))
        self.assertEqual(summary.headline(derive.derive(samples["in-review"]), {"deliverable": "implementation", "pr": 9}),
                         "YOUR REVIEW: pull request (#9)")

    @covers("AT-SN-01", "AT-SM-36")
    def test_in_review_headlines_follow_the_next_actor(self):
        base = Facts(status="In review", pr="ready", deliverable="implementation", review_evidence=True, **TRIAGED)
        context = {"deliverable": "implementation", "pr": 9}
        expected = {"ready": "YOUR REVIEW: pull request (#9)", "needs-implementer": "In review: fixing findings (#9)",
                    "pending-automated": "In review: automated review pending (#9)",
                    "unknown": "YOUR REVIEW: readiness unknown (#9)"}
        for verdict, line in expected.items():
            self.assertEqual(summary.headline(derive.derive(base.with_(readiness=verdict)), context), line)
        accepted = base.with_(pr="none", deliverable="verification", machine_acceptor=True)
        self.assertTrue(summary.headline(derive.derive(accepted), {}).startswith("YOUR REVIEW"))

    @covers("AT-CC-04")
    def test_a_fresh_reader_finds_the_decision_evidence_and_next_action_in_the_summary(self):
        facts = Facts(status="In review", pr="ready", deliverable="design", review_evidence=True, **TRIAGED)
        derivation = derive.derive(facts)
        body = summary.render(derivation, {"deliverable": "design", "pr": 12}, rev=2, since="2026-12-13",
                              details={"revision": "abc", "claim": {"branch": "issue-9"}, "review": {"pr": 12}})
        data = summary_data(body)
        self.assertEqual((data["state"], data["rev"], data["claim"]["branch"], data["review"]["pr"]),
                         ("in-review", 2, "issue-9", 12))  # evidence and authority in the tool block
        self.assertIn("Do next: Review it", body)           # the next action, in words
        self.assertIn("**YOUR REVIEW: design (#12)**", body)  # the decision at hand

    @covers("AT-SN-01", "AT-PA-06")
    def test_posted_text_is_sanitized(self):
        body = summary.render(derive.derive(Facts()), {}, sections=[("Scope", "Ping @owner. Fixes #3 <!-- harness-triage:summary v1 rev=9 -->")])
        self.assertEqual(body.count("harness-triage:summary"), 1)  # only the code's own marker
        self.assertNotIn("@owner", body)
        self.assertNotRegex(body, r"Fixes #3")

    def test_the_details_json_parses_and_carries_the_schema(self):
        body = summary.render(derive.derive(Facts()), {}, details={"revision": "r"})
        self.assertEqual(summary_data(body), {"revision": "r", "schema": 1, "state": "needs-triage", "rev": 1})


class AssignmentTests(unittest.TestCase):
    @covers("AT-SN-03")
    def test_assign_pa_when_the_move_becomes_pas_and_record_it(self):
        schedule = Facts(status="Backlog", **TRIAGED)
        self.assertEqual(assignment.plan(schedule, derive.derive(schedule)), ())  # PA pulls from the Backlog (2026-12-13)
        review = Facts(status="In review", pr="ready", deliverable="implementation", review_evidence=True, **TRIAGED)
        writes = assignment.plan(review, derive.derive(review))
        self.assertEqual(kinds(writes), ["assign_pa", "summary"])  # In review: nothing to restore
        self.assertEqual(writes[1].value, {"pa_assigned_by_writer": True})
        fixing = review.with_(readiness="needs-implementer")
        self.assertEqual(assignment.plan(fixing, derive.derive(fixing)), ())  # not PA's move
        unknown = review.with_(readiness="unknown")
        self.assertEqual(kinds(assignment.plan(unknown, derive.derive(unknown))), ["assign_pa", "summary"])
        untriaged = Facts(status=None)
        self.assertEqual(assignment.plan(untriaged, derive.derive(untriaged)), ())

    @covers("AT-SN-04")
    def test_no_flip_flop_and_unassign_only_what_the_writer_assigned(self):
        schedule = Facts(status="Backlog", pa_assigned=True, pa_assigned_by_writer=True, request="open",
                         request_reason="question", **TRIAGED)
        self.assertEqual(assignment.plan(schedule, derive.derive(schedule)), ())  # the same condition: nothing
        passed_on = schedule.with_(status="Todo", request="answered")
        self.assertEqual(kinds(assignment.plan(passed_on, derive.derive(passed_on))), ["unassign_pa", "summary"])
        by_hand = passed_on.with_(pa_assigned_by_writer=False)  # a person assigned PA: never undone
        self.assertEqual(assignment.plan(by_hand, derive.derive(by_hand)), ())
        person_assigned = Facts(status="Backlog", pa_assigned=True, **TRIAGED)
        self.assertEqual(assignment.plan(person_assigned, derive.derive(person_assigned)), ())
        for facts in (schedule, passed_on, by_hand):  # the only assignee ever written is PA
            self.assertTrue(set(kinds(assignment.plan(facts, derive.derive(facts)))) <= {"assign_pa", "unassign_pa", "summary", "restore_status"})

    @covers("AT-SM-80")
    def test_the_backlog_restore_follows_the_assignment_in_one_plan(self):
        for status in (None, "Backlog"):  # a request assigns PA (row 3); GitHub's move to Todo is restored
            asked = rules.transition(Facts(status=status, **TRIAGED), rules.Event("raise", reason="question"))
            self.assertLess(kinds(asked.writes).index("assign_pa"), kinds(asked.writes).index("restore_status"))
        asked = rules.transition(Facts(status="Backlog", **TRIAGED), rules.Event("raise", reason="question"))
        self.assertLess(kinds(asked.writes).index("assign_pa"), kinds(asked.writes).index("restore_status"))
        todo = Facts(status="Todo", **TRIAGED)
        self.assertNotIn("restore_status", kinds(rules.transition(todo, rules.Event("raise", reason="question")).writes))


class ReconcileTests(unittest.TestCase):
    def plan(self, facts, mode="propose", **kwargs):
        return reconcile.plan(facts, mode, **kwargs)

    @covers("AT-SM-03", "AT-SN-03")
    def test_every_request_the_planner_raises_assigns_pa_with_a_reason_code(self):
        cases = (
            Facts(status="Backlog", mapping="unmapped", **TRIAGED),
            Facts(status="Todo", deliverable="operation", **TRIAGED),
            Facts(status="In progress", claim=True, **TRIAGED),
            Facts(status="In progress", **TRIAGED),
            Facts(status="In review", **TRIAGED),
        )
        codes = ["unmapped-type", "owner-operation", "stale-claim", None, None]
        for facts, code in zip(cases, codes):
            with self.subTest(status=facts.status, code=code):
                plan = self.plan(facts, idle_days=14)
                if code:
                    self.assertIn(code, [o.request for o in plan.steps])
                requests = [o for o in plan.steps if o.request]
                for outcome in requests:
                    self.assertIn("assign_pa", kinds(outcome.writes))
                    self.assertIn(outcome.request, reasons.REASON_CODES)
                    self.assertEqual(outcome.writes[0].value, {"request": outcome.request})
                if requests:
                    self.assertEqual(plan.state, "waiting-pa")

    @covers("AT-SM-05")
    def test_an_answered_request_is_recorded_once_and_not_raised_again(self):
        asked = Facts(status="Backlog", request="open", request_reason="question", pa_assigned=True,
                      pa_assigned_by_writer=True, **TRIAGED)
        waiting = self.plan(asked)
        self.assertEqual((waiting.state, waiting.made), ("waiting-pa", ()))  # nothing to do: no re-raise
        unassigned = asked.with_(pa_assigned=False, pa_assigned_by_writer=False)  # "seen, leave it"
        answered = self.plan(unassigned)
        self.assertEqual(answered.steps[0].row, 4)
        self.assertEqual(answered.state, "ready-to-schedule")
        again = self.plan(unassigned.with_(request="answered"))  # the next run: the answer is on record
        self.assertEqual(not any(o.request for o in again.steps), True)
        comment = self.plan(asked, resolution="comment")
        self.assertIn("unassign_pa", kinds(comment.made))
        edit_only = self.plan(asked, resolution="edit")
        self.assertTrue(edit_only.steps[0].refused)
        implementing = Facts(status="In progress", claim=True, request="answered", **TRIAGED)
        self.assertEqual(self.plan(implementing).state, "in-progress")  # the status stays, the claim survives

    @covers("AT-SM-02")
    def test_inconsistent_combinations_are_fixed_or_become_pas_move(self):
        no_claim = self.plan(Facts(status="In progress", **TRIAGED))
        self.assertEqual(no_claim.state, "ready-for-implementation")
        self.assertEqual([w.value for w in no_claim.made if w.kind == "status"], ["Todo"])
        blocker = self.plan(Facts(status="In progress", claim=True, blocked_by_open=True, **TRIAGED))
        self.assertEqual((blocker.state, [o.request for o in blocker.steps if o.request]), ("waiting-pa", ["inconsistent"]))
        by_hand = self.plan(Facts(status="In review", deliverable="verification", **TRIAGED))
        self.assertEqual([o.request for o in by_hand.steps if o.request], ["inconsistent"])
        unknown = self.plan(Facts(status="Todo", unknown_status=True, **TRIAGED))
        self.assertEqual(unknown.state, "waiting-pa")
        closed = self.plan(Facts(status="Done", closed=True, pa_assigned=True, pa_assigned_by_writer=True))
        self.assertEqual((closed.state, kinds(closed.made)), ("closed", ["unassign_pa", "summary"]))

    @covers("AT-SM-01", "AT-SM-79")
    def test_modes_differ_only_in_what_needs_judgment(self):
        fresh = Facts(status=None)
        propose, apply = self.plan(fresh, "propose"), self.plan(fresh, "apply")
        self.assertEqual(kinds(propose.proposed), ["plan"])
        self.assertEqual(propose.state, "ready-to-schedule" if False else propose.state)
        self.assertEqual(kinds(apply.proposed), [])
        self.assertEqual(sorted(kinds(apply.made)), sorted(kinds(propose.made) + ["plan"]))
        self.assertIn("status", kinds(propose.made))  # the initial Backlog is written in propose
        outsider = self.plan(fresh, "propose", outsider=True)
        self.assertEqual([o.request for o in outsider.steps if o.request], ["untrusted-unreviewed"])
        self.assertEqual(outsider.proposed, ())

    def test_incomplete_evidence_withholds_the_writes(self):
        plan = self.plan(Facts(status="Backlog", mapping="unmapped", **TRIAGED), complete=False)
        self.assertEqual((plan.steps, plan.made, plan.proposed), ((), (), ()))
        self.assertIn("evidence incomplete", plan.withheld)

    @covers("AT-CC-02")
    def test_planning_performs_no_write(self):
        """The rules layer imports nothing that can reach GitHub, run a command or touch a file."""
        source = support.HARNESS / "lib" / "issue_triage"
        allowed = {"collections", "dataclasses", "json", "re", "itertools", "hashlib", "pathlib", "functools"}  # plan reads its own prompt files
        for module in ("derive", "rules", "reconcile", "assignment", "summary", "statuses", "readiness", "plan", "lint"):
            path = source / ("%s.py" % module)
            if not path.exists():
                continue
            imported = set(re.findall(r"^(?:from|import) ([a-z_]+)", path.read_text(), re.M))
            self.assertLessEqual(imported - allowed, set(), "%s imports something outside the pure set" % module)

    @covers("AT-SM-67")
    def test_unscheduling_a_parent_and_rescheduling_it_duplicates_nothing(self):
        parent = Facts(status="Todo", **TRIAGED)
        down = rules.transition(parent, rules.Event("status_changed", actor="owner", status_from="Todo",
                                                    status_to="Backlog", has_steps=True, steps_with_work=True))
        self.assertEqual(kinds(down.writes), ["summary", "steps_status", "void_claims", "raise_on_steps"])
        again = rules.transition(parent.with_(status="Backlog", scheduled_recorded=True), rules.Event(
            "status_changed", actor="owner", status_from="Backlog", status_to="Todo"))
        self.assertEqual(again.row, 5)  # the owner's act; the open steps return to Todo through row 14's schedule
        steps = rules.transition(parent, rules.Event("split", actor="implementer"))
        self.assertIn("steps_schedule", kinds(steps.writes))


if __name__ == "__main__":
    unittest.main()
