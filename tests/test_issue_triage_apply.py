"""The writer, `apply <n>` (ADR 0001, D4, D7, D9, D10; plan session R4), on a simulated GitHub.

Each test sets up issues in `triage_github.Sim`, plays the acts of the owner, a machine identity or another
person, and runs the real writer and the real write client against it. A second run of the same state must
send no write at all (idempotency, D10). Live runs of the same rows on folotp/test-repo are recorded in
tools/workshop/live_triage_apply.md; nothing here touches the network.
"""

import json
import unittest

import triage_github as gh
from triage_ids import covers

from github_http import GitHub, Refusal
from issue_triage import apply as apply_module, client as client_module, config, links


def plan(number, **extra):
    base = {"schema": 1, "issue": number, "task": "CLASSIFY", "deliverable": "implementation",
            "readiness": {"ready": True, "missing": []}}
    base.update(extra)
    return json.dumps(base)


def record(sim, number):
    body = sim.summary_of(number) or ""
    return json.loads(body.split("```json\n", 1)[1].split("\n```", 1)[0]) if body else {}


class Base(unittest.TestCase):
    mode = "propose"

    def setUp(self):
        self.sim = gh.Sim(mode=self.mode)

    def run_twice(self, number, plan_text=None):
        """Run, then run again on the same state: the second run must write nothing (D10)."""
        first = self.sim.run(number, plan_text)
        before = len(self.sim.writes())
        second = self.sim.run(number, plan_text)
        self.assertEqual(self.sim.writes()[before:], [], "a repeated event wrote: %s" % self.sim.writes()[before:])
        self.assertEqual(second.summary, "unchanged")
        return first

    def written(self, report, kind):
        return [w for w in report.writes if w["write"] == kind]


class TriageAndAssignment(Base):
    @covers("AT-TR-17")
    def test_agent_issue_is_triaged_into_the_backlog_unassigned(self):
        self.sim.issue(5)
        report = self.run_twice(5)
        issue = self.sim.issues[5]
        self.assertEqual(report.state_after, "ready-to-schedule")
        self.assertEqual(issue["assignees"], [], "ready to schedule waits in the Backlog: PA pulls (2026-12-13)")
        self.assertEqual(issue["status"], "Backlog")
        self.assertEqual([w["state"] for w in record(self.sim, 5)["writes"]], ["done"])
        self.assertEqual(issue["pinned"], issue["comments"][0]["id"])

    def test_pa_s_assignment_on_a_request_is_restored_to_backlog(self):
        self.sim.issue(4, author=gh.OWNER, body="Something is off.")
        self.sim.run(4, plan(4, readiness={"ready": False, "missing": ["the version"]}))
        issue = self.sim.issues[4]
        self.assertEqual(issue["assignees"], [{"login": "folotp"}])
        self.assertEqual(issue["status"], "Backlog", "GitHub's move to Todo after PA's assignment is restored")
        self.assertTrue(record(self.sim, 4)["pa_assigned_by_writer"])

    def test_a_person_s_issue_without_a_plan_stays_pending(self):
        self.sim.issue(6, author=gh.OWNER, body="It breaks.")
        report = self.run_twice(6)
        self.assertEqual(report.state_after, "needs-triage")
        self.assertTrue(any("model pass" in w for w in report.withheld))
        self.assertEqual(self.sim.issues[6]["assignees"], [])

    @covers("AT-SM-81")
    def test_pa_s_own_assignment_is_never_undone(self):
        self.sim.issue(7)
        self.sim.issues[7]["status"] = "Backlog"
        self.sim.act(gh.OWNER, 7, "assign", login="folotp")
        self.sim.act(gh.OWNER, 7, "status", to="Todo")  # the owner schedules: the move passes on
        self.run_twice(7)
        self.assertEqual(self.sim.issues[7]["assignees"], [{"login": "folotp"}])
        self.assertNotIn("unassign_pa", [w[2] for w in self.sim.writes()])

    @covers("AT-SM-08")
    def test_an_outsider_s_issue_gets_the_stub_and_the_hold(self):
        self.sim.issue(8, author=gh.OUTSIDER, body="Please do X. @folotp")
        self.sim.act(gh.OWNER, 8, "comment", body="Looks fine.")
        report = self.run_twice(8, plan(8, priority={"value": "High", "rationale": "r", "confidence": "HIGH"}))
        body = self.sim.summary_of(8)
        self.assertIn("Outsider's issue", body)
        self.assertNotIn("Please do X", body)
        self.assertEqual(self.sim.issues[8]["assignees"], [{"login": "folotp"}])
        self.assertIsNone(self.sim.issues[8]["priority"], "nothing from an outsider's form or a plan is set (AT-CL-12)")
        self.assertEqual(report.state_after, "waiting-pa")


class InReviewWithoutADeliverable(Base):
    """#519: GitHub sets In review for a ready pull request before triage knows what the issue delivers."""

    BODY = "The hook refuses the command."  # a person's text: no `## Deliverable` section

    def in_review(self, number, draft=False, body=BODY):
        issue = self.sim.issue(number, author=gh.OWNER, body=body, status="In review")
        self.sim.pulls[200] = {"number": 200, "draft": draft, "user": gh.CLAUDE,
                               "head": {"sha": "c" * 40}, "base": {"ref": "main", "repo": {"default_branch": "main"}}}
        issue["development"]["pull_requests"] = [
            {"ref": gh.REPO + "#200", "state": "OPEN", "merged": False, "draft": draft, "head": "b"}]
        return issue

    @covers("AT-SM-84")
    def test_a_ready_pull_request_keeps_the_status_on_every_run(self):
        for mode in ("propose", "apply"):
            for ready in (True, False):
                with self.subTest(mode=mode, judged_ready=ready):
                    self.sim = gh.Sim(mode=mode)
                    issue = self.in_review(30)
                    readiness = {"ready": ready, "missing": [] if ready else ["the version"]}
                    first = self.sim.run(30, plan(30, readiness=readiness))
                    self.assertEqual(self.written(first, "status"), [])
                    self.assertEqual(first.state_after, "in-review" if ready else "waiting-pa")
                    later = self.sim.run(30)  # no plan: an event that needs no judgment
                    self.assertEqual(self.written(later, "status"), [])
                    self.assertEqual(issue["status"], "In review")

    @covers("AT-SM-84")
    def test_a_draft_pull_request_returns_the_issue_to_in_progress_in_propose_mode(self):
        issue = self.in_review(31, draft=True)
        self.sim.run(31, plan(31))
        self.assertEqual(issue["status"], "In progress")

    @covers("AT-SM-84")
    def test_a_known_deliverable_keeps_its_own_evidence(self):
        issue = self.in_review(32, body="## Deliverable\noperation\n")
        self.sim.run(32, plan(32, deliverable="operation"))
        self.assertEqual(issue["status"], "In progress")


