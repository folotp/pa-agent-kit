"""Durable lookups of the work protocol: generated steps (#318) and claim-end evidence (#319).

Both read a checkpoint that a save already writes into the issue's machine summary, so a long repository or a
long timeline no longer needs a read back to its start. GitHub reply shapes, paged as GitHub pages them; no
network.
"""
import json
import unittest

import triage_github as gh

from github_http import Refusal, RequestFailed
from github_read import Budget
from issue_triage import facts, work

from test_issue_triage_apply import record
from test_issue_triage_work import WorkFixture

STEP = dict(scope="Scope.", deliverable="implementation", acceptance_criteria=["Done."])


class StepLookupTests(WorkFixture):
    """#318: a step is found from the summary, its links, or a scan bounded by an unsettled reservation."""

    def setUp(self):
        super().setUp()
        self.sim.pages = {"issues": 30, "issue-timeline": 50}

    def scheduled_split(self, count):
        self.schedule(split=[dict(STEP, title="Step %d" % n) for n in range(1, count + 1)])

    def noise(self, count):
        """`count` newer issues by PA, as a busy repository receives them."""
        for _ in range(count):
            self.sim.issue(max(self.sim.issues) + 1, author=gh.OWNER, created=self.sim.now())
        self.sim.ticks += 2 * int(work.CREATE_SKEW.total_seconds())  # the next run starts clearly later

    def list_reads(self, since):
        return sum(1 for entry in self.sim.log[since:] if entry[:2] == ("read", "issues"))

    def generated(self):
        return [n for n, issue in self.sim.issues.items() if issue["body"].startswith("<!-- harness-triage-step:42:")]

    def interrupt_create(self, at):
        """The `at`-th step create of the next run lands on GitHub, but its response is lost (an unconfirmed create)."""
        request, creates = self.sim.request, []

        def lost(path, **options):
            result = request(path, **options)
            if path == "/repos/%s/issues" % gh.REPO:
                creates.append(path)
                if len(creates) == at:
                    raise RequestFailed(502)
            return result

        self.sim.request = lost
        return lambda: setattr(self.sim, "request", request)

    def test_an_old_parent_creates_its_steps_without_a_repository_scan(self):
        self.scheduled_split(2)
        self.noise(90)  # three list pages newer than the parent: the old two-page scan refused here
        start = len(self.sim.log)
        made = self.run_work().split(42)
        self.assertEqual(made, self.generated())
        self.assertEqual(self.list_reads(start), 0)
        generated = record(self.sim, 42)["generated"]
        self.assertEqual(generated["steps"], {"1": made[0], "2": made[1]})
        self.assertEqual(len(generated["settled"]), 1)

    def test_a_finished_split_is_found_from_its_record_even_once_unlinked(self):
        self.scheduled_split(2)
        made = self.run_work().split(42)
        self.noise(90)
        self.sim.issues[42]["sub_issues"].remove(made[1])  # PA unlinked one step
        self.sim.issues[made[1]]["parent"] = None
        start = len(self.sim.log)
        self.assertEqual(self.run_work().split(42), made)
        self.assertEqual(self.generated(), made)
        self.assertEqual(self.sim.issues[42]["sub_issues"], [made[0], made[1]])
        self.assertEqual(self.list_reads(start), 0)

    def test_linked_steps_from_before_the_record_are_still_found(self):
        self.scheduled_split(1)
        made = self.run_work().split(42)
        current = record(self.sim, 42)
        current.pop("generated")
        self.rewrite_summary(42, current)
        self.noise(90)
        start = len(self.sim.log)
        self.assertEqual(self.run_work().split(42), made)
        self.assertEqual(self.generated(), made)
        # Without a record, the finished run's reservation is unsettled: the duplicate check reads its two pages,
        # is cut, and still reuses the linked step without settling anything.
        self.assertEqual(self.list_reads(start), work.STEP_SCAN_PAGES)
        self.assertEqual(record(self.sim, 42)["generated"]["settled"], {})

    def test_a_retry_after_an_unconfirmed_create_reuses_the_step(self):
        self.scheduled_split(3)
        self.noise(70)  # older than the stopped run: the bounded scan never reads them
        restore = self.interrupt_create(at=2)
        with self.assertRaises(RequestFailed):
            self.run_work().split(42)
        restore()
        first, second = self.generated()
        self.assertEqual(self.sim.issues[42]["sub_issues"], [first])  # the second create was never confirmed
        self.noise(5)
        start = len(self.sim.log)
        made = self.run_work().split(42)
        self.assertEqual(made[:2], [first, second])
        self.assertEqual(self.generated(), made)
        self.assertEqual(self.sim.issues[42]["sub_issues"], made)
        self.assertEqual(self.list_reads(start), 2)  # once before and once after its reservation, one page each
        self.assertEqual(len(record(self.sim, 42)["generated"]["settled"]), 2)  # the stopped run and its adopter

    def test_a_scan_cut_after_the_reservation_stops_cleanly_and_a_retry_adopts_it(self):
        self.scheduled_split(2)
        restore = self.interrupt_create(at=1)
        with self.assertRaises(RequestFailed):
            self.run_work().split(42)
        restore()
        (created,) = self.generated()
        run = self.run_work()
        reserve, noise = run.reserve_operation, []

        def busy_while_reserving(*args, **options):
            adopted = reserve(*args, **options)
            before = max(self.sim.issues)
            self.noise(61)  # created while this run held the reservation: its second scan is cut
            noise.extend(range(before + 1, max(self.sim.issues) + 1))
            return adopted

        run.reserve_operation = busy_while_reserving
        with self.assertRaisesRegex(Refusal, "two-page limit"):
            run.split(42)
        self.assertEqual(run.stop_reservations(), [run.held[-1]["ref"]])  # it wrote nothing after reserving
        refs = dict(self.sim.refs)
        with self.assertRaisesRegex(Refusal, "two-page limit"):  # still incomplete: the refusal stays, before any write
            self.run_work().split(42)
        self.assertEqual(self.sim.refs, refs)
        for number in noise:  # the newer issues were transferred away
            del self.sim.issues[number]
        made = self.run_work().split(42)
        self.assertEqual(made[0], created)
        self.assertEqual(self.generated(), made)
        self.assertEqual(sorted(name.rsplit("-split-", 1)[1][16:] for name in self.sim.refs),
                         ["", "-recovery-1", "-recovery-1-stopped", "-recovery-2"])

    def test_a_stopped_split_is_adopted_and_the_old_refusal_is_gone(self):
        self.scheduled_split(1)
        holder = self.run_work()
        revision = holder.open_work(42)[0]["revision"][:16]
        holder.reserve_operation(42, "split-" + revision)
        self.assertEqual(len(holder.stop_reservations()), 1)
        self.assertEqual(len(self.run_work(after=0).split(42)), 1)
        self.assertTrue(any(name.endswith("-recovery-1") for name in self.sim.refs))

    def test_a_retried_eight_step_split_with_paged_discovery_stays_under_the_read_budget(self):
        self.scheduled_split(8)
        restore = self.interrupt_create(at=4)
        with self.assertRaises(RequestFailed):
            self.run_work().split(42)
        restore()
        self.noise(40)  # newer than the stopped run: the scan reads two pages
        budget = Budget()
        read, graphql = self.sim.read, self.sim.graphql

        def metered(call):
            def spend(*args, **options):
                budget.spend()
                return call(*args, **options)
            return spend

        self.sim.read, self.sim.graphql = metered(read), metered(graphql)
        start = len(self.sim.log)
        made = self.run_work().split(42)
        self.assertEqual(len(made), 8)
        self.assertEqual(self.generated(), made)
        self.assertEqual(self.list_reads(start), 4)

    def test_two_issues_with_one_marker_still_refuse(self):
        self.scheduled_split(1)
        (step,) = self.run_work().split(42)
        copy = dict(self.sim.issues[step], number=step + 1, id=self.sim.issues[step]["id"] + 1, sub_issues=[],
                    parent=None, created_at=self.sim.now())
        self.sim.issues[step + 1] = copy
        current = record(self.sim, 42)
        current.pop("generated")  # without the record, the finished run's reservation is unsettled: it is scanned
        self.rewrite_summary(42, current)
        self.sim.issues[42]["sub_issues"], self.sim.issues[step]["parent"] = [], None
        with self.assertRaisesRegex(Refusal, "two issues already exist"):
            self.run_work().split(42)

    def test_a_deleted_recorded_step_is_created_again(self):
        self.scheduled_split(1)
        (step,) = self.run_work().split(42)
        del self.sim.issues[step]  # PA deleted it: GitHub answers NOT_FOUND for that number
        self.sim.issues[42]["sub_issues"] = []
        creates = len([w for w in self.sim.writes() if w[2] == "/repos/%s/issues" % gh.REPO])
        (again,) = self.run_work().split(42)  # a new issue (GitHub never reuses a number; the simulation does)
        self.assertEqual(len([w for w in self.sim.writes() if w[2] == "/repos/%s/issues" % gh.REPO]), creates + 1)
        self.assertEqual(self.generated(), [again])

    def test_a_holder_inside_its_lease_is_never_settled(self):
        self.scheduled_split(1)
        other = self.run_work(after=0)
        other.reserve_operation(42, "split-" + "0" * 16)  # another revision's split, still running
        (name,) = [ref.removeprefix("refs/heads/") for ref in self.sim.refs]
        self.run_work(after=0).split(42)
        settled = record(self.sim, 42)["generated"]["settled"]
        self.assertNotIn(name, settled)
        self.assertEqual(len(settled), 1)  # this run's own reservation

    def test_a_duplicate_from_an_unsettled_run_refuses_even_when_every_step_is_recorded(self):
        """Greptile on #348: the candidates finding every marker must not skip the unsettled reservations."""
        self.scheduled_split(1)
        (step,) = self.run_work().split(42)
        self.run_work(after=0).reserve_operation(42, "split-" + "0" * 16)  # another revision's run, then a copy
        copy = dict(self.sim.issues[step], number=max(self.sim.issues) + 1, created_at=self.sim.now(),
                    id=self.sim.issues[step]["id"] + 1000, parent=None)
        self.sim.issues[copy["number"]] = copy
        with self.assertRaisesRegex(Refusal, "two issues already exist"):
            self.run_work().split(42)

    def test_a_lease_that_ends_after_the_scan_never_settles_its_reservation(self):
        """Greptile on #348: whether a holder finished is judged when the scan begins, not after the creates."""
        self.scheduled_split(1)
        self.run_work(after=0).reserve_operation(42, "split-" + "0" * 16)  # still running
        (name,) = [ref.removeprefix("refs/heads/") for ref in self.sim.refs]
        request = self.sim.request

        def slow_create(path, **options):
            if path == "/repos/%s/issues" % gh.REPO:
                self.sim.ticks += 2 * self.STALE  # the other holder's lease ends while this run creates its step
            return request(path, **options)

        self.sim.request = slow_create
        self.run_work(after=0).split(42)
        self.assertNotIn(name, record(self.sim, 42)["generated"]["settled"])

    def test_a_reservation_made_again_under_a_settled_name_is_scanned_again(self):
        self.scheduled_split(2)
        first, second = self.run_work().split(42)
        current = record(self.sim, 42)
        (name,) = current["generated"]["settled"]
        del current["generated"]["steps"]["2"]
        self.rewrite_summary(42, current)
        # PA deleted the ref; a new run reserved the same name, created step 2 again unlinked, then stopped.
        intent = json.loads(self.sim.commits[self.sim.refs["refs/heads/" + name]]["message"])
        oid = "%040x" % 7
        self.sim.commits[oid] = {"message": json.dumps(dict(intent, nonce="again")), "committedDate": self.sim.now(),
                                 "tree": gh.BASE_TREE}
        self.sim.refs["refs/heads/" + name] = oid
        copy = dict(self.sim.issues[second], number=max(self.sim.issues) + 1, created_at=self.sim.now(),
                    id=self.sim.issues[second]["id"] + 1000, parent=None)
        self.sim.issues[copy["number"]] = copy
        del self.sim.issues[second]
        self.sim.issues[42]["sub_issues"].remove(second)
        made = self.run_work().split(42)
        self.assertEqual(made, [first, copy["number"]])
        self.assertEqual(self.generated(), made)

    def test_a_step_outside_a_shorter_plan_is_recorded_before_its_reservation_settles(self):
        """Codex on #348: settling a reservation must not hide a step that only an older, longer plan expects."""
        self.scheduled_split(3)
        restore = self.interrupt_create(at=3)
        with self.assertRaises(RequestFailed):
            self.run_work().split(42)
        restore()
        first, second, third = self.generated()
        del self.sim.issues[second]
        self.sim.issues[42]["sub_issues"].remove(second)
        plan = record(self.sim, 42)
        full = plan["split"]
        self.rewrite_summary(42, dict(plan, split=full[:2]))  # a retry under a two-step plan
        self.run_work().split(42)
        self.assertEqual(record(self.sim, 42)["generated"]["steps"]["3"], third)
        self.rewrite_summary(42, dict(record(self.sim, 42), split=full))  # the three-step plan again
        made = self.run_work().split(42)
        self.assertEqual(made[0], first)
        self.assertEqual(made[2], third)
        self.assertEqual(len(self.generated()), 3)

    def test_a_step_found_again_outside_the_plan_replaces_its_stale_record(self):
        """Codex on #348, round 2: what the scan finds now wins over a recorded number that no longer exists."""
        self.scheduled_split(3)
        first, second, third = self.run_work().split(42)
        self.noise(1)  # GitHub never reuses a number; the simulation would, for the newest issue
        del self.sim.issues[third]
        self.sim.issues[42]["sub_issues"].remove(third)
        restore = self.interrupt_create(at=1)
        with self.assertRaises(RequestFailed):
            self.run_work().split(42)  # recreates step 3, but the response is lost
        restore()
        (replacement,) = [n for n in self.generated() if n not in (first, second)]
        self.assertNotEqual(replacement, third)
        del self.sim.issues[second]
        self.sim.issues[42]["sub_issues"].remove(second)
        full = record(self.sim, 42)["split"]
        self.rewrite_summary(42, dict(record(self.sim, 42), split=full[:2]))
        self.run_work().split(42)
        self.assertEqual(record(self.sim, 42)["generated"]["steps"]["3"], replacement)
        self.rewrite_summary(42, dict(record(self.sim, 42), split=full))
        made = self.run_work().split(42)
        self.assertEqual(made[2], replacement)
        self.assertEqual(len(self.generated()), 3)

    def test_two_issues_with_one_out_of_plan_marker_refuse_before_settling(self):
        """Codex on #348, third review: a duplicate outside the current plan must refuse, never be dropped."""
        self.scheduled_split(3)
        restore = self.interrupt_create(at=3)
        with self.assertRaises(RequestFailed):
            self.run_work().split(42)
        restore()
        third = self.generated()[2]
        copy = dict(self.sim.issues[third], number=max(self.sim.issues) + 1, created_at=self.sim.now(),
                    id=self.sim.issues[third]["id"] + 1000)
        self.sim.issues[copy["number"]] = copy
        plan = record(self.sim, 42)
        self.rewrite_summary(42, dict(plan, split=plan["split"][:2]))
        settled = dict((record(self.sim, 42).get("generated") or {}).get("settled") or {})
        with self.assertRaisesRegex(Refusal, "two issues already exist"):
            self.run_work().split(42)
        self.assertEqual((record(self.sim, 42).get("generated") or {}).get("settled") or {}, settled)

    def test_one_rework_key_never_reads_another_keys_reservations(self):
        run = self.run_work()
        for name in ("fix-a-" + "1" * 16, "fix-a-b-" + "2" * 16, "fix-a-" + "1" * 16 + "-recovery-1"):
            self.sim.refs["refs/heads/" + work.RESERVATION % (42, name)] = gh.BASE_OID
        self.assertEqual(sorted(name.rsplit("issue-42-", 1)[1] for name in run.step_reservations(42, "fix-a")),
                         ["fix-a-" + "1" * 16, "fix-a-" + "1" * 16 + "-recovery-1"])

    def rewrite_summary(self, number, current):
        comment = next(c for c in reversed(self.sim.issues[number]["comments"])
                       if c["body"].startswith("<!-- harness-triage:summary"))
        lead, payload = comment["body"].split("```json\n", 1)
        comment["body"] = lead + "```json\n" + json.dumps(current) + "\n```" + payload.split("```", 1)[1]


