"""R5 work protocol tests. Use GitHub reply shapes and no network."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

import triage_github as gh
from triage_ids import covers

from github_http import Refusal, RequestFailed
from issue_triage import autonomy, config, work
from issue_triage.client import Scope, WorkClient


class CommandRegistrationTests(unittest.TestCase):
    def test_take_and_migrate_are_registered(self):
        command = Path(__file__).resolve().parents[1] / "harness" / "issue-triage"
        for name, option in (("take", "--reopen"), ("migrate", "--mapping")):
            with self.subTest(name):
                result = subprocess.run([sys.executable, str(command), name, "--help"], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(option, result.stdout)


class AutonomyTests(unittest.TestCase):
    @covers("AT-AU-01", "AT-AU-02", "AT-AU-04", "AT-AU-07")
    def test_pause_is_read_each_time_and_failures_stop(self):
        reader = Mock()
        reader.read.side_effect = [
            {"items": {"name": "TRIAGE_AUTONOMY", "value": "low"}},
            {"items": {"name": "TRIAGE_AUTONOMY", "value": "high"}},
            RequestFailed(403),
        ]
        self.assertEqual(autonomy.level(reader, gh.REPO, {"autonomy": "medium"}), "low")
        self.assertEqual(autonomy.level(reader, gh.REPO, {"autonomy": "medium"}), "medium")
        with self.assertRaises(Refusal):
            autonomy.level(reader, gh.REPO, {"autonomy": "medium"})
        reader.read.return_value = {"items": {"name": "TRIAGE_AUTONOMY", "value": None, "set": False}}
        reader.read.side_effect = None
        self.assertEqual(autonomy.level(reader, gh.REPO, {}), "off")

    @covers("AT-AU-03", "AT-AU-06")
    def test_current_risk_needs_the_owners_latest_matching_event(self):
        value = {"field": "Risk", "type": "IssueFieldSingleSelectValue", "value": "Medium"}
        owner = {"__typename": "IssueFieldAddedEvent", "issueField": {"name": "Risk"},
                 "actor": {"login": gh.OWNER["login"]}, "options": [{"name": "Medium"}]}
        machine = dict(owner, actor={"login": gh.CLAUDE["login"]})
        self.assertEqual(autonomy.attributed_risk([value], [owner], gh.OWNER["login"]), "medium")
        for events in ([], [machine, owner], [dict(owner, options=[]), owner]):
            self.assertIsNone(autonomy.attributed_risk([value], events, gh.OWNER["login"]))
        self.assertFalse(autonomy.allows("low", "medium"))
        self.assertTrue(autonomy.allows("medium", "medium"))
        self.assertFalse(autonomy.allows("high", None))

class AtomicBranchTests(unittest.TestCase):
    @covers("AT-CD-01")
    def test_graphql_null_link_is_a_loss_and_never_succeeds_on_readback(self):
        api = Mock()
        fixtures = Path(__file__).parent / "fixtures" / "issue_triage" / "create_linked_branch"
        api.request.side_effect = [
            (json.loads((fixtures / ("v27-%s.json" % case)).read_text()), {}) for case in ("lost", "won")
        ]
        client = WorkClient(gh.REPO, gh.OWNER["login"], Scope(gh.REPO, 102), api=api)
        with self.assertRaisesRegex(Refusal, "claim"):
            client.create_linked_branch(102, "I_102", "R_test", "a" * 40, "issue-102")
        client.create_linked_branch(102, "I_102", "R_test", "a" * 40, "issue-102")
        self.assertEqual(api.request.call_count, 2)


class WorkFixture(unittest.TestCase):
    """Issue #42 in a simulated test-repo, and work runs on it with a clock relative to the simulation."""

    # A later command: an earlier run that was interrupted has stopped, and its lease has passed (#317).
    STALE = int(work.LEASE.total_seconds()) + 1
    AFTER = STALE  # where `run_work`'s clock starts by default

    def setUp(self):
        self.sim = gh.Sim()
        self.runs, self.pauses = [], []
        self.sim.issue(42, type_name="Task")

    def run_work(self, identity=gh.CLAUDE, client_name="claude", after=None):
        """A run whose clock reads `after` seconds past the simulation's newest stamp.

        By default (`AFTER`) the run starts after every earlier run's lease. A competitor running at the
        same time as another run passes `after=0`.
        """
        after = self.AFTER if after is None else after
        run = work.Work(self.sim, lambda scope: WorkClient(gh.REPO, gh.OWNER["login"], scope, api=self.sim),
                        gh.REPO, self.sim.config, identity["login"], client_name,
                        clock=lambda: self.sim.instant(after), sleep=self.pauses.append)
        self.runs.append(run)
        return run

    def assert_only_recovery_writes(self, before, number, timeline):
        """Since `before`, only a recovery's writes (#317): its intent commit and ref, and the summary fence.

        GraphQL writes are not told apart in the log, so the unchanged timeline shows no status write was sent.
        """
        extra = [w for w in self.sim.writes()[len(before):]
                 if not w[2].endswith("/git/commits") and w[2] != "/graphql" and "/issues/comments/" not in w[2]]
        self.assertEqual(extra, [])
        self.assertEqual(self.sim.issues[number]["timeline"], timeline)

    def schedule(self, deliverable=None, **plan_fields):
        from test_issue_triage_apply import plan
        issue = self.sim.issues[42]
        if deliverable:
            issue["body"] = issue["body"].replace("## Deliverable\nimplementation", "## Deliverable\n" + deliverable)
            plan_fields["deliverable"] = deliverable
        self.sim.run(42, plan(42, **plan_fields))
        self.sim.act(gh.OWNER, 42, "status", to="Todo")
        self.sim.run(42)

    def set_risk(self, risk, actor=gh.OWNER):
        self.sim.issues[42]["risk"] = risk.title()
        self.sim.issues[42]["timeline"].append({
            "__typename": "IssueFieldAddedEvent", "actor": {"login": actor["login"]}, "createdAt": self.sim.now(),
            "issueField": {"name": "Risk"}, "options": [{"name": risk.title()}],
        })