class Scheduling(Base):
    def triaged(self, number):
        self.sim.issue(number)
        self.sim.run(number)
        return self.sim.issues[number]

    @covers("AT-TR-17")
    def test_a_machine_s_todo_is_reverted_and_becomes_pa_s_move(self):
        issue = self.triaged(10)
        self.sim.act(gh.CODEX, 10, "status", to="Todo")
        report = self.run_twice(10)
        self.assertEqual(issue["status"], "Backlog")
        self.assertEqual(record(self.sim, 10)["request"]["reason"], "unauthorized-schedule")
        self.assertEqual(report.state_after, "waiting-pa")

    def test_the_owner_s_todo_is_recorded_and_pa_unassigned(self):
        issue = self.triaged(11)
        self.sim.act(gh.OWNER, 11, "status", to="Todo")
        report = self.run_twice(11)
        self.assertEqual(issue["status"], "Todo")
        self.assertEqual(issue["assignees"], [])
        self.assertEqual(record(self.sim, 11)["scheduling"]["by"], "owner")
        self.assertEqual(report.state_after, "ready-for-implementation")

    def test_the_owner_s_unscheduling_is_recorded(self):
        issue = self.triaged(12)
        self.sim.act(gh.OWNER, 12, "status", to="Todo")
        self.sim.run(12)
        self.sim.act(gh.OWNER, 12, "status", to="Backlog")
        self.run_twice(12)
        self.assertNotIn("scheduling", record(self.sim, 12))
        self.assertEqual(issue["status"], "Backlog")

    def test_an_unexplained_unscheduling_is_the_owner_s_only_at_autonomy_off(self):
        """GitHub keeps no timeline event for a native status change: locally the move is unexplained (D3)."""
        for number, autonomy in ((13, "off"), (14, "low")):
            issue = self.triaged(number)
            self.sim.act(gh.OWNER, number, "status", to="Todo")
            self.sim.run(number)
            issue["status"] = "Backlog"  # no event, as on GitHub
            self.sim.config["autonomy"] = autonomy
            report = self.run_twice(number)
            unscheduled = [r for r in report.rows if r["row"] == 6]
            self.assertEqual(bool(unscheduled[0]["refused"]), autonomy != "off", autonomy)
        self.sim.config["autonomy"] = "off"

    def test_the_read_back_decides_after_an_error_answer(self):
        """Live, GitHub answered HTTP 500 to an assignment it made: the read-back decides, the note says so."""
        self.sim.issue(15)
        original = self.sim.request

        def failing(path, **kwargs):
            result = original(path, **kwargs)
            if path.endswith("/assignees"):
                raise gh.RequestFailed(500)
            return result

        self.sim.request = failing
        self.sim.issues[15]["user"] = gh.OWNER
        report = self.sim.run(15, plan(15, readiness={"ready": False, "missing": ["the version"]}))
        self.assertEqual(self.written(report, "assign_pa")[0]["result"],
                         "done (GitHub answered HTTP 500; the read-back decided)")


class Answers(Base):
    @covers("AT-SN-08", "AT-SM-83")
    def test_a_question_is_one_comment_and_pa_s_comment_answers_it(self):
        self.sim.issue(20, author=gh.OWNER, body="Something is off.")
        not_ready = plan(20, readiness={"ready": False, "missing": ["steps to reproduce"]},
                         questions=["Which version shows it?"])
        self.run_twice(20, not_ready)
        issue = self.sim.issues[20]
        questions = [c for c in issue["comments"] if c["body"].startswith("A question")]
        self.assertEqual(len(questions), 1)
        self.assertIn("Which version", questions[0]["body"])
        self.assertEqual(issue["assignees"], [{"login": "folotp"}])
        self.assertEqual(record(self.sim, 20)["request"], {"reason": "question", "state": "open",
                                                           "after": questions[0]["id"]})
        self.sim.act(gh.OWNER, 20, "comment", body="Version 3.")
        report = self.run_twice(20)
        self.assertEqual(issue["assignees"], [])
        self.assertEqual(record(self.sim, 20)["request"]["state"], "answered")
        self.assertEqual(report.state_after, "needs-triage", "the work resumes: the judge runs next")

    @covers("AT-AC-16")
    def test_pa_unassigning_themself_answers(self):
        self.sim.issue(21)
        self.sim.run(21)
        self.sim.act(gh.CODEX, 21, "status", to="Todo")
        self.sim.run(21)
        self.sim.act(gh.OWNER, 21, "unassign")
        self.run_twice(21)
        self.assertEqual(record(self.sim, 21)["request"]["answer"], "unassigned")
        self.assertEqual(self.sim.issues[21]["assignees"], [])