class ClaimCheckpointTests(WorkFixture):
    """#319: the last attributed reset or reopen stays verifiable on a long active timeline."""

    AFTER = 0  # the claim is stamped at the simulation's time, so the events added after it are newer

    def setUp(self):
        super().setUp()
        self.sim.pages = {"issue-timeline": 50}
        self.schedule()
        self.run_work().take(42)
        self.assertEqual(self.sim.issues[42]["status"], "In progress")

    def events(self, count):
        """`count` unrelated timeline events: labels PA added and removed."""
        for n in range(count):
            self.sim.issues[42]["timeline"].append({
                "__typename": "LabeledEvent" if n % 2 == 0 else "UnlabeledEvent",
                "actor": {"login": gh.OWNER["login"]}, "label": {"name": "note"}, "createdAt": self.sim.now()})

    def checkpoint(self):
        """A reconciliation run that reads more than one page since the claim leaves a checkpoint."""
        self.events(120)
        self.sim.run(42)
        checked = (record(self.sim, 42).get("claim") or {}).get("checked")
        self.assertIsNotNone(checked)
        return checked

    def test_a_long_active_timeline_is_read_only_back_to_the_checkpoint(self):
        self.checkpoint()
        self.events(250)  # 370 events since the claim: more than the six pages a read may take
        self.run_work().release(42)
        self.assertEqual(self.sim.issues[42]["status"], "Todo")
        self.assertNotIn("claim", record(self.sim, 42))

    def test_without_a_checkpoint_the_same_timeline_still_refuses(self):
        self.events(370)
        with self.assertRaisesRegex(Refusal, "evidence is incomplete"):
            self.run_work().release(42)

    def test_a_cut_window_after_the_checkpoint_keeps_the_refusal(self):
        self.checkpoint()
        self.events(320)
        with self.assertRaisesRegex(Refusal, "evidence is incomplete"):
            self.run_work().release(42)

    def test_a_reset_followed_by_another_scheduling_move_still_ends_the_claim(self):
        self.checkpoint()
        self.sim.act(gh.OWNER, 42, "status", to="Todo")  # PA reset the claim
        self.sim.act(gh.OWNER, 42, "status", to="Backlog")
        self.sim.act(gh.OWNER, 42, "status", to="Todo")  # and scheduled it again
        self.events(200)
        with self.assertRaisesRegex(Refusal, "claim ended when the issue was reset or reopened"):
            self.run_work().release(42)

    def test_a_reopen_followed_by_an_unrelated_summary_write_still_ends_the_claim(self):
        self.checkpoint()
        self.sim.act(gh.OWNER, 42, "close")
        self.sim.act(gh.OWNER, 42, "reopen")
        summary = next(c for c in reversed(self.sim.issues[42]["comments"])
                       if c["body"].startswith("<!-- harness-triage:summary"))
        summary["updated_at"] = self.sim.now()  # a later edit that did not record the reopen
        self.events(200)
        with self.assertRaisesRegex(Refusal, "claim ended when the issue was reset or reopened"):
            self.run_work().release(42)

    def test_an_ordinary_run_leaves_the_summary_text_unchanged(self):
        self.events(10)
        self.sim.run(42)
        before = self.sim.summary_of(42)
        self.sim.run(42)
        self.assertEqual(self.sim.summary_of(42), before)
        self.assertNotIn("checked", record(self.sim, 42)["claim"])