class Commands(WorkFixture):
    @covers("AT-AU-01", "AT-AU-03", "AT-AU-04")
    def test_autonomy_stop_and_risk_are_checked_before_branch_write(self):
        self.schedule()
        self.set_risk("high")
        before = len(self.sim.writes())
        with self.assertRaisesRegex(Refusal, "autonomy off"):
            self.run_work().claim(42)
        self.sim.config["autonomy"] = "high"
        self.sim.variable = "low"
        with self.assertRaisesRegex(Refusal, "autonomy low"):
            self.run_work().claim(42)
        self.assertEqual(self.sim.writes()[before:], [])
        self.sim.variable = "high"
        self.assertEqual(self.run_work().claim(42)[0], "issue-42")
        self.assertEqual(self.sim.issues[42]["status"], "In progress")

    @covers("AT-CD-08", "AT-CD-11", "AT-SM-30")
    def test_directive_reopens_parent_creates_steps_and_claims_the_first(self):
        from test_issue_triage_apply import record
        self.schedule(split=[
            {"title": "Implement", "scope": "The change.", "deliverable": "implementation",
             "acceptance_criteria": ["Runs."]},
            {"title": "Verify", "scope": "Observe runtime.", "deliverable": "verification",
             "acceptance_criteria": ["Passes."]},
        ])
        self.sim.act(gh.OWNER, 42, "close", reason="not_planned")
        writes = len(self.sim.writes())
        with self.assertRaisesRegex(Refusal, "ask PA in the chat whether to reopen it"):
            self.run_work().take(42)
        self.assertEqual((len(self.sim.writes()), self.sim.issues[42]["state"]), (writes, "closed"))
        brief = self.run_work().take(42, reopen=True)
        parent, first, second = (self.sim.issues[n] for n in (42, 43, 44))
        self.assertEqual((parent["state"], parent["status"]), ("open", "Todo"))
        self.assertEqual(parent["sub_issues"], [43, 44])
        self.assertEqual((first["status"], second["status"]), ("In progress", "Todo"))
        self.assertEqual(second["blocked_by"], [gh.REPO + "#43"])
        self.assertEqual(record(self.sim, 43)["scheduling"]["parent"], 42)
        self.assertEqual(record(self.sim, 44)["state"], "blocked")
        self.assertIn("issue-43", brief)
        self.assertLessEqual(len(brief.splitlines()), 40)

    @covers("AT-CD-08")
    def test_a_second_directive_duplicates_nothing(self):
        self.schedule(split=[
            {"title": title, "scope": "The change.", "deliverable": "implementation", "acceptance_criteria": ["Runs."]}
            for title in ("First", "Second")])
        self.run_work().take(42)
        numbers, links = sorted(self.sim.issues), list(self.sim.issues[42]["sub_issues"])
        branches = self.sim.issues[43]["development"]["linked_branches"][:]
        with self.assertRaisesRegex(Refusal, "active claim"):
            self.run_work().take(42)
        self.assertEqual((sorted(self.sim.issues), self.sim.issues[42]["sub_issues"]), (numbers, links))
        self.assertEqual(self.sim.issues[43]["development"]["linked_branches"], branches)
        self.assertEqual(self.sim.issues[44]["status"], "Todo")

    @covers("AT-AU-08")
    def test_a_directive_works_at_every_level_but_not_on_an_outsiders_issue(self):
        for level, risk in (("off", "high"), ("low", "high"), ("high", "low")):
            with self.subTest(level=level):
                self.sim = gh.Sim()
                self.sim.issue(42, type_name="Task")
                self.schedule()
                self.set_risk(risk)
                self.sim.config["autonomy"] = self.sim.variable = level
                self.assertIn("issue-42", self.run_work().take(42))
                self.sim.issue(50, author=gh.OUTSIDER, type_name="Task")
                with self.assertRaisesRegex(Refusal, "outsider"):
                    self.run_work().take(50)

    @covers("AT-CD-05", "AT-CD-13", "AT-SM-73")
    def test_release_preserves_branch_and_next_claim_uses_the_next_ref(self):
        self.schedule()
        self.run_work().take(42)
        with self.assertRaisesRegex(Refusal, "active claim"):
            self.run_work().take(42)
        self.run_work().release(42)
        self.sim.config["autonomy"] = "low"
        self.set_risk("low")
        self.assertEqual(self.run_work().claim(42)[0], "issue-42-2")
        self.assertEqual([b["name"] for b in self.sim.issues[42]["development"]["linked_branches"]],
                         ["issue-42", "issue-42-2"])

    @covers("AT-CD-13")
    def test_directive_reports_an_open_blocker_without_writes(self):
        self.schedule()
        self.sim.issue(43, type_name="Task")
        self.sim.issues[42]["blocked_by"] = [gh.REPO + "#43"]
        before = len(self.sim.writes())
        with self.assertRaisesRegex(Refusal, "open blocker.*Stop, wait"):
            self.run_work().take(42)
        self.assertEqual(self.sim.writes()[before:], [])

    @covers("AT-SM-31")
    def test_claim_refuses_work_that_belongs_to_steps(self):
        self.schedule(split=[{"title": "Task", "scope": "Scope", "deliverable": "implementation",
                              "acceptance_criteria": ["Criterion"]}])
        with self.assertRaisesRegex(Refusal, "split or take"):
            self.run_work().claim(42)

    @covers("AT-CD-14", "AT-CL-08")
    def test_outsider_and_unmapped_issues_cannot_be_taken(self):
        for author, kind, why in ((gh.OUTSIDER, "Task", "outsider"), (gh.OWNER, "Other", "managed type")):
            with self.subTest(kind=kind):
                self.sim.issue(42, author=author, type_name=kind)
                with self.assertRaisesRegex(Refusal, why):
                    self.run_work().take(42)
        self.sim.config["types"] = dict(self.sim.config["types"], Other="unmanaged")
        with self.assertRaisesRegex(Refusal, "managed type"):
            self.run_work().take(42)

    @covers("AT-SM-28", "AT-SM-34")
    def test_design_evidence_has_to_be_the_claimants_comment(self):
        self.schedule("design")
        self.run_work().take(42)
        for author in (gh.OUTSIDER, gh.CLAUDE):
            comment = self.sim.add_comment(42, author, "Design proposal")
            url = "https://github.com/%s/issues/42#issuecomment-%d" % (gh.REPO, comment["id"])
            if author == gh.OUTSIDER:
                with self.assertRaisesRegex(Refusal, "comment by the claimant"):
                    self.run_work().request_review(42, url)
            else:
                self.run_work().request_review(42, url)
        self.assertEqual(self.sim.issues[42]["status"], "In review")
        self.assertEqual(self.sim.issues[42]["assignees"], [{"login": gh.OWNER["login"]}])

    def test_work_summaries_retain_priority_and_owner_confirmed_risk(self):
        self.schedule()
        self.sim.issues[42]["priority"] = "High"
        self.set_risk("medium")
        self.run_work().take(42)
        body = self.sim.summary_of(42)
        self.assertIn("| Task | High | Medium |", body)

    def test_ask_cannot_overwrite_a_release_after_its_initial_read(self):
        from test_issue_triage_apply import record

        self.schedule()
        self.run_work().take(42)
        question = self.run_work()
        load = question.open_work

        def release_during_ask(number):
            loaded = load(number)
            self.run_work().release(number)
            return loaded

        question.open_work = release_during_ask
        with self.assertRaisesRegex(Refusal, "summary or status changed"):
            question.request_pa(42, "Can we proceed?")
        self.assertEqual(record(self.sim, 42)["released"], ["issue-42"])
        self.assertNotIn("claim", record(self.sim, 42))

    def test_ask_and_release_contend_for_the_same_generation(self):
        self.schedule()
        self.run_work().take(42)
        question = self.run_work()
        reserve = question.reserve_operation

        def release_during_ask(number, operation, **options):
            reserve(number, operation, **options)
            with self.assertRaisesRegex(Refusal, "active transition"):
                self.run_work(after=0).release(number)

        question.reserve_operation = release_during_ask
        question.request_pa(42, "Can we proceed?")
        from test_issue_triage_apply import record
        current = record(self.sim, 42)
        self.assertEqual(current["claim_transition"], 1)
        self.assertEqual(current["claim"]["branch"], "issue-42")
        self.assertEqual(current["request"]["reason"], "question")

    def test_failed_question_sidebar_read_leaves_no_reservation(self):
        self.schedule()
        self.run_work().take(42)
        asking = self.run_work()
        before = dict(self.sim.refs)
        asking.sidebar = Mock(side_effect=Refusal("sidebar temporarily unreadable"))
        with self.assertRaisesRegex(Refusal, "sidebar temporarily unreadable"):
            asking.request_pa(42, "Can we proceed?")
        self.assertEqual(before, self.sim.refs)
        self.run_work().request_pa(42, "Can we proceed?")

    def test_interrupted_ask_reuses_its_posted_question(self):
        from test_issue_triage_apply import record

        self.schedule()
        self.run_work().take(42)
        asking = self.run_work()
        write = asking.write

        def fail_assignment(client, number, issue, action, current):
            if action.kind == "assign_pa":
                return "failed: simulated assignment failure"
            return write(client, number, issue, action, current)

        asking.write = fail_assignment
        with self.assertRaisesRegex(Refusal, "simulated assignment failure"):
            asking.request_pa(42, "Can we proceed?")
        marker = "<!-- harness-work-question:%s -->" % record(self.sim, 42)["question_handoff"]["key"]
        self.run_work().request_pa(42, "Can we proceed?")
        self.assertEqual(sum(c["body"].startswith(marker) for c in self.sim.issues[42]["comments"]), 1)
        self.assertNotIn("question_handoff", record(self.sim, 42))

    def test_interrupted_design_review_retains_evidence_and_refreshes_sidebar(self):
        from test_issue_triage_apply import record

        self.schedule("design")
        self.run_work().take(42)
        self.set_risk("medium")
        self.sim.issues[42]["priority"] = "High"
        comment = self.sim.add_comment(42, gh.CLAUDE, "Design proposal")
        url = "https://github.com/%s/issues/42#issuecomment-%d" % (gh.REPO, comment["id"])
        reviewing = self.run_work()
        original = reviewing.write

        def fail_assignment(client, number, issue, action, current):
            if action.kind == "assign_pa":
                self.set_risk("high")
                self.sim.issues[42]["priority"] = "Low"
                return "failed: simulated assignment failure"
            return original(client, number, issue, action, current)

        reviewing.write = fail_assignment
        with self.assertRaisesRegex(Refusal, "simulated assignment failure"):
            reviewing.request_review(42, url)
        pending = record(self.sim, 42)
        self.assertEqual(pending["design_artifact"], url)
        self.assertTrue(pending["review"]["pending"])
        self.run_work().request_review(42, url)
        self.assertNotIn("pending", record(self.sim, 42)["review"])
        self.assertIn("| Task | Low | High |", self.sim.summary_of(42))
        self.assertEqual(self.sim.issues[42]["assignees"], [{"login": gh.OWNER["login"]}])

    def test_review_retry_honors_owner_rework(self):
        from test_issue_triage_apply import record

        self.schedule("design")
        self.run_work().take(42)
        comment = self.sim.add_comment(42, gh.CLAUDE, "Design proposal")
        url = "https://github.com/%s/issues/42#issuecomment-%d" % (gh.REPO, comment["id"])
        reviewing = self.run_work()
        reviewing.save_review = Mock(side_effect=Refusal("transient finalization failure"))
        with self.assertRaisesRegex(Refusal, "transient finalization failure"):
            reviewing.request_review(42, url)
        self.sim.act(gh.OWNER, 42, "status", to="In progress")
        with self.assertRaisesRegex(Refusal, "PA returned this review"):
            self.run_work().request_review(42, url)
        self.assertEqual(self.sim.issues[42]["status"], "In progress")
        self.assertNotIn("pending", record(self.sim, 42)["review"])

    def test_review_retry_refuses_in_progress_without_attributed_status_history(self):
        self.schedule("design")
        self.run_work().take(42)
        comment = self.sim.add_comment(42, gh.CLAUDE, "Design proposal")
        url = "https://github.com/%s/issues/42#issuecomment-%d" % (gh.REPO, comment["id"])
        reviewing = self.run_work()
        reviewing.save_review = Mock(side_effect=Refusal("transient finalization failure"))
        with self.assertRaisesRegex(Refusal, "transient finalization failure"):
            reviewing.request_review(42, url)
        self.sim.issues[42]["status"] = "In progress"
        before = self.sim.writes()
        with self.assertRaisesRegex(Refusal, "may be PA's rework"):
            self.run_work().request_review(42, url)
        self.assertEqual(self.sim.writes(), before)

    def test_ask_retry_leaves_an_unattributed_todo_pending(self):
        from test_issue_triage_apply import plan, record

        self.sim.run(42, plan(42))
        asking = self.run_work()
        asking.set_status = Mock(side_effect=Refusal("interrupted before restoring Backlog"))
        with self.assertRaisesRegex(Refusal, "interrupted before restoring Backlog"):
            asking.request_pa(42, "Can we proceed?")
        issue = self.sim.issues[42]
        issue["timeline"] = [event for event in issue["timeline"] if not event.get("wasAutomated")]
        with self.assertRaisesRegex(Refusal, "move to Todo cannot be attributed"):
            self.run_work().request_pa(42, "Can we proceed?")
        self.assertEqual(issue["status"], "Todo")
        self.assertIn("question_handoff", record(self.sim, 42))

    def test_assignment_recovery_reads_older_pages_until_it_finds_pa(self):
        self.schedule()
        self.run_work().take(42)
        run = self.run_work()
        loaded = run.open_work(42)
        self.sim.assign(42, gh.CLAUDE, gh.OWNER["login"])
        read = self.sim.read

        def later_page(operation, repo, **options):
            if operation == "issue-timeline" and "cursor" not in options:
                return {"items": [{"__typename": "LabeledEvent", "createdAt": "2026-12-14T00:00:00Z"}],
                        "next": "assignment-page"}
            return read(operation, repo, **options)

        self.sim.read = later_page
        event = run.recover_assignment(loaded, {"by": gh.CLAUDE["login"], "after": "2026-12-13T00:00:00Z"})
        self.assertEqual(event["__typename"], "AssignedEvent")
        self.assertTrue(loaded[4]["pa_assigned_by_writer"])

    def test_assignment_recovery_refuses_to_settle_if_history_is_cut(self):
        self.schedule()
        run = self.run_work()
        loaded = run.open_work(42)
        read = self.sim.read

        def incomplete(operation, repo, **options):
            if operation == "issue-timeline":
                return {"items": [{"__typename": "LabeledEvent", "createdAt": "2026-12-14T00:00:00Z"}],
                        "next": str(int(options.get("cursor", 0)) + 1)}
            return read(operation, repo, **options)

        self.sim.read = incomplete
        with self.assertRaisesRegex(Refusal, "assignment history is incomplete"):
            run.recover_assignment(loaded, {"by": gh.CLAUDE["login"], "after": "2026-12-13T00:00:00Z"})

    def test_ask_retry_recovers_assignment_and_restores_backlog(self):
        from test_issue_triage_apply import plan, record

        self.sim.run(42, plan(42))
        asking = self.run_work()
        original = asking.save

        def fail_after_assignment(client, loaded, final, **options):
            if final.pa_assigned:
                raise Refusal("transient finalization failure")
            return original(client, loaded, final, **options)

        asking.save = fail_after_assignment
        with self.assertRaisesRegex(Refusal, "transient finalization failure"):
            asking.request_pa(42, "Can we proceed?")
        self.assertEqual(self.sim.issues[42]["assignees"], [{"login": gh.OWNER["login"]}])
        retry = self.run_work()
        retry.sleep = lambda _: None
        retry.request_pa(42, "Can we proceed?")
        self.assertEqual(self.sim.issues[42]["status"], "Backlog")
        self.assertTrue(record(self.sim, 42)["pa_assigned_by_writer"])

    def test_pr_only_verification_can_pass_after_fix_step_closes(self):
        from test_issue_triage_apply import record

        self.schedule("verification")
        self.run_work().take(42)
        issue = self.sim.issues[42]
        issue["development"]["linked_branches"] = []
        issue["development"]["pull_requests"] = [{"ref": gh.REPO + "#90", "state": "OPEN", "merged": False}]
        self.sim.pulls[90] = {"number": 90, "user": gh.CLAUDE, "draft": True,
                              "base": {"ref": "main", "repo": {"default_branch": "main"}}}
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        self.run_work().complete(42, "fail", [url])
        self.sim.act(gh.OWNER, 43, "close")
        self.run_work().complete(42, "pass", [url])
        current = record(self.sim, 42)
        self.assertEqual([row["result"] for row in current["results"]], ["fail", "pass"])
        self.assertTrue(current["pa_assigned_by_writer"])
        self.assertEqual(issue["assignees"], [{"login": gh.OWNER["login"]}])

    def test_split_checks_parent_again_after_creation_and_linking(self):
        for stop_after_link in (False, True):
            with self.subTest(stop_after_link=stop_after_link):
                self.setUp()
                self.schedule(split=[dict(title="Step", scope="Scope.", deliverable="implementation",
                                          acceptance_criteria=["Done."])])
                run = self.run_work()
                update = run.link_step if stop_after_link else run.live_issue

                def unschedule(*args, **options):
                    result = update(*args, **options)
                    if stop_after_link or args[0] == 43:
                        self.sim.act(gh.OWNER, 42, "status", to="Backlog")
                    return result

                if stop_after_link:
                    run.link_step = unschedule
                else:
                    run.live_issue = unschedule
                with self.assertRaisesRegex(Refusal, "parent is no longer scheduled"):
                    run.split(42)
                self.assertEqual(self.sim.issues[42]["sub_issues"], [43] if stop_after_link else [])
                self.assertEqual(self.sim.issues[43]["status"], "Backlog")

    @covers("AT-CD-08")
    def test_take_waits_until_github_shows_each_new_link(self):
        """Seen live on test-repo#107: the blocked-by link was there, but not yet in the first read after the write."""
        self.schedule(split=[dict(title=title, scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."]) for title in ("First", "Second")])
        run = self.run_work()
        relationships, linked_names, late = run.relationships, run.linked_names, set()

        def lagging(number, repo=None):
            read = relationships(number, repo)
            for edge in ("parent", "blocked_by", "blocking"):
                if number in (43, 44) and read[edge] and (number, edge) not in late:
                    late.add((number, edge))
                    read = {**read, edge: None if edge == "parent" else []}
            return read

        def lagging_names(number):
            names = linked_names(number)
            if names and "branch" not in late:
                late.add("branch")
                return []
            return names

        run.relationships, run.linked_names = lagging, lagging_names
        self.assertIn("Branch: ", run.take(42))
        self.assertEqual({(43, "parent"), (44, "parent"), (44, "blocked_by"), (43, "blocking"), "branch"}, late)
        self.assertEqual([43, 44], self.sim.issues[42]["sub_issues"])
        self.assertTrue(self.pauses)

    def test_a_link_that_never_shows_still_stops_the_run(self):
        self.schedule(split=[dict(title=title, scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."]) for title in ("First", "Second")])
        run = self.run_work()
        relationships = run.relationships
        run.relationships = lambda number, repo=None: {**relationships(number, repo), "blocking": []}
        with self.assertRaisesRegex(Refusal, "relationship between #44 and #43 did not read back"):
            run.split(42)
        self.assertEqual(list(work.apply.STATUS_SETTLE), self.pauses)

    def test_split_rechecks_parent_before_dependency_write(self):
        self.schedule(split=[dict(title=title, scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."]) for title in ("First", "Second")])
        run = self.run_work()
        link_step = run.link_step

        def stop_during_read_back(parent, issue, **options):
            result = link_step(parent, issue, **options)
            if issue["number"] == 44:
                self.sim.act(gh.OWNER, 42, "status", to="Backlog")
            return result

        run.link_step = stop_during_read_back
        with self.assertRaisesRegex(Refusal, "parent is no longer scheduled"):
            run.split(42)
        self.assertEqual(self.sim.issues[44]["blocked_by"], [])
        self.assertEqual(self.sim.issues[44]["status"], "Backlog")

    @covers("AT-SM-34", "AT-SM-56")
    def test_failure_creates_fix_and_redeploy_then_stops_at_two(self):
        from test_issue_triage_apply import record
        self.schedule("verification")
        self.run_work().take(42)
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        before = len(self.sim.writes())
        with self.assertRaisesRegex(Refusal, "evidence URLs"):
            self.run_work().complete(42, "fail", [url + "?changed"])
        self.assertEqual(self.sim.writes()[before:], [])
        self.run_work().complete(42, "fail", [url], redeploy=True)
        self.assertEqual(self.sim.issues[42]["status"], "Todo")
        self.assertEqual(self.sim.issues[42]["blocked_by"], [gh.REPO + "#43", gh.REPO + "#44"])
        self.assertEqual(self.sim.issues[44]["blocked_by"], [gh.REPO + "#43"])
        self.assertIn("## Regression test", self.sim.issues[43]["body"])
        self.assertIn(url, self.sim.issues[43]["body"])
        for child in (43, 44):
            self.sim.act(gh.OWNER, child, "close")
        self.run_work().take(42)
        self.run_work().complete(42, "fail", [url])
        self.assertEqual(len(self.sim.issues), 3)
        self.assertEqual(record(self.sim, 42)["request"]["reason"], "repeated-failure")
        self.assertEqual(self.sim.issues[42]["assignees"], [{"login": gh.OWNER["login"]}])

    @covers("AT-CD-04", "AT-SM-82")
    def test_owner_reset_voids_a_claim_and_staleness_only_assigns(self):
        from datetime import date
        from test_issue_triage_apply import record
        self.schedule()
        self.run_work().take(42)
        current = record(self.sim, 42)
        branch = current["claim"]["branch"]
        current["claim"]["at"] = "2026-12-01T00:00:00Z"
        self.sim.issues[42]["development"]["linked_branches"][0]["committed_at"] = "2026-12-01T00:00:00Z"
        comments = self.sim.issues[42]["comments"]
        comment = next(c for c in comments if c["body"].startswith("<!-- harness-triage:summary"))
        lead, payload = comment["body"].split("```json\n", 1)
        comment["body"] = lead + "```json\n" + json.dumps(current) + "\n```" + payload.split("```", 1)[1]
        run = self.run_work()
        run.today = date(2026, 12, 15)
        run.apply(42)
        self.assertEqual(record(self.sim, 42)["request"]["reason"], "stale-claim")
        self.assertNotIn(branch, record(self.sim, 42).get("released", []))
        self.sim.act(gh.OWNER, 42, "status", to="Todo")
        self.sim.run(42)
        self.assertIn(branch, record(self.sim, 42)["released"])

    @covers("AT-AU-05", "AT-SM-55")
    def test_only_owner_acceptance_survives_before_the_dedicated_acceptor_exists(self):
        from test_issue_triage_apply import record

        for closer, risk, accepted in ((gh.OWNER, "low", True), (gh.CODEX, "low", False),
                                        (gh.CLAUDE, "low", False),
                                        (gh.CODEX, "high", False)):
            with self.subTest(closer=closer["login"], risk=risk):
                self.setUp()
                self.schedule("verification")
                self.run_work().take(42)
                self.run_work().complete(42, "pass", ["https://github.com/%s/actions/runs/123" % gh.REPO])
                self.set_risk(risk)
                self.sim.config["autonomy"] = "medium"
                self.sim.variable = "low"
                self.sim.act(closer, 42, "close")
                self.sim.run(42)
                self.assertEqual("closed" == self.sim.issues[42]["state"], accepted)
                if not accepted:
                    self.assertFalse(record(self.sim, 42).get("acceptance"))

    def use_agent_account(self):
        self.sim.config["machine_identities"] = [*self.sim.config["machine_identities"], gh.AGENT["login"]]
        self.sim.write_actor = gh.AGENT

    @covers("AT-AU-05")
    def test_agent_account_cannot_accept_verification_from_its_other_clients(self):
        from test_issue_triage_apply import record

        self.use_agent_account()
        self.schedule("verification")
        self.set_risk("low")
        self.sim.config["autonomy"] = "low"
        self.run_work(gh.AGENT, "claude").claim(42)
        self.run_work(gh.AGENT, "codex").complete(42, "pass", ["https://github.com/%s/actions/runs/123" % gh.REPO])
        current = record(self.sim, 42)
        self.assertEqual(current["claim"]["client"], "claude")
        self.assertEqual(current["results"][-1]["client"], "codex")
        self.assertEqual(current["results"][-1]["identity"], gh.AGENT["login"])
        self.assertEqual(self.sim.issues[42]["status"], "In review")

        self.sim.write_actor = gh.CLAUDE
        self.sim.act(gh.AGENT, 42, "close")
        self.sim.run(42)
        self.assertEqual(self.sim.issues[42]["state"], "open")
        self.assertFalse(record(self.sim, 42).get("acceptance"))

    def test_summary_pin_waits_for_the_read_back_without_repeating_the_mutation(self):
        original = self.sim.read
        delayed = set()

        def read(operation, repo, **options):
            result = original(operation, repo, **options)
            if operation == "issue" and result["items"].get("pinned_comment") and options["number"] not in delayed:
                delayed.add(options["number"])
                return dict(result, items=dict(result["items"], pinned_comment=None))
            return result

        self.sim.read = read
        self.schedule()
        self.assertIn(42, delayed)
        self.assertEqual(len(self.sim.issues[42]["comments"]), 1)

    @covers("AT-CD-01", "AT-AU-09")
    def test_two_clients_of_one_identity_have_one_winner_and_the_other_can_release(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier, Lock
        from test_issue_triage_apply import record

        self.use_agent_account()
        self.schedule()
        self.set_risk("low")
        self.sim.config["autonomy"] = "low"
        original = self.sim.mutation
        race, lock = Barrier(2, timeout=5), Lock()

        def mutation(query, variables):
            if "createLinkedBranch" in query:
                race.wait()
                with lock:
                    return original(query, variables)
            return original(query, variables)

        self.sim.mutation = mutation
        runs = [self.run_work(gh.AGENT, name) for name in ("claude", "codex")]

        def attempt(run):
            try:
                return run.claim(42)[0]
            except Refusal as exc:
                return str(exc)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, runs))
        self.assertEqual(results.count("issue-42"), 1)
        self.assertEqual(sum(bool(run.summaries) for run in runs), 1)
        self.assertIn("linked branch claim failed", " ".join(results))
        self.assertEqual(self.sim.issues[42]["status"], "In progress")
        winner = results.index("issue-42")
        claim = record(self.sim, 42)["claim"]
        self.assertEqual((claim["identity"], claim["client"]), (gh.AGENT["login"], runs[winner].client_name))
        self.assertEqual([b["name"] for b in self.sim.issues[42]["development"]["linked_branches"]], ["issue-42"])

        other = self.run_work(gh.AGENT, runs[1 - winner].client_name)
        other.release(42)
        released = record(self.sim, 42)
        self.assertNotIn("claim", released)
        self.assertEqual(released["released"], ["issue-42"])
        history = " ".join(released["history"])
        self.assertIn("claimed issue-42 as %s (%s)" % (gh.AGENT["login"], runs[winner].client_name), history)
        self.assertIn("released by %s (%s)" % (gh.AGENT["login"], other.client_name), history)
        self.assertEqual(self.sim.issues[42]["status"], "Todo")

    def test_a_maximum_size_take_can_finish_under_the_production_read_budget(self):
        from github_read import Budget

        self.schedule(split=[dict(title="Step %d" % n, scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."]) for n in range(8)])
        self.set_risk("medium")
        budget = Budget()
        configured = dict(self.sim.config, machine_identities=[*self.sim.config["machine_identities"], gh.AGENT["login"]])
        encoded = base64.b64encode(json.dumps(configured).encode()).decode()

        def metered(call, *, paginate_issues=False):
            def read(*args, **kwargs):
                budget.spend()
                if paginate_issues and args[0] == "issues" and kwargs.get("page", 1) == 1:
                    return {"items": [], "next": 2}
                if paginate_issues and args[0] == "file":
                    path = kwargs["path"]
                    entry = {"name": "issue-triage.json", "type": "file", "sha": "config-sha"}
                    items = [entry] if path == ".github" else dict(entry, path=path, size=len(encoded), content=encoded)
                    return {"items": items}
                answer = call(*args, **kwargs)
                if args[0] == "issue-relationships":  # the issue is one request, each list that is not empty another
                    edges = answer["items"]
                    for name in ("sub_issues", "blocked_by", "blocking", "parent"):
                        if edges[name]:
                            budget.spend()
                    budget.spend()  # relates_to, whose total the issue does not give
                return answer
            return read

        self.sim.read = metered(self.sim.read, paginate_issues=True)
        self.sim.graphql = metered(self.sim.graphql)
        self.sim.config = config.load_remote(self.sim, gh.REPO)
        self.assertIn("issue-43", self.run_work().take(42))
        self.assertEqual(len(self.sim.issues[42]["sub_issues"]), 8)

    def test_running_release_cannot_void_a_competing_claim(self):
        from test_issue_triage_apply import record

        self.schedule()
        self.run_work().take(42)
        stale = self.run_work()
        reserve = stale.reserve_operation

        def competing(number, operation, **options):
            reserve(number, operation, **options)
            with self.assertRaisesRegex(Refusal, "active transition"):
                self.run_work(after=0).release(42)

        stale.reserve_operation = competing
        stale.release(42)
        self.sim.config["autonomy"] = "low"
        self.set_risk("low")
        self.run_work().claim(42)
        self.assertEqual(record(self.sim, 42)["claim"]["branch"], "issue-42-2")
        self.assertEqual(record(self.sim, 42)["released"], ["issue-42"])

    def test_claim_preserves_backlog_when_the_owner_unschedules(self):
        self.schedule()
        self.set_risk("low")
        self.sim.config["autonomy"] = "low"
        mutate = self.sim.mutation

        def unschedule_during_branch_write(query, variables):
            if "createLinkedBranch" in query:
                self.sim.act(gh.OWNER, 42, "status", to="Backlog")
            return mutate(query, variables)

        self.sim.mutation = unschedule_during_branch_write
        with self.assertRaisesRegex(Refusal, "expected Todo, read Backlog"):
            self.run_work().claim(42)
        self.assertEqual(self.sim.issues[42]["status"], "Backlog")

    def test_split_rechecks_scheduling_after_step_discovery(self):
        self.schedule(split=[dict(title="Step", scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."])])
        graphql = self.sim.graphql

        def unschedule_while_reading(query, variables, repo):
            result = graphql(query, variables, repo)
            if "refs(refPrefix" in query:  # step discovery reads the step-group reservations (#318)
                self.sim.act(gh.OWNER, 42, "status", to="Backlog")
            return result

        self.sim.graphql = unschedule_while_reading
        before = self.sim.writes()
        with self.assertRaisesRegex(Refusal, "the parent is no longer scheduled"):
            self.run_work().split(42)
        self.assertEqual(self.sim.writes(), before)

    def test_split_refuses_incomplete_step_discovery_before_reserving(self):
        self.schedule(split=[dict(title="Step", scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."])])
        # A run that won the split's reservation and then vanished: what it created is unrecorded (#318).
        holder = self.run_work()
        holder.reserve_operation(42, "split-" + holder.open_work(42)[0]["revision"][:16])
        refs = dict(self.sim.refs)
        read = self.sim.read

        def paginated(operation, repo, **options):
            if operation == "issues":
                return {"items": [], "next": options.get("page", 1) + 1}
            return read(operation, repo, **options)

        self.sim.read = paginated
        before = self.sim.writes()
        with self.assertRaisesRegex(Refusal, "two-page limit"):
            self.run_work().split(42)
        self.assertEqual(self.sim.writes(), before)
        self.assertEqual(self.sim.refs, refs)

    def test_split_inherits_verified_legacy_scheduling(self):
        from test_issue_triage_apply import record

        self.schedule(split=[dict(title="Step", scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."])])
        current = record(self.sim, 42)
        current["scheduling"].pop("attributed", None)
        comment = self.sim.issues[42]["comments"][-1]
        lead, payload = comment["body"].split("```json\n", 1)
        comment["body"] = lead + "```json\n" + json.dumps(current) + "\n```" + payload.split("```", 1)[1]

        self.assertEqual(self.run_work().split(42), [43])
        self.assertTrue(record(self.sim, 42)["scheduling"]["attributed"])
        self.assertTrue(record(self.sim, 43)["scheduling"]["attributed"])
        self.sim.config["autonomy"] = "low"
        self.sim.issues[43]["risk"] = "Low"
        event = {"__typename": "IssueFieldAddedEvent", "actor": {"login": gh.OWNER["login"]},
                 "createdAt": self.sim.now(), "issueField": {"name": "Risk"}, "options": [{"name": "Low"}]}
        self.sim.issues[43]["timeline"].append(event)
        self.assertEqual(self.run_work().claim(43)[0], "issue-43")

    def test_split_reuses_a_step_after_nonmaterial_edit_and_parent_case_difference(self):
        self.schedule(split=[dict(title="Step", scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."])])
        self.run_work().split(42)
        self.sim.issues[43]["body"] = self.sim.issues[43]["body"].replace("[ ]", "[x]")
        read = self.sim.read

        def mixed_case(operation, repo, **options):
            result = read(operation, repo, **options)
            if operation == "issue-relationships" and result["items"].get("parent"):
                result["items"]["parent"]["ref"] = gh.REPO.upper() + "#42"
            return result

        self.sim.read = mixed_case
        self.assertEqual(self.run_work().split(42), [43])
        self.assertEqual(list(self.sim.issues), [42, 43])

    def test_release_reserves_the_same_generation_as_complete(self):
        from test_issue_triage_apply import record

        self.schedule("verification")
        self.run_work().take(42)
        releasing = self.run_work()
        reserve = releasing.reserve_operation
        url = "https://github.com/%s/actions/runs/123" % gh.REPO

        def complete_during_release(number, operation, **options):
            reserve(number, operation, **options)
            with self.assertRaisesRegex(Refusal, "active transition"):
                self.run_work(after=0).complete(42, "pass", [url])

        releasing.reserve_operation = complete_during_release
        releasing.release(42)
        current = record(self.sim, 42)
        self.assertEqual(current["released"], ["issue-42"])
        self.assertFalse(current.get("results"))
        self.assertEqual(self.sim.issues[42]["status"], "Todo")

    def test_release_can_retry_a_failed_preflight_without_exposing_the_claim_to_a_competitor(self):
        self.schedule()
        self.run_work().take(42)
        releasing = self.run_work()
        reservations = dict(self.sim.refs)
        releasing.confirm_claim = Mock(side_effect=Refusal("transient read error"))
        with self.assertRaisesRegex(Refusal, "transient read error"):
            releasing.release(42)
        self.assertEqual(self.sim.refs, reservations)
        self.run_work().release(42)
        self.assertEqual(self.sim.issues[42]["status"], "Todo")

    def test_complete_retry_recovers_only_the_writers_review_assignment(self):
        from test_issue_triage_apply import record

        for owner_reassigned in (False, True):
            with self.subTest(owner_reassigned=owner_reassigned):
                self.setUp()
                self.schedule("verification")
                self.run_work().take(42)
                completing = self.run_work()
                save = completing.save

                def fail_final_summary(client, loaded, final, **options):
                    if final.status == "In review":
                        raise Refusal("transient summary failure")
                    save(client, loaded, final, **options)

                if owner_reassigned:
                    completing.save_review = Mock(side_effect=Refusal("transient summary failure"))
                else:
                    completing.save = fail_final_summary
                url = "https://github.com/%s/actions/runs/123" % gh.REPO
                with self.assertRaisesRegex(Refusal, "transient summary failure"):
                    completing.complete(42, "pass", [url])
                issue = self.sim.issues[42]
                owner_assignee = [{"login": gh.OWNER["login"]}]
                self.assertEqual(issue["status"], "In review")
                self.assertFalse(record(self.sim, 42)["results"][-1].get("settled"))
                if owner_reassigned:
                    self.sim.run(42)
                    self.assertTrue(record(self.sim, 42)["pa_assigned_by_writer"])
                    self.assertEqual(issue["assignees"], owner_assignee)
                    self.sim.act(gh.OWNER, 42, "unassign")
                    self.sim.act(gh.OWNER, 42, "assign", login=gh.OWNER["login"])

                self.assertEqual(issue["assignees"], owner_assignee)
                comments = len(issue["comments"])
                self.run_work().complete(42, "pass", [url])
                saved = record(self.sim, 42)
                self.assertEqual(len(issue["comments"]), comments)
                self.assertTrue(saved["results"][-1]["settled"])
                self.assertEqual(bool(saved.get("pa_assigned_by_writer")), not owner_reassigned)

                self.sim.act(gh.OWNER, 42, "status", to="In progress")
                self.sim.run(42)
                self.assertEqual(issue["assignees"], owner_assignee if owner_reassigned else [])

    def interrupt_verification_review(self, number=42):
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        completing = self.run_work()
        completing.save_review = Mock(side_effect=Refusal("transient finalization failure"))
        with self.assertRaisesRegex(Refusal, "transient finalization failure"):
            completing.complete(number, "pass", [url])
        return url

    def test_interrupted_verification_honors_owner_rework(self):
        from test_issue_triage_apply import record

        self.schedule("verification")
        self.run_work().take(42)
        url = self.interrupt_verification_review()
        issue = self.sim.issues[42]
        issue["status"] = "In progress"
        before = self.sim.writes()
        with self.assertRaisesRegex(Refusal, "may be PA's rework decision"):
            self.run_work().complete(42, "pass", [url])
        self.assertEqual(self.sim.writes(), before)

        issue["status"] = "In review"
        self.sim.act(gh.OWNER, 42, "status", to="In progress")
        with self.assertRaisesRegex(Refusal, "submit a fresh result"):
            self.run_work().complete(42, "pass", [url])
        self.assertEqual(issue["status"], "In progress")
        self.assertEqual(issue["assignees"], [])
        self.assertTrue(record(self.sim, 42)["results"][-1]["superseded"])
        with self.assertRaisesRegex(Refusal, "submit fresh evidence"):
            self.run_work().complete(42, "pass", [url])
        self.sim.pulls[90] = {"number": 90}
        fresh = "https://github.com/%s/pull/90" % gh.REPO
        self.run_work().complete(42, "pass", [fresh])
        self.assertEqual(issue["status"], "In review")
        self.assertEqual(record(self.sim, 42)["results"][-1]["evidence"], [fresh])

    def test_verification_completion_refuses_an_unscheduled_parent(self):
        self.schedule(split=[dict(title="Verify", scope="Scope.", deliverable="verification",
                                  acceptance_criteria=["Done."])])
        self.run_work().take(42)
        self.assertEqual(self.sim.issues[43]["status"], "In progress")
        url = self.interrupt_verification_review(43)
        self.sim.act(gh.OWNER, 42, "status", to="Backlog")
        before = self.sim.writes()
        with self.assertRaisesRegex(Refusal, "parent needs trusted scheduling"):
            self.run_work().complete(43, "pass", [url])
        self.assertEqual(self.sim.writes(), before)

    def test_verification_retry_does_not_assign_pa_after_a_competing_release(self):
        self.schedule("verification")
        self.run_work().take(42)
        url = self.interrupt_verification_review()
        slow = self.run_work()
        settle = slow.settle_verification_review

        def release_before_settling(*args):
            self.run_work().complete(42, "pass", [url])
            self.sim.act(gh.OWNER, 42, "status", to="In progress")
            self.sim.run(42)
            self.run_work().release(42)
            return settle(*args)

        slow.settle_verification_review = release_before_settling
        with self.assertRaisesRegex(Refusal, "claim, summary or status changed"):
            slow.complete(42, "pass", [url])
        self.assertEqual(self.sim.issues[42]["status"], "Todo")
        self.assertEqual(self.sim.issues[42]["assignees"], [])

    def test_verification_retry_rechecks_parent_at_review_write(self):
        self.schedule(split=[dict(title="Verify", scope="Scope.", deliverable="verification",
                                  acceptance_criteria=["Done."])])
        self.run_work().take(42)
        url = self.interrupt_verification_review(43)
        retry = self.run_work()
        confirm = retry.confirm_claim

        def unschedule_after_claim_check(loaded, **options):
            confirm(loaded, **options)
            if options.get("status") == "In review":
                self.sim.act(gh.OWNER, 42, "status", to="Backlog")

        retry.confirm_claim = unschedule_after_claim_check
        before, timeline = self.sim.writes(), list(self.sim.issues[43]["timeline"])
        with self.assertRaisesRegex(Refusal, "parent needs trusted scheduling"):
            retry.complete(43, "pass", [url])
        self.assert_only_recovery_writes(before, 43, timeline)

    def test_reconcile_preserves_a_manual_reassignment_before_verification_retry(self):
        from test_issue_triage_apply import record

        self.schedule("verification")
        self.run_work().take(42)
        self.interrupt_verification_review()
        self.sim.run(42)
        self.assertTrue(record(self.sim, 42)["pa_assigned_by_writer"])
        self.sim.act(gh.OWNER, 42, "unassign")
        self.sim.act(gh.OWNER, 42, "assign", login=gh.OWNER["login"])
        self.sim.act(gh.OWNER, 42, "status", to="In progress")
        self.sim.run(42)
        self.assertEqual(self.sim.issues[42]["assignees"], [{"login": gh.OWNER["login"]}])
        self.assertFalse(record(self.sim, 42).get("pa_assigned_by_writer"))

    def test_reconcile_removes_an_assignment_made_by_a_different_writer(self):
        self.schedule("verification")
        self.run_work().take(42)
        self.interrupt_verification_review()
        self.sim.write_actor = gh.CODEX
        self.sim.run(42)
        self.assertEqual(self.sim.issues[42]["assignees"], [{"login": gh.OWNER["login"]}])
        self.sim.act(gh.OWNER, 42, "status", to="In progress")
        self.sim.run(42)
        self.assertEqual(self.sim.issues[42]["assignees"], [])

    def test_reconcile_rechecks_assignment_before_removing_it(self):
        self.schedule("verification")
        self.run_work().take(42)
        run = self.run_work()
        save = run.save

        def fail_after_assignment(client, loaded, final, **options):
            if final.status == "In review":
                raise Refusal("summary failure")
            return save(client, loaded, final, **options)

        run.save = fail_after_assignment
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        with self.assertRaisesRegex(Refusal, "summary failure"):
            run.complete(42, "pass", [url])
        self.sim.act(gh.OWNER, 42, "status", to="In progress")
        read = self.sim.read
        reassigned = False

        def replace_assignment_after_snapshot(operation, repo, **options):
            nonlocal reassigned
            result = read(operation, repo, **options)
            if not reassigned and operation == "issue-timeline":
                reassigned = True
                self.sim.act(gh.OWNER, 42, "unassign")
                self.sim.act(gh.OWNER, 42, "assign", login=gh.OWNER["login"])
            return result

        self.sim.read = replace_assignment_after_snapshot
        self.sim.run(42)
        self.assertEqual(self.sim.issues[42]["assignees"], [{"login": gh.OWNER["login"]}])

    def test_reconcile_recovers_an_interrupted_bot_assignment_after_owner_rework(self):
        self.schedule("verification")
        self.run_work().take(42)
        run = self.run_work()
        save = run.save

        def fail_after_assignment(client, loaded, final, **options):
            if final.status == "In review":
                raise Refusal("summary failure")
            return save(client, loaded, final, **options)

        run.save = fail_after_assignment
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        with self.assertRaisesRegex(Refusal, "summary failure"):
            run.complete(42, "pass", [url])
        self.assertEqual(self.sim.issues[42]["assignees"], [{"login": gh.OWNER["login"]}])
        self.sim.act(gh.OWNER, 42, "status", to="In progress")
        self.sim.run(42)
        self.assertEqual(self.sim.issues[42]["assignees"], [])

    def test_verification_pass_rechecks_status_after_saving_status_intent(self):
        self.schedule("verification")
        self.run_work().take(42)
        run = self.run_work()
        save = run.save

        def reset_after_intent(client, loaded, final, **options):
            save(client, loaded, final, **options)
            if options.get("confirm_summary"):
                self.sim.issues[42]["status"] = "Todo"

        run.save = reset_after_intent
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        with self.assertRaisesRegex(Refusal, "claim, summary or status changed"):
            run.complete(42, "pass", [url])
        with self.assertRaisesRegex(Refusal, "no confirmed move to Todo"):
            self.run_work().complete(42, "pass", [url])
        self.assertEqual(self.sim.issues[42]["status"], "Todo")
        self.assertEqual(self.sim.issues[42]["assignees"], [])

    def test_verification_cannot_start_a_result_in_todo_after_native_reset(self):
        self.schedule("verification")
        self.run_work().take(42)
        self.sim.issues[42]["status"] = "Todo"
        self.sim.run(42)
        before = self.sim.writes()
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        with self.assertRaisesRegex(Refusal, "no confirmed move to Todo"):
            self.run_work().complete(42, "fail", [url])
        self.assertEqual(self.sim.writes(), before)

    def test_verification_failure_requires_a_confirmed_writer_move_to_todo(self):
        for confirmed in (False, True):
            with self.subTest(confirmed=confirmed):
                self.setUp()
                self.schedule("verification")
                self.run_work().take(42)
                run = self.run_work()
                if confirmed:
                    run.create_steps = Mock(side_effect=Refusal("step creation interrupted"))
                else:
                    save = run.save

                    def interrupt_before_status(*args, **options):
                        save(*args, **options)
                        raise Refusal("result recorded before status write")

                    run.save = interrupt_before_status
                url = "https://github.com/%s/actions/runs/123" % gh.REPO
                with self.assertRaises(Refusal):
                    run.complete(42, "fail", [url])
                self.assertEqual(list(self.sim.issues), [42])
                self.sim.issues[42]["status"] = "Todo"
                if confirmed:
                    self.run_work().complete(42, "fail", [url])
                    self.assertEqual(list(self.sim.issues), [42, 43])
                else:
                    with self.assertRaisesRegex(Refusal, "no confirmed move to Todo"):
                        self.run_work().complete(42, "fail", [url])
                    self.assertEqual(list(self.sim.issues), [42])

    def test_new_todo_result_with_a_linked_pr_still_needs_closed_blockers(self):
        self.schedule("verification")
        self.run_work().take(42)
        self.sim.issue(43)
        self.sim.issues[42]["status"] = "Todo"
        self.sim.issues[42]["blocked_by"].append(gh.REPO + "#43")
        self.sim.issues[42]["development"]["pull_requests"] = [
            {"ref": gh.REPO + "#90", "state": "OPEN", "merged": False}]
        self.sim.pulls[90] = {"number": 90, "user": gh.CLAUDE, "draft": True, "state": "open",
                              "base": {"ref": "main", "repo": {"default_branch": "main"}}}
        before = self.sim.writes()
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        for result in ("pass", "fail"):
            with self.assertRaisesRegex(Refusal, "complete needs a claimed verification step"):
                self.run_work().complete(42, result, [url])
        self.assertEqual(self.sim.writes(), before)

    def test_interrupted_failure_resumes_from_todo_with_a_trusted_linked_pr(self):
        self.schedule("verification")
        self.run_work().take(42)
        issue = self.sim.issues[42]
        issue["status"] = "Todo"
        issue["development"]["linked_branches"] = []
        issue["development"]["pull_requests"] = [{"ref": gh.REPO + "#90", "state": "OPEN", "merged": False}]
        self.sim.pulls[90] = {"number": 90, "user": gh.CLAUDE, "draft": True, "state": "open",
                              "base": {"ref": "main", "repo": {"default_branch": "main"}}}
        self.sim.run(42)
        run = self.run_work()
        run.create_steps = Mock(side_effect=Refusal("step creation interrupted"))
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        with self.assertRaisesRegex(Refusal, "step creation interrupted"):
            run.complete(42, "fail", [url])
        self.run_work().complete(42, "fail", [url])
        self.assertEqual(list(self.sim.issues), [42, 43])

    def test_verification_failure_keeps_status_when_scope_changes_after_checkpoint(self):
        self.schedule("verification")
        self.run_work().take(42)
        run = self.run_work()
        save = run.save

        def edit_after_checkpoint(*args, **options):
            save(*args, **options)
            self.sim.issues[42]["body"] += "\nChanged verification scope."

        run.save = edit_after_checkpoint
        with self.assertRaisesRegex(Refusal, "issue changed"):
            run.complete(42, "fail", ["https://github.com/%s/actions/runs/123" % gh.REPO])
        self.assertEqual(self.sim.issues[42]["status"], "In progress")

    def test_verification_retry_refuses_evidence_for_a_previous_revision(self):
        self.schedule("verification")
        self.run_work().take(42)
        url = self.interrupt_verification_review()
        self.sim.issues[42]["body"] += "\nChanged verification scope."
        before = self.sim.writes()
        with self.assertRaisesRegex(Refusal, "revision changed"):
            self.run_work().complete(42, "pass", [url])
        self.assertEqual(self.sim.writes(), before)

    def test_release_ignores_a_newer_summary_edited_by_an_outsider(self):
        self.schedule()
        self.run_work().take(42)
        previous = self.sim.issues[42]["comments"][-1]
        self.sim.add_comment(42, gh.CLAUDE, previous["body"])
        edited = self.sim.issues[42]["comments"][-1]
        edited.update(lastEditedAt=self.sim.now(),
                      editor={"__typename": "User", "login": gh.OUTSIDER["login"], "databaseId": gh.OUTSIDER["id"]})
        self.run_work().release(42)
        self.assertEqual(self.sim.issues[42]["status"], "Todo")

    def test_reopen_between_runs_keeps_the_old_branch_invalidated_on_later_runs(self):
        from test_issue_triage_apply import record

        self.schedule()
        self.run_work().take(42)
        self.sim.config["autonomy"] = "low"
        self.sim.act(gh.OWNER, 42, "close")
        self.sim.act(gh.OWNER, 42, "reopen")
        for _ in range(2):
            self.sim.run(42)
            current = record(self.sim, 42)
            self.assertEqual(current["released"], ["issue-42"])
            self.assertFalse(current.get("claim"))

    def test_split_retry_refuses_a_step_whose_recorded_title_changed(self):
        self.schedule(split=[dict(title="Step", scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."])])
        self.run_work().split(42)
        self.sim.issues[43]["title"] = "Edited"
        before = len(self.sim.writes())
        with self.assertRaisesRegex(Refusal, "differs from the recorded split"):
            self.run_work().split(42)
        self.assertEqual(self.sim.writes()[before:], [])

    def test_claim_reads_mixed_case_linked_prs_as_existing_claims(self):
        self.schedule()
        self.set_risk("low")
        self.sim.config["autonomy"] = "low"
        self.sim.issues[42]["development"]["pull_requests"] = [
            {"ref": gh.REPO.upper() + "#90", "state": "OPEN", "merged": False}
        ]
        self.sim.pulls[90] = {"number": 90, "user": gh.CLAUDE, "draft": True,
                              "base": {"ref": "main", "repo": {"default_branch": "main"}}}
        before = self.sim.writes()
        with self.assertRaisesRegex(Refusal, "active claim or trusted linked PR"):
            self.run_work().claim(42)
        self.assertEqual(self.sim.writes(), before)

    def test_verification_closure_requires_owner_even_with_a_linked_merge(self):
        self.schedule("verification")
        self.run_work().take(42)
        self.run_work().complete(42, "pass", ["https://github.com/%s/actions/runs/123" % gh.REPO])
        self.sim.act(gh.CODEX, 42, "close")
        issue = self.sim.issues[42]
        issue["development"]["pull_requests"] = [
            {"ref": gh.REPO + "#90", "state": "MERGED", "merged": True}
        ]
        self.sim.pulls[90] = {"number": 90, "merged_at": issue["closed_at"], "user": gh.CODEX,
                              "base": {"ref": "main", "repo": {"default_branch": "main"}}}
        self.sim.run(42)
        self.assertEqual(issue["state"], "open")

    def test_split_rechecks_parent_scope_between_new_steps(self):
        self.schedule(split=[dict(title=name, scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."]) for name in ("First", "Second")])
        run = self.run_work()
        schedule = run.schedule_created_step

        def edit_parent(*args):
            schedule(*args)
            self.sim.issues[42]["body"] += "\nNew scope."

        run.schedule_created_step = edit_parent
        with self.assertRaisesRegex(Refusal, "issue changed"):
            run.split(42)
        self.assertEqual(list(self.sim.issues), [42, 43])

    def test_split_refuses_when_an_edit_removes_a_required_section_heading(self):
        self.schedule(split=[dict(title="Step", scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."])])
        self.run_work().split(42)
        step = self.sim.issues[43]
        step["body"] = step["body"].replace("\n\n## Acceptance criteria", " ## Acceptance criteria")
        with self.assertRaisesRegex(Refusal, "differs from the recorded split"):
            self.run_work().split(42)

    def test_reconciliation_cannot_change_a_reserved_claim_transition(self):
        self.schedule("verification")
        self.run_work().take(42)
        run = self.run_work(after=0)
        reserve = run.reserve_operation
        snapshots = []

        def reserve_without_mutation(number, operation, **_):
            snapshots.append(operation)

        run.reserve_operation = reserve_without_mutation
        run.reserve_claim_transition(run.open_work(42))
        comment = self.sim.issues[42]["comments"][-1]
        comment["body"] = comment["body"].replace('"status_seen": "In progress"', '"status_seen": "Todo"')
        self.sim.issues[42]["status"] = "Todo"
        run.reserve_claim_transition(run.open_work(42))
        self.assertEqual(snapshots[0], snapshots[1])
        run.reserve_operation = reserve
        reserve(42, snapshots[0])
        with self.assertRaisesRegex(Refusal, "active transition"):
            run.reserve_claim_transition(run.open_work(42))

    def test_claim_refuses_scope_changes_before_linking(self):
        self.schedule()
        self.set_risk("low")
        self.sim.config["autonomy"] = "low"
        read = self.sim.read

        def edit_during_autonomy_read(operation, repo, **options):
            result = read(operation, repo, **options)
            if operation == "repo-variable":
                self.sim.issues[42]["body"] += "\nChanged scope."
            return result

        self.sim.read = edit_during_autonomy_read
        with self.assertRaisesRegex(Refusal, "issue changed"):
            self.run_work().claim(42)
        self.assertEqual(self.sim.issues[42]["development"]["linked_branches"], [])

    def test_verification_rework_refuses_a_different_parent(self):
        self.schedule("verification")
        self.run_work().take(42)
        run = self.run_work()
        run.require_parent = Mock(side_effect=[None, 43])
        with self.assertRaisesRegex(Refusal, "parent changed"):
            run.complete(42, "fail", ["https://github.com/%s/actions/runs/123" % gh.REPO])
        self.assertEqual(list(self.sim.issues), [42])

    def test_verification_results_follow_the_live_pr_after_branch_deletion(self):
        from test_issue_triage_apply import record

        self.schedule("verification")
        self.run_work().take(42)
        old = record(self.sim, 42)
        claim = old["claim"]
        url = "https://github.com/%s/actions/runs/123" % gh.REPO
        old["results"] = [{"claim": "%s:%s" % (claim["branch"], claim["at"]), "key": "old",
                           "result": "pass", "evidence": [url]}]
        comment = self.sim.issues[42]["comments"][-1]
        lead, payload = comment["body"].split("```json\n", 1)
        comment["body"] = lead + "```json\n" + json.dumps(old) + "\n```" + payload.split("```", 1)[1]
        development = self.sim.issues[42]["development"]
        development["linked_branches"] = []
        development["pull_requests"] = [{"ref": gh.REPO + "#90", "state": "OPEN", "merged": False}]
        self.sim.pulls[90] = {"number": 90, "user": gh.CLAUDE, "draft": True,
                              "base": {"ref": "main", "repo": {"default_branch": "main"}}}
        self.run_work().complete(42, "pass", [url])
        current = record(self.sim, 42)["results"]
        self.assertEqual([r["claim"] for r in current], [old["results"][0]["claim"], "pr:90"])
        self.assertTrue(current[-1]["settled"])

    def test_interrupted_verification_result_follows_a_linked_pr(self):
        from test_issue_triage_apply import record

        for status_attempted, owner_rework in ((False, False), (False, True), (True, False)):
            with self.subTest(status_attempted=status_attempted, owner_rework=owner_rework):
                self.setUp()
                self.schedule("verification")
                self.run_work().take(42)
                if status_attempted:
                    url = self.interrupt_verification_review()
                else:
                    url = "https://github.com/%s/actions/runs/123" % gh.REPO
                    completing = self.run_work()
                    save = completing.save

                    def fail_before_status_attempt(client, loaded, final, **options):
                        if options.get("confirm_summary"):
                            raise Refusal("interrupted after recording result")
                        return save(client, loaded, final, **options)

                    completing.save = fail_before_status_attempt
                    with self.assertRaisesRegex(Refusal, "interrupted after recording result"):
                        completing.complete(42, "pass", [url])
                development = self.sim.issues[42]["development"]
                development["linked_branches"] = []
                development["pull_requests"] = [{"ref": gh.REPO + "#90", "state": "OPEN", "merged": False}]
                self.sim.pulls[90] = {"number": 90, "user": gh.CLAUDE, "draft": True,
                                      "base": {"ref": "main", "repo": {"default_branch": "main"}}}
                if owner_rework:
                    self.sim.act(gh.OWNER, 42, "status", to="In review")
                    self.sim.act(gh.OWNER, 42, "status", to="In progress")
                    with self.assertRaisesRegex(Refusal, "submit a fresh result"):
                        self.run_work().complete(42, "pass", [url])
                    self.assertEqual(self.sim.issues[42]["status"], "In progress")
                else:
                    self.run_work().complete(42, "pass", [url])
                results = record(self.sim, 42)["results"]
                self.assertEqual(len(results), 1)
                self.assertTrue(results[-1]["settled"])

    def test_linked_pr_cannot_resume_a_reset_claim_or_close_during_finalization(self):
        for reset in (True, False):
            with self.subTest(reset=reset):
                self.setUp()
                self.schedule("verification")
                self.run_work().take(42)
                url = self.interrupt_verification_review()
                issue = self.sim.issues[42]
                issue["development"]["linked_branches"] = []
                issue["development"]["pull_requests"] = [{"ref": gh.REPO + "#90", "state": "OPEN", "merged": False}]
                self.sim.pulls[90] = {"number": 90, "user": gh.CLAUDE, "draft": True, "state": "open",
                                      "base": {"ref": "main", "repo": {"default_branch": "main"}}}
                retry = self.run_work()
                if reset:
                    self.sim.act(gh.OWNER, 42, "status", to="Todo")
                    issue["timeline"][-1]["createdAt"] = "2099-01-01T00:00:00Z"
                else:
                    assigned = retry.owner_assigned

                    def close_during_retry(number):
                        self.sim.pulls[90]["state"] = "closed"
                        return assigned(number)

                    retry.owner_assigned = close_during_retry

                before, timeline = self.sim.writes(), list(issue["timeline"])
                message = "reset or reopened" if reset else "no longer open and linked"
                with self.assertRaisesRegex(Refusal, message):
                    retry.complete(42, "pass", [url])
                self.assert_only_recovery_writes(before, 42, timeline)

    def test_branch_to_pr_handoff_still_contends_for_the_same_reservation(self):
        self.schedule("verification")
        self.run_work().take(42)
        first = self.run_work()
        first.reserve_claim_transition(first.open_work(42))
        development = self.sim.issues[42]["development"]
        development["linked_branches"] = []
        development["pull_requests"] = [{"ref": gh.REPO + "#90", "state": "OPEN", "merged": False}]
        self.sim.pulls[90] = {"number": 90, "user": gh.CLAUDE, "draft": True,
                              "base": {"ref": "main", "repo": {"default_branch": "main"}}}
        second = self.run_work(after=0)
        loaded = second.open_work(42)
        second.owns_claim(loaded)
        self.assertEqual(second.claim_epoch(loaded), "pr:90")
        with self.assertRaisesRegex(Refusal, "active transition"):
            second.reserve_claim_transition(loaded)

    def test_fix_step_requires_the_empty_regression_test_heading(self):
        run = self.run_work()
        _, title, body, type_name = run.step_from_plan(42, "fix", dict(
            title="Fix", scope="Scope.", deliverable="implementation", acceptance_criteria=["Done."],
            failure_evidence=["https://github.com/%s/actions/runs/123" % gh.REPO]))
        issue = {"title": title, "body": body, "type": {"name": type_name}}
        self.assertTrue(run.matches_step(issue, title, body, type_name))
        issue["body"] = body.replace("\n\n## Regression test", " ## Regression test")
        self.assertFalse(run.matches_step(issue, title, body, type_name))

    def test_inherited_todo_never_authorizes_a_claim_after_the_parent_is_backlog(self):
        self.schedule(split=[dict(title="Step", scope="Scope.", deliverable="implementation",
                                  acceptance_criteria=["Done."])])
        self.run_work().split(42)
        self.sim.act(gh.OWNER, 42, "status", to="Backlog")
        with self.assertRaisesRegex(Refusal, "parent needs trusted scheduling"):
            self.run_work().take(43)

    def test_a_missing_evidence_target_refuses_without_recording_a_pass(self):
        self.schedule("verification")
        self.run_work().take(42)
        count = len(self.sim.writes())
        with self.assertRaises(RequestFailed):
            self.run_work().complete(42, "pass", ["https://github.com/%s/actions/runs/999" % gh.REPO])
        self.assertEqual(len(self.sim.writes()), count)


class ReservationRecoveryTests(WorkFixture):
    """#317: an interrupted claim transition is recovered from what GitHub records, never by guessing."""

    URL = "https://github.com/%s/actions/runs/123" % gh.REPO
    AFTER = 0  # a run here starts at once, unless the test lets the lease pass

    def stopped_holders(self, count):
        """`count` runs in turn reserve the next transition, write nothing and leave a stop marker."""
        for _ in range(count):
            run = self.run_work()
            run.reserve_claim_transition(run.open_work(42))
            self.assertEqual(len(run.stop_reservations()), 1)

    def claimed(self, deliverable=None):
        self.schedule(deliverable)
        self.run_work().take(42)
        self.assertEqual(self.sim.issues[42]["status"], "In progress")

    def chain(self):
        return sorted(name.split("transition-", 1)[1][20:] or "base" for name in self.sim.refs if "-transition-" in name)

    def status_events(self, number=42, to=None):
        return [event for event in self.sim.issues[number]["timeline"]
                if event["__typename"] == "ProjectV2ItemStatusChangedEvent" and to in (None, event["status"])]

    def reads(self, since):
        return sum(1 for entry in self.sim.log[since:] if entry[0] == "read")

    @covers("AT-CD-17")
    def test_a_live_reservation_refuses_until_its_lease_ends(self):
        self.claimed()
        holder = self.run_work()
        holder.reserve_claim_transition(holder.open_work(42))
        summary, events = self.sim.summary_of(42), len(self.status_events())
        with self.assertRaisesRegex(Refusal, "active transition by folotp-claude.*retry after"):
            self.run_work(after=self.STALE - 60).release(42)
        self.assertEqual((self.sim.summary_of(42), len(self.status_events())), (summary, events))
        self.assertEqual(self.chain(), ["base"])
        self.run_work(after=self.STALE).release(42)
        self.assertEqual(self.sim.issues[42]["status"], "Todo")
        self.assertEqual(self.chain(), ["-recovery-1", "base"])

    @covers("AT-CD-18")
    def test_a_clean_stop_is_adopted_at_once_by_one_winner(self):
        self.claimed()
        holder = self.run_work()
        holder.reserve_claim_transition(holder.open_work(42))
        self.assertEqual(holder.stop_reservations(), [next(iter(holder.held))["ref"]])
        adopter, rival = self.run_work(), self.run_work()
        reserve = adopter.reserve_operation

        def rival_during_adoption(number, operation, **options):
            adopted = reserve(number, operation, **options)
            with self.assertRaisesRegex(Refusal, "active transition"):
                rival.release(42)
            return adopted

        adopter.reserve_operation = rival_during_adoption
        moves = len(self.status_events(to="Todo"))
        adopter.release(42)
        self.assertEqual(self.chain(), ["-recovery-1", "-stopped", "base"])
        self.assertEqual(len(self.status_events(to="Todo")), moves + 1)
        self.assertIn("recovered", self.sim.summary_of(42))
        self.assertNotIn('"claim":', self.sim.summary_of(42))

    @covers("AT-CD-18")
    def test_a_stop_after_any_write_keeps_the_lease(self):
        self.claimed()
        holder = self.run_work()
        holder.save = Mock(side_effect=Refusal("summary save interrupted"))
        with self.assertRaisesRegex(Refusal, "interrupted"):
            holder.release(42)
        self.assertEqual(holder.stop_reservations(), [])
        with self.assertRaisesRegex(Refusal, "active transition"):
            self.run_work().release(42)

    @covers("AT-CD-19")
    def test_an_interrupted_release_finishes_without_resending_its_status_write(self):
        self.claimed()
        holder = self.run_work()
        holder.save = Mock(side_effect=Refusal("summary save interrupted"))
        with self.assertRaisesRegex(Refusal, "interrupted"):
            holder.release(42)
        self.assertEqual(self.sim.issues[42]["status"], "Todo")
        self.assertIn('"claim":', self.sim.summary_of(42))
        with self.assertRaisesRegex(Refusal, "active transition"):
            self.run_work().release(42)
        before = len(self.status_events())
        start = len(self.sim.log)
        self.run_work(after=self.STALE).release(42)
        self.assertEqual(len(self.status_events()), before)
        self.assertNotIn('"claim":', self.sim.summary_of(42))
        self.assertIn("issue-42", json.dumps(self.record()["released"]))
        self.assertLessEqual(self.reads(start), 40)
        self.sim.config["autonomy"] = "low"
        self.set_risk("low")
        self.assertEqual(self.run_work().claim(42)[0], "issue-42-2")

    @covers("AT-CD-19")
    def test_a_move_to_todo_without_a_reservation_stays_with_pa(self):
        self.claimed()
        self.sim.act(gh.CLAUDE, 42, "status", to="Todo")
        refs, summary = dict(self.sim.refs), self.sim.summary_of(42)
        with self.assertRaisesRegex(Refusal, "no reservation records.*ask PA"):
            self.run_work(after=self.STALE).release(42)
        self.assertEqual((self.sim.refs, self.sim.summary_of(42)), (refs, summary))

    @covers("AT-CD-19", "AT-CD-22")
    def test_a_frozen_holder_cannot_save_after_an_adopter_finished_its_release(self):
        self.claimed()
        holder = self.run_work()
        save = holder.save

        def wake_after_adoption(*args, **options):
            self.run_work(after=self.STALE).release(42)
            adopted = self.sim.summary_of(42)
            with self.assertRaisesRegex(Refusal, "summary changed"):
                save(*args, **options)
            self.assertEqual(self.sim.summary_of(42), adopted)
            raise Refusal("stopped")

        holder.save = wake_after_adoption
        moves = len(self.status_events(to="Todo"))
        with self.assertRaisesRegex(Refusal, "stopped"):
            holder.release(42)
        self.assertEqual(len(self.status_events(to="Todo")), moves + 1)
        self.assertNotIn('"claim":', self.sim.summary_of(42))

    def record(self):
        from test_issue_triage_apply import record
        return record(self.sim, 42)

    def interrupt_failure_after_todo(self):
        self.claimed("verification")
        holder = self.run_work()
        save = holder.save

        def stop_at_todo_confirmation(client, loaded, final, **options):
            if final.status == "Todo" and not final.blocked_by_open:
                raise Refusal("todo confirmation interrupted")
            return save(client, loaded, final, **options)

        holder.save = stop_at_todo_confirmation
        with self.assertRaisesRegex(Refusal, "interrupted"):
            holder.complete(42, "fail", [self.URL])
        self.assertEqual(self.sim.issues[42]["status"], "Todo")
        self.assertEqual(list(self.sim.issues), [42])

    @covers("AT-CD-20")
    def test_a_failing_verification_resumes_from_its_confirmed_move_to_todo(self):
        self.interrupt_failure_after_todo()
        with self.assertRaisesRegex(Refusal, "active transition"):
            self.run_work().complete(42, "fail", [self.URL])
        moves = len(self.status_events(to="Todo"))
        start = len(self.sim.log)
        self.run_work(after=self.STALE).complete(42, "fail", [self.URL])
        self.assertEqual(len(self.status_events(to="Todo")), moves)
        self.assertEqual(list(self.sim.issues), [42, 43])
        self.assertEqual(self.sim.issues[42]["blocked_by"], [gh.REPO + "#43"])
        self.assertTrue(self.record()["results"][-1]["settled"])
        self.assertLessEqual(self.reads(start), 150)

    @covers("AT-CD-20")
    def test_a_move_to_todo_by_pa_keeps_the_failing_result_with_pa(self):
        self.claimed("verification")
        holder = self.run_work()
        save = holder.save

        def stop_after_result(*args, **options):
            save(*args, **options)
            raise Refusal("result recorded before status write")

        holder.save = stop_after_result
        with self.assertRaisesRegex(Refusal, "before status write"):
            holder.complete(42, "fail", [self.URL])
        self.sim.act(gh.OWNER, 42, "status", to="Todo")
        summary, moves = self.sim.summary_of(42), len(self.status_events())
        # The claim's stamp follows the run's clock, so PA's move reads as the owner reset that it is.
        with self.assertRaisesRegex(Refusal, "the claim ended when the issue was reset or reopened"):
            self.run_work(after=self.STALE).complete(42, "fail", [self.URL])
        self.assertEqual(list(self.sim.issues), [42])
        self.assertEqual((self.sim.summary_of(42), len(self.status_events())), (summary, moves))

    @covers("AT-CD-21")
    def test_reservations_that_do_not_record_this_identitys_stopped_run_go_to_pa(self):
        self.claimed()
        holder = self.run_work()
        holder.reserve_claim_transition(holder.open_work(42))
        (name,) = self.sim.refs
        recorded = json.loads(self.sim.commits[self.sim.refs[name]]["message"])
        for oid, message, expected in (
                (gh.BASE_OID, None, "does not record its run.*ask PA"),
                (None, {"identity": "folotp-codex[bot]"}, "held by folotp-codex.*ask PA")):
            with self.subTest(expected=expected):
                if message:
                    intent = dict(recorded, **message)
                    oid = "%040x" % 1
                    self.sim.commits[oid] = {"message": json.dumps(intent), "committedDate": "2026-12-13T00:00:01Z",
                                             "tree": gh.BASE_TREE}
                self.sim.refs[name] = oid
                status = self.sim.issues[42]["status"]
                with self.assertRaisesRegex(Refusal, expected):
                    self.run_work(after=self.STALE).release(42)
                self.assertEqual(self.sim.issues[42]["status"], status)
                self.assertEqual(len(self.sim.refs), 1)

    @covers("AT-CD-20")
    def test_a_failing_result_resumes_only_from_its_own_reserved_move(self):
        for case in ("other identity", "no reservation"):
            with self.subTest(case=case):
                self.setUp()
                self.interrupt_failure_after_todo()
                move = self.status_events(to="Todo")[-1]
                if case == "other identity":
                    move["actor"] = {"login": gh.CODEX["login"]}
                else:
                    self.sim.refs.clear()
                summary = self.sim.summary_of(42)
                with self.assertRaisesRegex(Refusal, "ask PA"):
                    self.run_work(after=self.STALE).complete(42, "fail", [self.URL])
                self.assertEqual((list(self.sim.issues), self.sim.summary_of(42)), ([42], summary))

    @covers("AT-CD-18")
    def test_a_leftover_stop_marker_never_proves_a_new_holder_stopped(self):
        self.claimed()
        self.stopped_holders(1)
        (base,) = [name for name in self.sim.refs if not name.endswith("-stopped")]
        del self.sim.refs[base]  # PA deleted the reservation but not its marker
        holder = self.run_work()
        holder.reserve_claim_transition(holder.open_work(42))
        with self.assertRaisesRegex(Refusal, "active transition"):
            self.run_work().release(42)
        self.assertEqual(sorted(self.chain()), ["-stopped", "base"])

    @covers("AT-CD-20")
    def test_a_failing_result_resumes_after_its_fix_step_reservation_stopped(self):
        self.claimed("verification")
        holder = self.run_work()
        find = holder.find_steps
        scans = []

        def stop_after_reserving(*args):
            scans.append(args)
            if len(scans) == 2:  # the scan after the Fix-step reservation
                raise Refusal("step discovery interrupted")
            return find(*args)

        holder.find_steps = stop_after_reserving
        with self.assertRaisesRegex(Refusal, "interrupted"):
            holder.complete(42, "fail", [self.URL])
        fix = [entry["ref"] for entry in holder.held if "-fix-" in entry["ref"]]
        self.assertEqual(holder.stop_reservations(), fix)  # the claim transition had written; the Fix step had not
        self.run_work(after=self.STALE).complete(42, "fail", [self.URL])
        self.assertEqual(list(self.sim.issues), [42, 43])
        self.assertEqual(self.sim.issues[42]["blocked_by"], [gh.REPO + "#43"])

    @covers("AT-CD-22")
    def test_a_sleeping_question_holder_cannot_reassign_pa_after_an_adopter_finished(self):
        self.claimed()
        holder = self.run_work()
        ask = holder.ask

        def sleep_after_posting(*args, **options):
            posted = ask(*args, **options)
            self.run_work(after=self.STALE).request_pa(42, "Can we proceed?")
            self.assertIn(gh.OWNER["login"], [a["login"] for a in self.sim.issues[42]["assignees"]])
            self.sim.act(gh.OWNER, 42, "unassign")  # PA answered and took the issue off the queue
            return posted

        holder.ask = sleep_after_posting
        with self.assertRaisesRegex(Refusal, "summary changed"):
            holder.request_pa(42, "Can we proceed?")
        self.assertEqual(self.sim.issues[42]["assignees"], [])

    @covers("AT-CD-21")
    def test_exhausted_recoveries_go_to_pa(self):
        self.claimed()
        self.stopped_holders(work.RECOVERIES + 1)
        self.assertEqual(len(self.chain()), 2 * (work.RECOVERIES + 1))
        with self.assertRaisesRegex(Refusal, "every recovery.*ask PA"):
            self.run_work(after=self.STALE).release(42)
        self.assertEqual(self.sim.issues[42]["status"], "In progress")

    @covers("AT-CD-18")
    def test_an_adoption_stays_within_nine_reads_of_a_fresh_win(self):
        """The bound stated in harness/issue-triage.md: a resume read, a chain read per lost create, the fence."""
        cost = []
        for stopped in (0, work.RECOVERIES):
            self.setUp()
            self.claimed()
            self.stopped_holders(stopped)
            run = self.run_work()
            loaded = run.open_work(42)
            start = len(self.sim.log)
            run.reserve_claim_transition(loaded, resume=bool(stopped))
            cost.append(self.reads(start))
        self.assertLessEqual(cost[1] - cost[0], 1 + 4 + 4)

    def test_two_runs_in_the_same_second_never_build_the_same_intent_commit(self):
        """Live on test-repo#104, two adopters built one commit and both read the ref as their own win."""
        first, second = self.run_work(), self.run_work()
        first.reserve_operation(42, "transition-example")
        with self.assertRaisesRegex(Refusal, "active transition"):
            second.reserve_operation(42, "transition-example")
        self.assertEqual(len(set(self.sim.commits) - {gh.BASE_OID}), 2)

    def test_a_lost_create_response_is_still_this_runs_win(self):
        self.claimed()
        run = self.run_work()
        original = self.sim.mutation

        def lost_response(query, variables):
            result = original(query, variables)
            if "createRef" in query:
                return {"errors": [{"message": "timeout"}]}
            return result

        self.sim.mutation = lost_response
        try:
            self.assertFalse(run.reserve_operation(42, "transition-example"))
        finally:
            self.sim.mutation = original
        self.assertEqual([entry["ref"] for entry in run.held], ["triage-reservations/issue-42-transition-example"])


class LiveReservationChainTests(unittest.TestCase):
    """The chain that the #317 live replay on folotp/test-repo#106 recorded, read by the same code."""

    FIXTURE = Path(__file__).parent / "fixtures" / "issue_triage" / "reservation_chain" / "live-317.json"

    def run_at(self, raw, clock, identity=gh.CLAUDE["login"], client="claude"):
        reader = Mock()
        reader.graphql.return_value = raw
        return work.Work(reader, Mock(), gh.REPO, gh.CONFIG, identity, client, clock=clock)

    @covers("AT-CD-17", "AT-CD-18", "AT-CD-21")
    def test_the_recorded_chain_reads_as_a_clean_stop_then_one_live_adopter(self):
        from issue_triage import facts

        raw = json.loads(self.FIXTURE.read_text())
        base = min((node["name"] for node in raw["repository"]["refs"]["nodes"]), key=len)
        recovery = base + "-recovery-1"
        chain = self.run_at(raw, None).reservation_chain(base)
        self.assertEqual(set(chain), {base, base + "-stopped", recovery})
        intents = [json.loads(chain[name]["message"]) for name in (base, recovery)]
        self.assertEqual({intent["identity"] for intent in intents}, {gh.CLAUDE["login"]})
        self.assertNotEqual(intents[0]["nonce"], intents[1]["nonce"])
        adopted = facts.moment(chain[recovery]["committedDate"]).replace(tzinfo=gh.EPOCH.tzinfo)
        soon = self.run_at(raw, lambda: adopted + work.LEASE / 2)
        soon.require_stopped(base, chain)  # the holder's stop marker
        with self.assertRaisesRegex(Refusal, "active transition.*retry after"):
            soon.require_stopped(recovery, chain)
        self.run_at(raw, lambda: adopted + work.LEASE).require_stopped(recovery, chain)
        with self.assertRaisesRegex(Refusal, "held by folotp-claude"):
            self.run_at(raw, lambda: adopted + work.LEASE, gh.CODEX["login"], "codex").require_stopped(recovery, chain)
        # The same client under the agent account goes on with what its retired App login recorded.
        self.run_at(raw, lambda: adopted + work.LEASE, gh.AGENT["login"]).require_stopped(recovery, chain)

    def test_an_unnamed_session_keeps_what_antigravitys_retired_app_login_recorded(self):
        run = self.run_at({}, None, gh.AGENT["login"], "agent")
        self.assertTrue(run.is_mine({"identity": "folotp-antigravity[bot]"}))
        self.assertFalse(run.is_mine({"identity": "folotp-claude[bot]"}))