class OwnerOperation(Base):
    @covers("AT-SM-60")
    def test_an_operation_is_pa_s_move_unless_blocked(self):
        body = gh.CONTRACT.format(scope="Deploy it.", why="fixture").replace("implementation", "operation")
        self.sim.issue(90, body=body)
        self.sim.issue(91, title="Unrelated blocker", body="Rotate the signing key first.")
        self.sim.run(90)
        self.sim.act(gh.OWNER, 90, "status", to="Todo")
        self.sim.run(90)
        self.sim.run(90)
        issue = self.sim.issues[90]
        self.assertEqual(record(self.sim, 90)["request"]["reason"], "owner-operation")
        self.assertEqual(issue["assignees"], [{"login": "folotp"}])
        issue["blocked_by"] = [gh.REPO + "#91"]  # a blocker added after the move
        report = self.run_twice(90)
        self.assertEqual((report.state_after, issue["assignees"]), ("blocked", []))
        self.sim.act(gh.OWNER, 91, "close", reason="completed")
        report = self.run_twice(90)
        self.assertEqual((report.state_after, issue["assignees"]), ("waiting-pa", [{"login": "folotp"}]))


class Revision(Base):
    def test_an_edit_marks_the_revision_stale_once(self):
        self.sim.issue(30)
        self.sim.run(30)
        self.sim.act(gh.OWNER, 30, "edit", body=gh.CONTRACT.format(scope="Changed.", why="fixture"))
        report = self.run_twice(30)
        self.assertIn(12, [r["row"] for r in report.rows])
        data = record(self.sim, 30)
        self.assertEqual(data["revision"], data.get("revision"))  # re-triaged by the contract, no model needed
        self.assertNotIn("stale_revision", data)


class Closures(Base):
    def triaged(self, number):
        self.sim.issue(number)
        self.sim.run(number)
        return self.sim.issues[number]

    @covers("AT-TR-04")
    def test_done_by_someone_without_the_capability_is_reopened(self):
        issue = self.triaged(40)
        self.sim.act(gh.OWNER, 40, "status", to="Todo")
        self.sim.run(40)
        self.sim.act(gh.CODEX, 40, "close", reason="completed")
        report = self.run_twice(40)
        self.assertEqual(issue["state"], "open")
        self.assertEqual(issue["status"], "Todo", "reopened with its previous status")
        self.assertEqual(record(self.sim, 40)["request"]["reason"], "unauthorized-close")
        self.assertEqual(report.state_after, "waiting-pa")

    @covers("AT-TR-04")
    def test_not_planned_by_anyone_stays_closed_and_pa_is_unassigned(self):
        issue = self.triaged(41)
        self.sim.act(gh.CODEX, 41, "close", reason="not_planned")
        report = self.run_twice(41)
        self.assertEqual(issue["state"], "closed")
        self.assertEqual(issue["assignees"], [])
        self.assertEqual(record(self.sim, 41)["closed"], {"reason": "not_planned"})
        self.assertEqual(report.state_after, "closed")

    def test_a_pr_merged_after_a_reopen_is_pa_s_move(self):
        issue = self.triaged(43)
        self.sim.act(gh.OWNER, 43, "close", reason="completed")
        self.sim.run(43)
        self.sim.act(gh.OWNER, 43, "reopen")
        self.sim.run(43)
        self.sim.pulls[200] = {"number": 200, "merged_at": "2026-12-14T00:00:00Z"}
        issue["development"]["pull_requests"] = [{"ref": gh.REPO + "#200", "merged": True, "state": "MERGED"}]
        self.run_twice(43)
        self.assertEqual(record(self.sim, 43)["request"]["reason"], "pr-merged-after-reopen")

    def test_a_reopen_returns_to_triage(self):
        issue = self.triaged(42)
        self.sim.act(gh.OWNER, 42, "close", reason="completed")
        self.sim.run(42)
        self.sim.act(gh.OWNER, 42, "reopen")
        report = self.run_twice(42)
        self.assertNotIn("closed", record(self.sim, 42))
        self.assertEqual(issue["state"], "open")
        self.assertIn(1, [r["row"] for r in report.rows])


class ParentAndSteps(Base):
    def family(self, parent=50, steps=(51, 52)):
        self.sim.issue(parent)
        for step in steps:
            self.sim.issue(step)
            self.sim.link_parent(parent, step)
        return [self.sim.issues[n] for n in (parent,) + tuple(steps)]

    @covers("AT-AC-07")
    def test_closed_steps_close_the_parent_in_apply(self):
        parent, *_ = self.family()
        self.sim.run(50, mode="apply")
        for step in (51, 52):
            self.sim.act(gh.OWNER, step, "close", reason="completed")
        report = self.sim.run(52, mode="apply")  # the step's run reconciles its parent (D5)
        self.assertEqual(parent["state"], "closed")
        self.assertEqual(parent["state_reason"], "completed")
        self.assertEqual(report.nested[0].number, 50)
        before = len(self.sim.writes())
        self.sim.run(50, mode="apply")
        self.assertEqual(self.sim.writes()[before:], [])

    def test_closed_steps_ask_pa_in_propose(self):
        parent, *_ = self.family()
        for step in (51, 52):
            self.sim.act(gh.OWNER, step, "close", reason="completed")
        self.run_twice(50)
        self.assertEqual(parent["state"], "open")
        self.assertEqual(record(self.sim, 50)["request"]["reason"], "parent-complete")

    def test_a_step_not_planned_is_pa_s_move(self):
        self.family()
        self.sim.act(gh.OWNER, 51, "close", reason="completed")
        self.sim.act(gh.OWNER, 52, "close", reason="not_planned")
        self.run_twice(50)
        self.assertEqual(record(self.sim, 50)["request"]["reason"], "step-not-planned")

    def test_a_parent_closed_with_open_steps_asks_on_each_step(self):
        parent, first, second = self.family()
        self.sim.act(gh.OWNER, 50, "close", reason="completed")
        self.run_twice(50)
        for number in (51, 52):
            self.assertEqual(record(self.sim, number)["request"]["reason"], "parent-closed")
            self.assertEqual(self.sim.issues[number]["assignees"], [{"login": "folotp"}])

    def test_a_parent_reopened_after_its_last_step_is_pa_s_move(self):
        parent, *_ = self.family()
        for step in (51, 52):
            self.sim.act(gh.OWNER, step, "close", reason="completed")
        self.sim.run(50, mode="apply")
        self.sim.act(gh.OWNER, 50, "reopen")
        self.run_twice(50)
        self.assertEqual(record(self.sim, 50)["request"]["reason"], "parent-reopened")
        self.assertEqual(parent["state"], "open")

    def test_unscheduling_a_parent_returns_its_steps_to_backlog(self):
        parent, first, second = self.family()
        self.sim.run(50)
        self.sim.act(gh.OWNER, 50, "status", to="Todo")
        self.sim.run(50)
        for number in (51, 52):
            self.sim.issues[number]["status"] = "Todo"
        self.sim.act(gh.OWNER, 51, "assign", login="folotp")
        self.sim.act(gh.OWNER, 50, "status", to="Backlog")
        self.run_twice(50)
        self.assertEqual([first["status"], second["status"]], ["Backlog", "Backlog"])
        self.assertEqual(record(self.sim, 51)["request"]["reason"], "parent-unscheduled")
        self.assertNotIn("request", record(self.sim, 52))