class CheckpointRuleTests(unittest.TestCase):
    """The pure rule `facts.claim_checkpoint` applies: advanced only past a complete read with no end in it."""

    CLAIM = {"claim": {"at": "2026-12-13T00:00:00Z", "branch": "issue-42"}}

    def stamps(self, count, start=1):
        return [{"__typename": "LabeledEvent", "actor": {"login": "x"},
                 "createdAt": "2026-12-13T00:%02d:%02dZ" % ((start + n) // 60, (start + n) % 60)}
                for n in reversed(range(count))]

    def test_a_long_complete_read_without_an_end_proposes_one_second_before_its_newest_event(self):
        timeline = self.stamps(60)
        self.assertEqual(facts.claim_checkpoint(self.CLAIM, timeline, False, "folotp", "2026-12-13T09:00:00Z"),
                         ("2026-12-13T00:00:00Z", {"through": "2026-12-13T00:00:59Z", "events": []}))

    def test_the_checkpoint_keeps_the_newest_status_change_and_the_assignment_that_caused_it(self):
        assigned = {"__typename": "AssignedEvent", "actor": {"login": "folotp"}, "assignee": {"login": "bot"},
                    "createdAt": "2026-12-13T00:00:30Z", "extra": "dropped"}
        change = {"__typename": "ProjectV2ItemStatusChangedEvent", "actor": {"login": "github"},
                  "previousStatus": "Backlog", "status": "Todo", "wasAutomated": True,
                  "createdAt": "2026-12-13T00:00:31Z"}
        timeline = sorted([*self.stamps(60), assigned, change], key=lambda e: e["createdAt"], reverse=True)
        _, checked = facts.claim_checkpoint(self.CLAIM, timeline, False, "folotp", "2026-12-13T09:00:00Z")
        self.assertEqual(checked["events"], [change, {k: v for k, v in assigned.items() if k != "extra"}])
        # A later read that stops at the checkpoint attributes the move from the recorded events.
        later = self.stamps(3, start=58)  # back to the checkpoint, with no status change of its own
        restored = facts.with_checkpoint(later, {"claim": dict(self.CLAIM["claim"], checked=checked)})
        self.assertEqual(facts.newest_status_change(restored), change)
        self.assertEqual(facts.causing_assignment(restored, change)["actor"], {"login": "folotp"})
        self.assertTrue(facts.timeline_covers(later, "2026-12-13T00:00:59Z", True, checked))
        self.assertFalse(facts.timeline_covers(later, "2026-12-13T00:00:59Z", True, None))

    def test_the_checkpoint_keeps_pas_newest_assignment(self):
        assigned = {"__typename": "AssignedEvent", "actor": {"login": "bot"}, "assignee": {"login": "folotp"},
                    "createdAt": "2026-12-13T00:00:20Z"}
        timeline = sorted([*self.stamps(60), assigned], key=lambda e: e["createdAt"], reverse=True)
        _, checked = facts.claim_checkpoint(self.CLAIM, timeline, False, "folotp", "2026-12-13T09:00:00Z")
        self.assertEqual(checked["events"], [assigned])
        restored = facts.with_checkpoint(self.stamps(3, start=58), {"claim": dict(self.CLAIM["claim"], checked=checked)})
        self.assertEqual(next(e for e in restored if e["__typename"] == "AssignedEvent"), assigned)

    def test_no_checkpoint_from_a_cut_or_short_read_or_after_an_end(self):
        long = self.stamps(60)
        reset = dict(long[0], __typename="ProjectV2ItemStatusChangedEvent", actor={"login": "folotp"},
                     previousStatus="In progress", status="Todo")
        reopen = dict(long[0], __typename="ReopenedEvent")
        for name, timeline, cut in (("cut", long, True), ("short", self.stamps(10), False),
                                    ("reset", [reset, *long[1:]], False), ("reopen", [reopen, *long[1:]], False)):
            with self.subTest(name):
                self.assertIsNone(facts.claim_checkpoint(self.CLAIM, timeline, cut, "folotp", "2026-12-13T09:00:00Z"))
        self.assertIsNone(facts.claim_checkpoint({}, long, False, "folotp", "2026-12-13T09:00:00Z"))

    def test_the_horizon_is_the_later_of_the_claim_and_its_checkpoint(self):
        checked = {"claim": dict(self.CLAIM["claim"], checked={"through": "2026-12-13T05:00:00Z", "events": []})}
        self.assertEqual(facts.claim_horizon(checked), "2026-12-13T05:00:00Z")
        self.assertEqual(facts.claim_horizon(self.CLAIM), "2026-12-13T00:00:00Z")
        self.assertEqual(facts.claim_horizon({}), None)


if __name__ == "__main__":
    unittest.main()