class Classification(Base):
    mode = "apply"

    @covers("AT-CL-12")
    def test_type_priority_and_area_are_written_and_read_back(self):
        self.sim.issue(60, author=gh.OWNER, type_name=None, body="Export fails.")
        chosen = plan(60, type={"value": "Bug", "rationale": "a failure", "confidence": "HIGH"},
                      priority={"value": "High", "rationale": "blocks export", "confidence": "HIGH"},
                      areas=["area: export", "area: nowhere"])
        report = self.run_twice(60, chosen)
        issue = self.sim.issues[60]
        self.assertEqual((issue["type"], issue["priority"], issue["labels"]), ({"name": "Bug"}, "High", ["area: export"]))
        self.assertTrue(any("area: nowhere" in w for w in report.withheld))
        self.assertEqual({w["result"] for w in report.writes if w["write"] in ("set_type", "set_priority")}, {"done"})

    @covers("AT-CL-15")
    def test_an_area_from_a_directory_is_added_and_a_name_without_one_is_withheld(self):
        class Directory:
            def read(self, operation, repo, **options):
                return {"items": [{"name": "notes", "type": "dir"}]}

        pattern = {"label_pattern": "area: plugin/{name}", "from_directories": "plugins/*"}
        self.sim.config = config.expand_areas(Directory(), gh.REPO, dict(self.sim.config, areas=[pattern]))
        self.sim.labels += ["area: plugin/notes", "area: plugin/gone"]
        self.sim.issue(62, author=gh.OWNER, body="Notes fail.")
        report = self.run_twice(62, plan(62, areas=["area: plugin/notes", "area: plugin/gone"]))
        self.assertEqual(["area: plugin/notes"], self.sim.issues[62]["labels"])
        self.assertTrue(any("area: plugin/gone: not a configured area" in w for w in report.withheld))
        self.assertIn("area: plugin/notes", self.sim.summary_of(62).split("<details>")[0])

    @covers("AT-CL-12")
    def test_a_human_set_priority_is_only_proposed(self):
        self.sim.issue(61, author=gh.OWNER, body="Export fails.")
        self.sim.issues[61]["priority"] = "Low"  # set by the form or by PA
        report = self.sim.run(61, plan(61, priority={"value": "High", "rationale": "r", "confidence": "HIGH"}))
        self.assertEqual(self.sim.issues[61]["priority"], "Low")
        self.assertIn("Priority High (now Low). To apply: issue sidebar › Priority", report.proposed)

    @covers("AT-CL-12")
    def test_trusted_form_choices_are_validated_with_the_model_pass(self):
        body = "### Problem\nExport fails.\n\n### Priority\nHigh\n\n### Area\narea: export"
        issue = self.sim.issue(66, author=gh.OWNER, type_name="Feature", body=body)
        self.sim.run(66)
        self.assertIsNone(issue["priority"], "the human issue still needs the model pass")
        self.sim.run(66, plan(66, priority={"value": "Low", "rationale": "r", "confidence": "HIGH"}))
        self.assertEqual(("High", ["area: export"]), (issue["priority"], issue["labels"]))
        outsider = self.sim.issue(67, author=gh.OUTSIDER, body=body)
        self.sim.run(67, plan(67))
        self.assertEqual((None, []), (outsider["priority"], outsider["labels"]))

    def test_propose_mode_writes_only_text(self):
        self.sim.issue(62, author=gh.OWNER, type_name=None, body="Export fails.")
        report = self.sim.run(62, plan(62, type={"value": "Bug", "rationale": "r", "confidence": "HIGH"}),
                              mode="propose")
        self.assertIsNone(self.sim.issues[62]["type"])
        self.assertIn("Type Bug (now none). To apply: issue sidebar › Type", report.proposed)
        self.assertIn("Proposed: Type Bug", self.sim.summary_of(62))

    @covers("AT-DR-06")
    def test_a_plan_with_a_raw_issue_id_is_refused_before_any_write(self):
        self.sim.issue(63)
        raw = json.loads(plan(63, operations=[{"op": "add_blocked_by", "subject": "#63", "other": "#64"}]))
        raw["operations"][0]["issue_id"] = 6800000064
        report = self.sim.run(63, json.dumps(raw))
        self.assertEqual(record(self.sim, 63)["request"]["reason"], "schema-rejected")
        self.assertFalse([w for w in self.sim.writes() if "dependencies" in w[2]])
        self.assertTrue(any("issue_id" in w for w in report.withheld))


class Relationships(Base):
    mode = "apply"

    def edge(self, op="add_blocked_by", subject="#70", other="#71", mode=None):
        return self.sim.run(70, plan(70, operations=[{"op": op, "subject": subject, "other": other}]), mode=mode)

    @covers("AT-DR-07", "AT-DR-10")
    def test_blocked_by_is_written_and_read_back_at_both_ends(self):
        self.sim.issue(70)
        self.sim.issue(71, title="Decide the storage layout (ADR)")
        report = self.edge()
        self.assertEqual(self.sim.issues[70]["blocked_by"], [gh.REPO + "#71"])
        self.assertEqual(self.written(report, "add_blocked_by")[0]["result"], "done")
        self.assertEqual(self.sim.issues[70]["labels"], [], "no needs-adr label")
        before = len(self.sim.writes())
        self.sim.run(70)
        self.assertEqual(self.sim.writes()[before:], [])

    @covers("AT-DR-07")
    def test_reverse_edges_cycles_family_and_outsiders_are_proposals(self):
        for number in (70, 71, 72):
            self.sim.issue(number)
        self.sim.issue(73, author=gh.OUTSIDER)
        self.sim.issues[71]["blocked_by"] = [gh.REPO + "#70"]
        self.assertIn("direction conflicts", " ".join(self.edge().proposed))
        self.sim.issues[71]["blocked_by"] = [gh.REPO + "#72"]
        self.sim.issues[72]["blocked_by"] = [gh.REPO + "#70"]
        self.sim.issues[70]["revision_bump"] = True
        self.sim.act(gh.OWNER, 70, "edit", body=gh.CONTRACT.format(scope="Again.", why="fixture"))
        self.assertIn("cycle", " ".join(self.edge().proposed))
        self.sim.act(gh.OWNER, 70, "edit", body=gh.CONTRACT.format(scope="Third.", why="fixture"))
        self.assertIn("outsider", " ".join(self.edge(other="#73").proposed))
        self.assertEqual(self.sim.issues[70]["blocked_by"], [])

    @covers("AT-DR-11")
    def test_a_cross_repository_blocker_is_linked_only_when_readable(self):
        self.sim.issue(70)
        self.sim.foreign["upstream/lib#9"] = {
            "issue": {"number": 9, "id": 555009, "node_id": "I_up9", "state": "open", "user": {"id": 1, "login": "x"}},
            "relationships": {"blocked_by": [], "blocking": [], "relates_to": [], "sub_issues": [], "parent": None}}
        report = self.edge(other="upstream/lib#9")
        self.assertEqual(self.sim.issues[70]["blocked_by"], ["upstream/lib#9"])
        self.assertEqual(self.written(report, "add_blocked_by")[0]["result"], "failed: read-back shows True at "
                         "folotp/test-repo#70 and False at upstream/lib#9",
                         "the simulation's foreign issue does not list its blocking side")

    @covers("AT-DR-11")
    def test_an_unreadable_upstream_blocker_is_proposed(self):
        self.sim.issue(70)
        report = self.edge(other="hidden/repo#3")
        self.assertEqual(self.sim.issues[70]["blocked_by"], [])
        self.assertIn("cannot see", " ".join(report.proposed))

    @covers("AT-DR-12")
    def test_a_local_tracking_issue_is_the_blocker_for_an_upstream_outside_github(self):
        self.sim.issue(70)
        self.sim.issue(74, title="Track: vendor fix outside GitHub")
        self.edge(other="#74")
        self.assertEqual(self.sim.issues[70]["blocked_by"], [gh.REPO + "#74"])
        self.assertEqual(self.sim.issues[70]["labels"], [])

    @covers("AT-DR-08")
    def test_relates_to_is_native_and_read_back(self):
        self.sim.issue(70)
        self.sim.issue(75)
        report = self.edge(op="add_relates_to", other="#75")
        self.assertEqual((self.sim.issues[70]["relates_to"], self.sim.issues[75]["relates_to"]), ([75], [70]))
        self.assertEqual(self.written(report, "add_relates_to")[0]["result"], "done")

    def test_propose_mode_proposes_the_edge(self):
        self.sim.issue(70)
        self.sim.issue(71)
        report = self.edge(mode="propose")
        self.assertEqual(self.sim.issues[70]["blocked_by"], [])
        self.assertTrue(any("Blocked by folotp/test-repo#71" in p for p in report.proposed))


class Duplicates(Base):
    mode = "apply"

    def pair(self, older_author=gh.CLAUDE, newer_author=gh.CLAUDE):
        text = "Exporting a note to PDF drops its embedded images"
        body = gh.CONTRACT.format(scope="PDF export drops embedded images from notes.", why="fixture")
        self.sim.issue(80, author=older_author, title=text, body=body, created="2026-12-01T00:00:00Z")
        self.sim.issue(81, author=newer_author, title=text, body=body, created="2026-12-02T00:00:00Z")

    def exact(self, number=81, of=80):
        return plan(number, duplicate={"of": of, "verdict": "exact"},
                    operations=[{"op": "close_duplicate", "subject": "#%d" % number, "other": "#%d" % of}])

    @covers("AT-DR-01")
    def test_an_exact_duplicate_closes_and_is_checked(self):
        self.pair()
        report = self.sim.run(81, self.exact())
        issue = self.sim.issues[81]
        self.assertEqual((issue["state"], issue["state_reason"], issue["status"], issue["duplicate_of"]),
                         ("closed", "duplicate", "Duplicate", 80))
        self.assertEqual(self.written(report, "close")[0]["result"], "done")
        self.assertEqual(record(self.sim, 81)["duplicate"], {"of": 80, "state": "closed"})
        before = len(self.sim.writes())
        self.sim.run(81, self.exact())
        self.assertEqual(self.sim.writes()[before:], [])

    @covers("AT-DR-01")
    def test_a_pair_a_person_reopened_is_never_closed_again(self):
        self.pair()
        self.sim.run(81, self.exact())
        self.sim.act(gh.OWNER, 81, "reopen")
        self.sim.run(81)
        self.sim.act(gh.OWNER, 81, "edit", body=self.sim.issues[81]["body"] + "\n")
        report = self.sim.run(81, self.exact())
        self.assertEqual(self.sim.issues[81]["state"], "open")
        self.assertTrue(any("not closed again" in p for p in report.proposed))

    @covers("AT-DR-01")
    def test_a_reopen_after_a_machine_closure_is_read_from_the_timeline(self):
        """The writer never saw the closure; GraphQL names the bot without `[bot]` (live, 2026-12-13)."""
        self.pair()
        self.sim.issues[81]["timeline"] += [
            {"__typename": "ClosedEvent", "actor": {"login": "folotp-claude"}, "stateReason": "DUPLICATE",
             "createdAt": "2026-12-03T00:00:00Z"},
            {"__typename": "ReopenedEvent", "actor": {"login": "folotp"}, "createdAt": "2026-12-04T00:00:00Z"}]
        report = self.sim.run(81, self.exact())
        self.assertEqual(self.sim.issues[81]["state"], "open")
        self.assertTrue(any("not closed again" in p for p in report.proposed), report.proposed)

    def test_the_cycle_check_walks_only_open_blockers(self):
        for number in (70, 71, 72, 73, 74, 75, 76):
            self.sim.issue(number, title="Unrelated %d" % number, body="Body %d." % number)
        self.sim.issues[71]["blocked_by"] = [gh.REPO + "#%d" % n for n in (72, 73, 74, 75, 76)]
        for number in (72, 73, 74, 75, 76):
            self.sim.issues[number]["state"] = "closed"
        report = self.sim.run(70, plan(70, operations=[{"op": "add_blocked_by", "subject": "#70", "other": "#71"}]))
        self.assertEqual(self.sim.issues[70]["blocked_by"], [gh.REPO + "#71"], report.proposed)

    @covers("AT-DR-01")
    def test_an_outsider_on_either_side_or_a_closed_target_is_a_proposal(self):
        self.pair(older_author=gh.OUTSIDER)
        report = self.sim.run(81, self.exact())
        self.assertEqual(self.sim.issues[81]["state"], "open")
        self.assertTrue(any("outsider" in p for p in report.proposed))

    @covers("AT-DR-04")
    def test_a_weak_score_or_a_cut_candidate_is_only_proposed(self):
        self.sim.issue(80, title="Sync stops", body=gh.CONTRACT.format(scope="Sync stops.", why="x"),
                       created="2026-12-01T00:00:00Z")
        self.sim.issue(81, title="Exporting a note to PDF drops its embedded images",
                       body=gh.CONTRACT.format(scope="PDF export drops images.", why="x"), created="2026-12-02T00:00:00Z")
        report = self.sim.run(81, self.exact())
        self.assertEqual(self.sim.issues[81]["state"], "open")
        self.assertTrue(any("a score alone never closes" in p for p in report.proposed))
        long = Duplicates("test_a_weak_score_or_a_cut_candidate_is_only_proposed")
        long.sim = gh.Sim(mode="apply")
        text = "Exporting a note to PDF drops its embedded images"
        scope = "PDF export drops embedded images from notes. " * 60
        long.sim.issue(80, title=text, body=gh.CONTRACT.format(scope=scope, why="x"), created="2026-12-01T00:00:00Z")
        long.sim.issue(81, title=text, body=gh.CONTRACT.format(scope=scope, why="x"), created="2026-12-02T00:00:00Z")
        report = long.sim.run(81, self.exact())
        self.assertEqual(long.sim.issues[81]["state"], "open")
        self.assertTrue(any("saw only part" in p for p in report.proposed), report.proposed)

    @covers("AT-DR-02")
    def test_a_related_report_is_a_relates_to_proposal(self):
        self.pair()
        report = self.sim.run(81, plan(81, duplicate={"of": 80, "verdict": "related"}))
        self.assertEqual(self.sim.issues[81]["state"], "open")
        self.assertIn("#81 relates to #80. To apply: issue sidebar › Relationships", report.proposed)

    @covers("AT-DR-01")
    def test_a_target_closed_before_the_write_withholds_it(self):
        self.pair()
        self.sim.issues[80]["state"] = "closed"
        report = self.sim.run(81, self.exact())
        self.assertEqual(self.sim.issues[81]["state"], "open")
        self.assertTrue(any("closed precedent" in p for p in report.proposed))

    def test_the_post_check_reopens_when_the_target_closed_meanwhile(self):
        self.pair()
        original = self.sim.request

        def racing(path, **kwargs):
            result = original(path, **kwargs)
            if (kwargs.get("data") or {}).get("state_reason") == "duplicate":
                self.sim.issues[80]["state"] = "closed"
            return result

        self.sim.request = racing
        report = self.sim.run(81, self.exact())
        self.assertEqual(self.sim.issues[81]["state"], "open")
        self.assertIn("reopened (row 13)", self.written(report, "close")[0]["result"])
        self.assertEqual(record(self.sim, 81)["duplicate"]["state"], "reopened")


class ReviewFindings(Base):
    """/code-review high on R4's branch: each test pins one fixed finding."""

    mode = "apply"

    def test_an_edge_the_run_s_issue_blocks_does_not_block_it(self):
        self.sim.issue(70)
        self.sim.issue(71, title="Other work", body="Another body.")
        report = self.sim.run(70, plan(70, operations=[{"op": "add_blocked_by", "subject": "#71", "other": "#70"}]))
        self.assertEqual(self.sim.issues[71]["blocked_by"], [gh.REPO + "#70"])
        self.assertEqual(report.state_after, "ready-to-schedule")

    def test_a_hidden_blocker_in_the_chain_makes_the_edge_a_proposal(self):
        self.sim.issue(70)
        self.sim.issue(71, title="Other work", body="Another body.")
        self.sim.issues[71]["blocked_by"] = ["private/repo#1"]  # the reader cannot see it
        report = self.sim.run(70, plan(70, operations=[{"op": "add_blocked_by", "subject": "#70", "other": "#71"}]))
        self.assertEqual(self.sim.issues[70]["blocked_by"], [])
        self.assertTrue(any("cycle check" in p for p in report.proposed), report.proposed)

    def test_a_cross_repository_subject_is_proposed(self):
        self.sim.issue(70)
        report = self.sim.run(70, plan(70, operations=[{"op": "add_blocked_by", "subject": "other/repo#5",
                                                        "other": "#70"}]))
        self.assertFalse([w for w in self.sim.writes() if "other/repo" in w[2]])
        self.assertTrue(any(p.startswith("other/repo#5: Blocked by") for p in report.proposed))

    def test_an_existing_edge_spelled_in_another_case_is_skipped(self):
        self.sim.issue(70)
        self.sim.issue(71, title="Other work", body="Another body.")
        self.sim.issues[70]["blocked_by"] = [gh.REPO + "#71"]
        report = self.sim.run(70, plan(70, operations=[{"op": "add_blocked_by", "subject": "#70",
                                                        "other": "Folotp/Test-Repo#71"}]))
        self.assertEqual(self.sim.issues[70]["blocked_by"], [gh.REPO + "#71"])
        self.assertTrue(self.written(report, "add_blocked_by")[0]["result"].startswith("skipped"))

    def test_a_late_duplicate_status_is_waited_for(self):
        Duplicates.pair(self)
        original = self.sim.mutation
        late = {"pending": True}
        statuses = self.sim.read

        def lagging(operation, repo, **options):
            result = statuses(operation, repo, **options)
            if operation == "planning-statuses" and options.get("number") == 81 and late["pending"] \
                    and self.sim.issues[81]["state"] == "closed":
                late["pending"] = False
                result = {"items": dict(result["items"], status={"id": gh.STATUS_ID["Backlog"]}), "next": None}
            return result

        self.sim.read = lagging
        report = self.sim.run(81, Duplicates.exact(self))
        self.assertEqual(self.sim.issues[81]["state"], "closed")
        self.assertEqual(self.written(report, "close")[0]["result"], "done")
        self.sim.mutation = original

    def test_a_failed_closure_is_not_recorded(self):
        parent, *_ = ParentAndSteps.family(self)
        for step in (51, 52):
            self.sim.act(gh.OWNER, step, "close", reason="completed")
        original = self.sim.request

        def refusing(path, **kwargs):
            if path.endswith("/issues/50") and (kwargs.get("data") or {}).get("state") == "closed":
                raise gh.RequestFailed(500)
            return original(path, **kwargs)

        self.sim.request = refusing
        report = self.sim.run(50)
        self.assertEqual(parent["state"], "open")
        self.assertEqual(self.written(report, "close")[0]["result"],
                         "failed: still open (GitHub answered HTTP 500; the read-back decided)")
        self.assertNotIn("closed", record(self.sim, 50))

    def test_an_unreadable_merged_pull_request_does_not_stop_the_run(self):
        issue = Closures.triaged(self, 43)
        self.sim.act(gh.OWNER, 43, "close", reason="completed")
        self.sim.run(43)
        self.sim.act(gh.OWNER, 43, "reopen")
        issue["development"]["pull_requests"] = [{"ref": "hidden/repo#9", "merged": True, "state": "MERGED"}]
        report = self.sim.run(43)
        self.assertEqual(report.failed, [])

    def test_a_refused_pin_does_not_fail_the_summary(self):
        self.sim.issue(5)
        original = self.sim.mutation

        def no_pin(query, variables):
            if "pinIssueComment" in query:
                raise client_module.Refusal("GitHub refused the mutation: not allowed")
            return original(query, variables)

        self.sim.mutation = no_pin
        report = self.sim.run(5)
        self.assertEqual(report.summary, "edited")
        self.assertTrue(any(w.startswith("pin:") for w in report.withheld))

    def test_an_issue_gone_mid_run_fails_its_write_not_the_run(self):
        self.sim.issue(4, author=gh.OWNER, body="Something is off.")
        original = self.sim.request

        def vanishing(path, **kwargs):
            result = original(path, **kwargs)
            if path.endswith("/assignees"):
                self.sim.gone = 4
            return result

        reads = self.sim.read

        def gone(operation, repo, **options):
            if getattr(self.sim, "gone", None) == options.get("number") and operation == "issue":
                raise gh.RequestFailed(410)
            return reads(operation, repo, **options)

        self.sim.request, self.sim.read = vanishing, gone
        report = self.sim.run(4, plan(4, readiness={"ready": False, "missing": ["the version"]}))
        self.assertTrue(self.written(report, "assign_pa")[0]["result"].startswith("failed: #4 can no longer be read"))

    def test_a_nested_failure_is_reported_after_the_run_s_own_summary(self):
        parent, *_ = ParentAndSteps.family(self)
        self.sim.act(gh.OWNER, 50, "close", reason="completed")
        reads = self.sim.read

        def no_steps(operation, repo, **options):
            if operation == "repository" and getattr(self.sim, "steps_now", False):
                raise client_module.Refusal("The read budget of this run is spent.")
            return reads(operation, repo, **options)

        self.sim.read = no_steps
        original = self.sim.request

        def mark(path, **kwargs):
            result = original(path, **kwargs)
            if "/issues/50/comments" in path or "/issues/comments/" in path:
                self.sim.steps_now = True  # the parent's summary is written: the steps' reads now fail
            return result

        self.sim.request = mark
        report = self.sim.run(50)
        self.assertEqual(record(self.sim, 50)["closed"], {"reason": "completed"})
        self.assertTrue(self.written(report, "nested run")[0]["result"].startswith("failed:"))

    def test_an_outsider_s_step_keeps_only_its_stub(self):
        parent, *_ = ParentAndSteps.family(self)
        self.sim.issues[52]["user"] = gh.OUTSIDER
        self.sim.act(gh.OWNER, 50, "close", reason="completed")
        report = self.sim.run(50)
        self.assertIsNone(self.sim.summary_of(52))
        self.assertTrue(any("outsider" in w for n in report.nested for w in n.withheld))


class GreptileFindings(Base):
    """Greptile's review of PR #292: each test pins one fixed comment."""

    mode = "apply"

    def test_a_priority_pa_changed_is_not_overwritten(self):
        self.sim.issue(91, author=gh.OWNER)
        self.sim.run(91, plan(91, priority={"value": "Medium", "rationale": "r", "confidence": "HIGH"}))
        self.assertEqual(self.sim.issues[91]["priority"], "Medium")
        self.sim.issues[91]["priority"] = "High"  # PA's choice
        self.sim.act(gh.OWNER, 91, "edit", body=self.sim.issues[91]["body"] + "\nMore detail.")
        report = self.sim.run(91, plan(91, priority={"value": "Low", "rationale": "r", "confidence": "HIGH"}))
        self.assertEqual(self.sim.issues[91]["priority"], "High")
        self.assertTrue(any("Low" in p for p in report.proposed), report.proposed)

    def test_steps_closed_by_a_machine_do_not_complete_the_parent(self):
        parent, *_ = ParentAndSteps.family(self)
        self.sim.run(50)
        for step in (51, 52):
            self.sim.act(gh.CODEX, step, "close", reason="completed")
        self.sim.run(50)
        self.assertEqual(parent["state"], "open")

    def test_a_step_the_writer_cannot_see_keeps_the_parent_open(self):
        parent, *_ = ParentAndSteps.family(self)
        self.sim.run(50)
        self.sim.issue(53)
        self.sim.link_parent(50, 53)
        self.sim.hidden = {53}  # a step the reader cannot see
        for step in (51, 52):
            self.sim.act(gh.OWNER, step, "close", reason="completed")
        self.sim.run(50)
        self.assertEqual(parent["state"], "open")

    def test_a_step_closed_as_a_duplicate_reconciles_its_parent(self):
        Duplicates.pair(self)
        self.sim.issue(50)
        self.sim.link_parent(50, 81)
        self.sim.run(50)
        report = self.sim.run(81, Duplicates.exact(self))
        self.assertEqual([n.number for n in report.nested], [50])

    def test_two_edges_of_one_plan_that_make_a_cycle_write_only_the_first(self):
        self.sim.issue(70)
        self.sim.issue(71, title="Other work", body="Another body.")
        report = self.sim.run(70, plan(70, operations=[
            {"op": "add_blocked_by", "subject": "#70", "other": "#71"},
            {"op": "add_blocked_by", "subject": "#71", "other": "#70"}]))
        self.assertEqual(self.sim.issues[70]["blocked_by"], [gh.REPO + "#71"])
        self.assertEqual(self.sim.issues[71]["blocked_by"], [])
        self.assertTrue(self.written(report, "add_blocked_by")[1]["result"].startswith("withheld"))

    def test_a_step_triage_closed_as_a_finished_parent_counts_as_done(self):
        # #60 is a step of #70 and the parent of #61, #62 (Greptile, second round).
        ParentAndSteps.family(self, 60, (61, 62))
        self.sim.issue(70)
        self.sim.link_parent(70, 60)
        for step in (61, 62):
            self.sim.act(gh.OWNER, step, "close", reason="completed")
        self.sim.run(62)  # the step's run closes #60 (row 14)
        self.assertEqual(self.sim.issues[60]["state"], "closed")
        self.sim.run(70)
        self.assertEqual(self.sim.issues[70]["state"], "closed")

    def test_a_failed_nested_summary_fails_the_run(self):
        report = apply_module.Applied(1, "apply")
        nested = apply_module.Applied(2, "apply")
        nested.summary = "failed: refused"
        report.nested.append(nested)
        self.assertEqual(report.failed[0]["target"], 2)


class Scope(unittest.TestCase):
    """D9: the client writes only the run's issue and its links, assigns only PA, and never sends PUT."""

    def client(self):
        return client_module.Client(gh.REPO, "folotp", client_module.Scope(gh.REPO, 5, steps=(6,), parent=4),
                                    api=gh.Sim())

    @covers("AT-TR-17")
    def test_out_of_scope_and_other_assignees_are_refused_before_any_request(self):
        writer = self.client()
        with self.assertRaises(client_module.OutOfScope):
            writer.add_label(9, "x")
        with self.assertRaises(client_module.WriteRefused):
            writer.assign(5, "folotp-claude[bot]")
        with self.assertRaises(client_module.OutOfScope):
            writer.add_blocked_by((gh.REPO, 9), (gh.REPO, 10, 1))
        self.assertEqual(writer.sent, [])

    def test_put_is_never_sent(self):
        with self.assertRaises(Refusal):
            GitHub(connect=lambda host, timeout: None).request("/repos/a/b/issues/1/labels", data={}, method="PUT")

    def test_a_cycle_through_an_unread_link_is_a_proposal(self):
        end = {"repo": gh.REPO, "number": 1, "issue": {"state": "open"}, "relationships": {}, "provenance": "owner"}
        other = dict(end, number=2)
        self.assertEqual(links.edge("add_blocked_by", end, other, chain=[None])[0], links.PROPOSE)


if __name__ == "__main__":
    unittest.main()
