"""Replay the small Actions adapter against synthetic event and Actions API data."""

import base64
import io
import itertools
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from triage_ids import covers
import triage_support  # adds the core package to the test import path
from github_http import Refusal, RequestFailed
from github_read import Budget, Reader
from issue_triage import apply, facts, client, evidence, projection, queue, workflow
from test_issue_triage_apply import plan, record
import triage_github as gh


class Api:
    def __init__(self, route):
        self.route = route

    def request(self, path, *, parameters):
        return self.route(path, parameters)


REPOSITORY = {"full_name": gh.REPO, "owner": gh.OWNER}
RETRIER = {"id": 41898282, "login": "github-actions[bot]", "type": "Bot"}


def actions_writer(sim):
    return apply.Writer(sim, lambda scope: client.Client(gh.REPO, gh.OWNER["login"], scope, api=sim),
                        gh.REPO, sim.config, sleep=lambda _: None, in_actions=True)


def judged(sim, number):
    """The bundle of the simulated issue and what the judge would be given for it."""
    bundle = evidence.gather(sim, gh.REPO, number, sim.config, include_reference_states=True)
    return bundle, projection.for_model(bundle, sim.config["areas"], types=sim.config["types"])


class ActionsTest(unittest.TestCase):
    def test_setup_clamps_untrusted_dispatch_and_pause(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            event, output = root / "event.json", root / "output"
            env = {"GITHUB_EVENT_PATH": str(event), "GITHUB_OUTPUT": str(output), "RUNNER_TEMP": str(root),
                   "GITHUB_EVENT_NAME": "workflow_dispatch", "TRIAGE_AUTONOMY": "high\nissue=999"}
            with patch.dict(os.environ, env, clear=True):
                event.write_text(json.dumps({"inputs": {"issue": "12\nissue=999"}}))
                with self.assertRaises(Refusal):
                    workflow.setup()
                self.assertFalse(output.exists())
                event.write_text(json.dumps({"inputs": {"issue": "12"}}))
                workflow.setup()
            result = dict(item.split("=", 1) for item in output.read_text().splitlines())
            self.assertEqual(result["issue"], "12")
            self.assertEqual(result["autonomy"], "off")
            self.assertEqual(result["has_secret"], "false")
            self.assertEqual(list(Path(result["workdir"]).iterdir()), [])

    @covers("AT-AC-06")
    def test_daily_cap_counts_failed_model_calls_and_excludes_skipped_steps(self):
        today = datetime(2026, 12, 26, tzinfo=timezone.utc).date()
        cap = workflow.LIMITS["model_runs_per_day"]

        def route(path, parameters):
            if path.endswith("/runs"):
                self.assertEqual(parameters["created"], ">=2026-12-25")
                return {"workflow_runs": [{"id": n} for n in range(1, cap + 3)]}, {}
            run = int(path.split("/runs/")[1].split("/")[0])
            step = {"name": "Judge issue", "started_at": "2026-12-26T01:00:00Z",
                    "conclusion": "skipped" if run == 1 else "failure"}
            return {"jobs": [{"name": "judge", "steps": [step]}]}, {}

        self.assertEqual(workflow.model_slots(Api(route), "owner/repo", cap + 2, today), 0)

    def swept(self, items, today):
        def route(path, parameters):
            self.assertTrue(path.endswith("/issues"))
            self.assertEqual((parameters["state"], parameters["sort"], parameters["direction"]),
                             ("open", "created", "asc"))
            return items, {}

        return workflow.sweep_numbers(Api(route), "owner/repo", today)

    @covers("AT-AC-18")
    def test_sweep_counts_issues_not_prs_and_takes_all_of_a_small_backlog(self):
        items = [{"number": n, **({"pull_request": {}} if n % 2 else {})} for n in range(100, 0, -1)]
        for day in (date(2026, 12, 28), date(2027, 1, 4)):
            self.assertEqual(self.swept(items, day), list(range(2, 101, 2)))
        self.assertEqual(self.swept([], date(2026, 12, 28)), [])

    @covers("AT-AC-18")
    def test_two_consecutive_sweeps_visit_every_one_of_70_unchanged_issues(self):
        items = [{"number": n} for n in range(1, 71)]
        monday = date(2026, 12, 21)
        for week in range(4):  # across the change of year, and from any starting week
            first, second = (self.swept(items, monday + timedelta(weeks=week + i)) for i in (0, 1))
            self.assertEqual(sorted(first + second), list(range(1, 71)))
            self.assertLessEqual(max(len(first), len(second)), 50)

    @covers("AT-AC-18")
    def test_sweep_rotation_skips_no_group_at_the_change_of_year(self):
        items = [{"number": n} for n in range(1, 151)]
        # 2026 has 53 ISO weeks: a group picked by week number would repeat or jump in January.
        starts = [self.swept(items, date(2026, 12, 14) + timedelta(weeks=i))[0] for i in range(9)]
        for earlier, later in zip(starts, starts[1:]):
            self.assertEqual((later - earlier) % 150, 50)

    def test_sweep_keeps_its_group_for_a_late_run_in_the_same_week(self):
        items = [{"number": n} for n in range(1, 101)]
        self.assertEqual(self.swept(items, date(2026, 12, 28)), self.swept(items, date(2027, 1, 3)))

    def sweep(self, sim, numbers, transport=None):
        api = transport or sim
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule", "GITHUB_ACTIONS": "true"}, clear=True), \
             patch.object(workflow, "GitHub", return_value=api), \
             patch.object(workflow.evidence, "run_reader", return_value=(sim, gh.REPO)) as readers, \
             patch.object(workflow.config, "load_remote", return_value=dict(sim.config)), \
             patch.object(workflow, "sweep_numbers", return_value=numbers), \
             patch("builtins.print") as printed:
            status = workflow.reconcile()
        # Every read of a sweep goes through the watched transport, or a limit on a read would not stop it.
        self.assertTrue(all(isinstance(call.kwargs.get("api"), workflow.RateWatch) for call in readers.call_args_list))
        return status, "\n".join(str(call.args[0]) for call in printed.call_args_list)

    def test_sweep_makes_the_repository_wide_reads_once(self):
        sim = gh.Sim(mode="apply")
        for number in (41, 42, 43):
            sim.issue(number)
        self.sweep(sim, [41, 42, 43])
        reads = [entry[1] for entry in sim.log if entry[0] == "read"]
        self.assertEqual(reads.count("user"), len(sim.config["machine_identities"]))
        self.assertEqual(reads.count("issues"), 1)

    def test_sweep_stops_on_a_rate_limit_answer(self):
        sim = gh.Sim(mode="apply")
        for number in (41, 42, 43):
            sim.issue(number)
        limited = MagicMock()
        limited.request.side_effect = RequestFailed(403, {"x-ratelimit-remaining": "0"})
        status, output = self.sweep(sim, [41, 42, 43], limited)
        self.assertEqual(status, 1)
        self.assertIn("#41 may be incomplete. Not started: #42, #43", output)
        self.assertNotIn(42, [entry[2] for entry in sim.log if entry[0] == "read"])

    def test_rate_watch_tells_a_rate_limit_from_another_refusal(self):
        def watched(answer=None, error=None):
            api = MagicMock()
            api.request.return_value, api.request.side_effect = (answer, {}), error
            watch = workflow.RateWatch(api)
            try:
                watch.request("/graphql")
            except RequestFailed:
                pass
            return watch.limited

        self.assertTrue(watched(error=RequestFailed(429)))
        self.assertTrue(watched(error=RequestFailed(403, {"retry-after": "60"})))
        self.assertTrue(watched({"errors": [{"type": "RATE_LIMITED"}]}))
        self.assertTrue(watched({"errors": [{"message": "You have exceeded a secondary rate limit."}]}))
        self.assertFalse(watched(error=RequestFailed(403)))
        self.assertFalse(watched({"errors": [{"type": "NOT_FOUND"}]}))

    @covers("AT-AC-19")
    def test_sweep_warning_uses_eight_full_days_and_names_github_rule(self):
        now = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)

        def report(created_at):
            def route(path, parameters):
                self.assertTrue(path.endswith("/workflows/issue-triage.yml/runs"))
                self.assertEqual(parameters["event"], "schedule")
                self.assertEqual(parameters["status"], "success")
                return {"workflow_runs": [{"created_at": created_at}]}, {}

            return workflow.sweep_warning(Api(route), "owner/repo", now)

        self.assertIsNone(report("2026-12-18T12:00:00Z"))
        self.assertIn("60 days", report("2026-12-18T11:59:59Z"))

    @covers("AT-AC-04")
    def test_attribution_requires_the_delivered_status_to_be_current(self):
        issue = {"number": 42, "status": {"id": 3}, "updated_at": "2026-12-26T12:00:00Z"}
        event = {"action": "status_changed", "issue": dict(issue), "status": {"id": 3},
                 "changes": {"status": {"from": {"id": 2, "category": "backlog"}}},
                 "sender": {"id": 1, "login": "owner", "type": "User"}}
        bundle = {"trust": {"owner_id": 1, "machine_identities": {"worker[bot]": 2, "github-actions[bot]": 3}}}
        record = {}
        seen = apply.actions_status(event, issue, "Todo", record, bundle)
        self.assertEqual((seen["actor"], seen["id"]), ("owner", 1))
        live = dict(issue, status={"id": 5})
        self.assertIsNone(apply.actions_status(event, live, "In review", {}, bundle))
        updated = dict(issue, updated_at="2026-12-26T12:00:01Z")
        self.assertIsNone(apply.actions_status(event, updated, "Todo", {}, bundle))
        event["sender"] = {"id": 2, "login": "worker[bot]", "type": "Bot"}
        seen = apply.actions_status(event, issue, "Todo", {"pa_assigned_by_writer": True}, bundle)
        self.assertEqual((seen["actor"], seen["matches_record"]), ("machine", False))
        event["sender"] = {"id": 3, "login": "github-actions[bot]", "type": "Bot"}
        seen = apply.actions_status(event, issue, "Todo", {"pa_assigned_by_writer": True}, bundle)
        self.assertEqual((seen["actor"], seen["matches_record"]), ("writer", True))
        issue["assignees"] = [{"id": 9}]
        event.update(action="assigned", sender={"id": 1, "login": "owner"}, assignee={"id": 9})
        self.assertIsNone(apply.actions_status(event, issue, "Todo", {"status_seen": "Backlog"}, bundle))

    @covers("AT-CO-10")
    def test_usage_reads_only_result_counters_and_sums_them_per_model(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "execution.json"
            output.write_text(json.dumps([
                {"type": "assistant", "text": "fixture issue body"},
                {"type": "result", "subtype": "success", "num_turns": 1, "duration_ms": 10,
                 "usage": {"input_tokens": 3, "cache_read_input_tokens": 2}},
            ]))
            usage, subtype, _ = workflow.model_usage(workflow.execution_log(output))
        self.assertEqual(subtype, "success")
        self.assertNotIn("text", usage)
        totals = {}
        for model in ("haiku", "sonnet", "haiku"):
            queue.add_usage(totals, {model: usage})
        self.assertEqual(totals["haiku"]["cache_read_input_tokens"], 4)
        self.assertEqual(totals["sonnet"]["input_tokens"], 3)

    @covers("AT-CO-04", "AT-CO-05", "AT-CO-12")
    def test_human_or_split_judgment_uses_sonnet_and_machine_type_gap_uses_haiku(self):
        bundle = {"repo": "owner/repo", "incomplete": [], "candidates": [], "issue": {
            "title": "Check the export", "author": {"provenance": "owner"}, "type": None,
            "sections": {"Scope": "Export one item", "Acceptance criteria": "- The item opens",
                         "Deliverable": "verification", "Duplicate candidates": "none: checked"},
        }}
        loaded = {"types": {"Task": "work"}}
        self.assertEqual(workflow.model_task(bundle, loaded).family, "sonnet")
        bundle["issue"]["author"]["provenance"] = "machine"
        self.assertEqual(workflow.model_task(bundle, loaded).family, "haiku")
        bundle["candidates"] = [{"band": "judge", "number": 7, "score": 0.85}]
        self.assertEqual(workflow.model_task(bundle, loaded).family, "sonnet")
        bundle["candidates"] = []
        bundle["issue"]["type"] = "Task"
        self.assertIsNone(workflow.model_task(bundle, loaded))

    def test_partial_plan_failure_keeps_a_machine_issue_eligible_for_judgment(self):
        sim = gh.Sim(mode="apply")
        issue = sim.issue(10, type_name=None)
        sim.act(gh.OWNER, 10, "comment", body="The export must include the header row.")
        values = {"type": {"value": "Bug", "confidence": "HIGH", "rationale": "observed failure"},
                  "priority": {"value": "High", "confidence": "HIGH", "rationale": "important impact"}}

        def evidence_and_metadata():
            bundle, projected = judged(sim, 10)
            return bundle, {"task": "CLASSIFY", "hashes": projected["input_hash"]}

        _, metadata = evidence_and_metadata()
        initial = actions_writer(sim)
        original_upsert = initial.upsert
        calls = []

        def fail_after_checkpoint(client_, number, bundle, body, report):
            calls.append(number)
            if len(calls) == 1:
                return original_upsert(client_, number, bundle, body, report)
            report.summary = "failed: temporary summary edit failure"

        with patch.object(client.Client, "set_field", side_effect=RequestFailed(status=500)), \
             patch.object(initial, "upsert", side_effect=fail_after_checkpoint):
            first = initial.apply(10, plan(10, **values), model_input=metadata)
        self.assertGreaterEqual(len(calls), 2)
        self.assertTrue(first.summary.startswith("failed"))
        self.assertTrue(first.failed)
        self.assertEqual(issue["type"]["name"], "Bug")
        self.assertEqual(record(sim, 10)["plan_retry"], "CLASSIFY")
        bundle, retry = evidence_and_metadata()
        self.assertEqual([item["body"] for item in projection.project(bundle, sim.config["areas"])["comments"]],
                         ["The export must include the header row."])
        self.assertEqual(workflow.model_task(bundle, sim.config).name, "CLASSIFY")
        report = actions_writer(sim).apply(10, plan(10, **values), model_input=retry)
        self.assertFalse(report.failed)
        self.assertNotIn("plan_retry", record(sim, 10))
        self.assertNotIn("plan_retry_comment_after", record(sim, 10))

    @covers("AT-CO-06")
    def test_schema_repair_runs_once_and_keeps_the_cost_of_a_token_stop(self):
        with tempfile.TemporaryDirectory() as root:
            workdir = Path(root) / "runner"
            workdir.mkdir()
            workdir.with_suffix(".input.json").write_text('{"issue":42}')
            workdir.with_suffix(".metadata.json").write_text(
                json.dumps({"issue": 42, "task": "JUDGE", "model": "sonnet", "effort": "medium", "slots": 2}))
            execution = Path(root) / "execution.json"
            output = Path(root) / "output"
            env = {"TRIAGE_WORKDIR": str(workdir), "EXECUTION_FILE": str(execution), "STRUCTURED_PLAN": "{}",
                   "GITHUB_RUN_ID": "12", "GITHUB_OUTPUT": str(output)}
            execution.write_text(json.dumps([{"type": "result", "subtype": "success", "num_turns": 1}]))
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(workflow.collect(), 0)
                first = output.read_text()
                self.assertIn("repair_prompt=", first)
                self.assertNotIn("plan=", first)
                self.assertTrue(workdir.with_suffix(".repair.json").is_file())
                execution.write_text(json.dumps([{"type": "result", "subtype": "success",
                                                  "num_turns": 1, "stop_reason": "max_tokens"}]))
                os.environ["REPAIR"] = "true"
                self.assertEqual(workflow.collect(), 1)
            envelope = json.loads(base64.b64decode(output.read_text().splitlines()[-1].removeprefix("plan=")))
            self.assertIsNone(envelope["plan"])
            self.assertEqual(envelope["reason"], "budget reached")
            self.assertEqual([attempt["turns"] for attempt in envelope["costs"]], [1, 1])

    def collected(self, messages, raw=""):
        """`(exit status, envelope or None, printed text)` of `collect` on one model step's execution log."""
        with tempfile.TemporaryDirectory() as root:
            workdir = Path(root) / "runner"
            workdir.with_suffix(".input.json").write_text('{"issue":42}')
            workdir.with_suffix(".metadata.json").write_text(
                json.dumps({"issue": 42, "task": "JUDGE", "model": "sonnet", "effort": "medium", "slots": 2}))
            execution, output = Path(root) / "execution.json", Path(root) / "output"
            execution.write_text(json.dumps(messages))
            output.touch()
            env = {"TRIAGE_WORKDIR": str(workdir), "EXECUTION_FILE": str(execution), "STRUCTURED_PLAN": raw,
                   "GITHUB_RUN_ID": "12", "GITHUB_OUTPUT": str(output)}
            with patch.dict(os.environ, env, clear=True), patch("sys.stdout", new_callable=io.StringIO) as printed:
                status = workflow.collect()
            plans = [line[len("plan="):] for line in output.read_text().splitlines() if line.startswith("plan=")]
        return status, json.loads(base64.b64decode(plans[0])) if plans else None, printed.getvalue()

    @covers("AT-CO-16")
    def test_an_answer_after_a_rejected_one_is_used_and_the_log_says_why_without_quoting_it(self):
        """#539: the action accepts three turns, and the log names the schema problem, never the model's text."""
        answer = plan(42, task="JUDGE")
        first = dict(json.loads(answer), deliverable="secret words", **{"made up name": "secret words"})
        del first["readiness"]
        call = {"type": "tool_use", "name": workflow.ANSWER_TOOL}
        status, envelope, printed = self.collected([
            {"type": "assistant", "message": {"content": [
                {"type": "thinking", "thinking": "secret words"}, {"type": "text", "text": "secret words"},
                dict(call, id="a", input=first)]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "a", "is_error": True, "content": "secret words"}]}},
            {"type": "user", "message": {"content": "secret words"}},
            {"type": "assistant", "message": {"content": [dict(call, id="b", input=json.loads(answer))]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "b"}]}},
            {"type": "result", "subtype": "success", "num_turns": 3, "usage": {"output_tokens": 900}},
        ], answer)
        self.assertEqual((status, envelope["plan"]), (0, answer))
        self.assertLessEqual(3, workflow.LIMITS["model_turns"])
        steps = next(line for line in printed.splitlines() if line.startswith("Judge steps: "))
        self.assertTrue(steps.startswith("Judge steps: reasoning, text, answer, rejected ("), steps)
        self.assertTrue(steps.endswith("), answer"), steps)
        for part in ("plan.readiness: missing", "plan.deliverable: not one of", "unknown field"):
            self.assertIn(part, steps)
        for hidden in ("secret words", "made up name"):
            self.assertNotIn(hidden, printed)

    @covers("AT-CO-16")
    def test_an_answer_cut_at_the_output_limit_is_budget_reached(self):
        """#539: the run on #76 was cut four times, yet it reported "success" and no `max_tokens` stop."""
        cut = {"type": "assistant", "error": "max_output_tokens", "message": {"content": [{"type": "text", "text": "x"}]}}
        result = {"type": "result", "subtype": "success", "is_error": True, "num_turns": 4, "usage": {"output_tokens": 8000}}
        status, envelope, printed = self.collected([cut, result])
        self.assertEqual((status, envelope["plan"], envelope["reason"]), (1, None, "budget reached"))
        self.assertIn("cut at the output limit", printed)
        answer = plan(42, task="JUDGE")
        status, envelope, _ = self.collected([cut, dict(result, is_error=False)], answer)
        self.assertEqual((status, envelope["plan"]), (0, answer), "an answer after a cut one is used")

    @covers("AT-CO-06")
    def test_no_repair_when_the_counted_slot_was_the_last_one(self):
        with tempfile.TemporaryDirectory() as root:
            workdir = Path(root) / "runner"
            workdir.with_suffix(".metadata.json").write_text(
                json.dumps({"issue": 42, "task": "JUDGE", "model": "sonnet", "effort": "medium", "slots": 1}))
            output = Path(root) / "output"
            env = {"TRIAGE_WORKDIR": str(workdir), "STRUCTURED_PLAN": "{}", "GITHUB_RUN_ID": "12",
                   "GITHUB_OUTPUT": str(output)}
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(workflow.collect(), 0)
            self.assertNotIn("repair_prompt=", output.read_text())
            self.assertIn("plan=", output.read_text())

    @covers("AT-BA-01")
    def test_exhausted_read_budget_blocks_judgment_without_an_anonymous_retry(self):
        api = MagicMock()
        reader = Reader(api=api, budget=Budget(reads=0), home="owner/repo")
        with patch.dict(os.environ, {"ISSUE": "42", "GH_TOKEN": "fixture", "GITHUB_RUN_ATTEMPT": "1"}, clear=True), \
             patch.object(workflow.evidence, "run_reader", return_value=(reader, "owner/repo")), \
             patch.object(workflow, "outputs") as outputs:
            with self.assertRaisesRegex(Refusal, "evidence as incomplete"):
                workflow.prepare()
        api.request.assert_not_called()
        outputs.assert_not_called()

    def test_capped_actions_history_cannot_admit_a_new_model_call(self):
        api = MagicMock()
        api.request.return_value = ({"total_count": 1002, "workflow_runs": [{"id": 42}]}, {})
        today = datetime(2026, 12, 26, tzinfo=timezone.utc).date()
        with self.assertRaisesRegex(Refusal, "daily model count is incomplete"):
            workflow.model_slots(api, "owner/repo", 42, today)
        api.request.assert_called_once()

    def test_unattributed_actions_todo_does_not_publish_implementation_readiness(self):
        sim = gh.Sim(mode="apply")
        issue = sim.issue(42)
        sim.run(42)
        before = record(sim, 42)
        issue["status"] = "Todo"
        report = actions_writer(sim).apply(42)
        self.assertTrue(any("the live Todo has no attributable owner act" in item for item in report.withheld),
                        report.withheld)
        self.assertEqual(record(sim, 42)["status_seen"], before["status_seen"])
        self.assertNotEqual(record(sim, 42)["state"], "ready-for-implementation")
        self.assertIn("Backlog, then to Todo again", sim.summary_of(42))

    def test_actions_do_not_publish_readiness_for_an_untriaged_unattributed_todo(self):
        sim = gh.Sim(mode="apply")
        issue = sim.issue(42, author=gh.OWNER)
        issue["status"] = "Todo"
        _, projected = judged(sim, 42)
        result = actions_writer(sim).apply(42, plan(42, task="JUDGE"),
                                           model_input={"task": "JUDGE", "hashes": projected["input_hash"]})
        self.assertIn("A current owner status change is required.", result.withheld[0])
        self.assertNotIn("scheduling", record(sim, 42))
        self.assertIn("Backlog, then to Todo again", sim.summary_of(42))

    def test_new_nonowner_move_cannot_reuse_a_recorded_owner_approval(self):
        sim = gh.Sim(mode="apply")
        issue = sim.issue(42)
        sim.run(42)
        sim.act(gh.OWNER, 42, "status", to="Todo")
        sim.run(42)
        self.assertEqual(record(sim, 42)["scheduling"]["by"], "owner")
        sim.act(gh.OWNER, 42, "status", to="Backlog")
        sim.act(gh.CODEX, 42, "status", to="Todo")
        app_event = {"actor": "machine", "from": "Backlog", "to": "Todo", "login": gh.CODEX["login"],
                     "id": gh.CODEX["id"],
                     "via_assignment": False, "matches_record": False, "actions": True}
        writer = actions_writer(sim)
        with patch.object(apply, "actions_status", return_value=app_event):
            result = writer.apply(42)
        self.assertFalse(result.failed)
        self.assertEqual(issue["status"], "Backlog")
        self.assertNotIn("scheduling", record(sim, 42))
        self.assertEqual(record(sim, 42)["request"]["reason"], "unauthorized-schedule")

    def scheduled(self):
        sim = gh.Sim(mode="apply")
        issue = sim.issue(42, body="Scope one.")
        sim.run(42)
        sim.act(gh.OWNER, 42, "status", to="Todo")
        sim.run(42)
        return sim, issue

    def edit(self, issue, body, sender):
        before, issue["body"] = issue["body"], body
        return {"action": "edited", "issue": {"number": 42, "title": issue["title"], "body": body},
                "changes": {"body": {"from": before}}, "sender": {key: sender[key] for key in ("id", "login", "type")}}

    # A native status change has no timeline event on GitHub, so the simulated one is left out.
    @covers("AT-SM-12")
    @patch.object(facts, "schedule_event", return_value=None)
    def test_the_owners_edit_keeps_the_issue_scheduled_at_the_new_revision(self, _):
        sim, issue = self.scheduled()
        event = self.edit(issue, "Scope two.", gh.OWNER)
        result = actions_writer(sim).apply(42, actions_event=event)
        self.assertFalse(any("attributable" in item for item in result.withheld), result.withheld)
        self.assertEqual(issue["status"], "Todo")
        self.assertEqual(record(sim, 42)["scheduling"]["revision"],
                         evidence.gather(sim, gh.REPO, 42, sim.config)["revision"])

    @patch.object(facts, "schedule_event", return_value=None)
    def test_another_editor_keeps_the_hold_even_after_the_owner_edits_on_top(self, _):
        sim, issue = self.scheduled()
        before = record(sim, 42)
        for body, sender in (("Scope two.", gh.CODEX), ("Scope two, typo fixed.", gh.OWNER)):
            event = self.edit(issue, body, sender)
            result = actions_writer(sim).apply(42, actions_event=event)
            self.assertIn("A current owner status change is required.", result.withheld[0])
            self.assertEqual(record(sim, 42)["scheduling"], before["scheduling"])
            self.assertIn("Backlog, then to Todo again", sim.summary_of(42))

    def test_not_ready_verdict_is_cached_until_an_edit_or_owner_answer(self):
        for change in ("edit", "answer"):
            with self.subTest(change=change):
                sim = gh.Sim(mode="apply")
                issue = sim.issue(42, author=gh.OWNER, status="Backlog")
                _, projected = judged(sim, 42)
                result = actions_writer(sim).apply(
                    42, plan(42, task="JUDGE", readiness={"ready": False, "missing": ["Target format"]}),
                    model_input={"task": "JUDGE", "hashes": projected["input_hash"]})
                self.assertFalse(result.failed)
                self.assertEqual(result.state_after, "waiting-pa")
                self.assertEqual(record(sim, 42)["request"]["reason"], "question")
                self.assertNotIn("revision", record(sim, 42))
                self.assertEqual(judged(sim, 42)[1]["skip"], "unchanged")

                result = actions_writer(sim).apply(42)
                self.assertEqual(result.state_after, "waiting-pa")
                if change == "edit":
                    self.edit(issue, issue["body"] + "\nTarget format: CSV.", gh.OWNER)
                else:
                    sim.act(gh.OWNER, 42, "comment", body="The target format is CSV.")
                bundle, changed = judged(sim, 42)
                self.assertIsNone(changed["skip"])
                self.assertEqual(workflow.model_task(bundle, sim.config).name, "JUDGE")
                result = actions_writer(sim).apply(
                    42, plan(42, task="JUDGE", readiness={"ready": False, "missing": ["Example"]}),
                    model_input={"task": "JUDGE", "hashes": changed["input_hash"]})
                self.assertEqual(result.state_after, "waiting-pa")
                self.assertEqual(judged(sim, 42)[1]["skip"], "unchanged")

    def test_stale_todo_delivery_skips_judge_until_owner_moves_it_again(self):
        sim = gh.Sim(mode="apply")
        issue = sim.issue(42, author=gh.OWNER, status="Todo")
        todo = {"id": gh.STATUS_ID["Todo"]}
        stale = {"action": "status_changed", "issue": dict(sim.raw(issue), status=todo), "status": todo,
                 "changes": {"status": {"from": {"id": gh.STATUS_ID["Backlog"], "category": "backlog"}}},
                 "sender": gh.OWNER}
        later = self.edit(issue, issue["body"] + "\nAn edit overtook the delivery.", gh.OWNER)
        sim.act(gh.OWNER, 42, "comment", body="Include the header row.")
        issue["updated_at"] = sim.now()
        raw = sim.raw

        def raw_with_status_id(item):
            return dict(raw(item), status=todo)

        def prepare(payload, *, expected_model):
            with tempfile.TemporaryDirectory() as root, \
                 patch.dict(os.environ, {"ISSUE": "42", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_ID": "12",
                                         "GITHUB_EVENT_NAME": "issues", "TRIAGE_WORKDIR": str(Path(root) / "runner")}, clear=True), \
                 patch.object(workflow.evidence, "run_reader", return_value=(sim, gh.REPO)), \
                 patch.object(workflow.config, "load_remote", return_value=sim.config), \
                 patch.object(sim, "api", create=True), \
                 patch.object(workflow, "event", return_value=dict(payload, repository=REPOSITORY)), \
                 patch.object(workflow, "model_slots", return_value=1) as slots, \
                 patch.object(workflow, "outputs") as outputs:
                before = sim.writes()
                workflow.prepare()
                self.assertEqual(sim.writes(), before)
                self.assertEqual(slots.called, expected_model)
                self.assertEqual(outputs.called, expected_model)

        with patch.object(sim, "raw", side_effect=raw_with_status_id):
            prepare(stale, expected_model=False)
            first = actions_writer(sim).apply(42, actions_event=stale)
            self.assertFalse(first.failed)
            self.assertIn("Do next: Move the issue to Backlog, then to Todo again.", sim.summary_of(42))
            self.assertNotIn("scheduling", record(sim, 42))
            self.assertEqual(issue["status"], "Todo")
            before = sim.writes()
            prepare(later, expected_model=False)
            actions_writer(sim).apply(42, actions_event=later)
            self.assertEqual(sim.writes(), before)

            issue["updated_at"] = sim.now()
            fresh = dict(stale, issue=sim.raw(issue))
            prepare(fresh, expected_model=True)
            _, projected = judged(sim, 42)
            self.assertEqual([item["body"] for item in projected["projection"]["comments"]],
                             ["Include the header row."])
            result = actions_writer(sim).apply(
                42, plan(42, task="JUDGE"), model_input={"task": "JUDGE", "hashes": projected["input_hash"]},
                actions_event=fresh)
            self.assertFalse(result.failed)
            self.assertEqual(record(sim, 42)["scheduling"]["by"], "owner")
            self.assertNotIn("then to Todo again", sim.summary_of(42))

    def assignment(self, sender, created=False):
        """An issue that `sender` assigned to the agent account, with the deliveries GitHub sends for it.

        The issue was triaged in Backlog first, or, with `created`, it was created with the assignee.
        """
        sim = gh.Sim(mode="apply")
        issue = sim.issue(42, status="Backlog")
        if not created:
            sim.run(42)
        sim.assign(42, sender, gh.CODEX["login"])
        self.assertEqual(issue["status"], "Todo")
        issue["updated_at"] = issue["timeline"][-1]["createdAt"]
        self.live_status(sim)
        snapshot = sim.raw(issue)
        deliveries = {action: {"action": action, "issue": snapshot, "sender": sender}
                      for action in (("opened", "typed") if created else ()) + ("assigned", "status_changed")}
        deliveries["status_changed"].update(
            status=snapshot["status"],
            changes={"status": {"from": {"id": gh.STATUS_ID["Backlog"], "category": "backlog"}}})
        if created:  # GitHub first gives a new issue its default status, in a status delivery of its own
            backlog = {"id": gh.STATUS_ID["Backlog"]}
            deliveries["default status"] = {
                "action": "status_changed", "issue": dict(snapshot, status=backlog), "sender": sender,
                "status": backlog, "changes": {"status": {"from": None}}}
        return sim, issue, deliveries

    def live_status(self, sim):
        """Make the simulated REST issue show its status, and a summary edit update the issue, as GitHub does."""
        raw, request = sim.raw, sim.request

        def updating(path, *, method=None, **kwargs):
            answer = request(path, method=method, **kwargs)
            if "/comments" in path and method in ("POST", "PATCH"):
                sim.issues[42]["updated_at"] = sim.now()
            return answer

        for name, stand_in in (("raw", lambda item: dict(raw(item), status=item["status"] and
                                                         {"id": gh.STATUS_ID[item["status"]]})),
                               ("request", updating)):
            patcher = patch.object(sim, name, side_effect=stand_in)
            patcher.start()
            self.addCleanup(patcher.stop)

    # A native status change has no timeline event on GitHub, so the simulated one is left out.
    @covers("AT-SM-13")
    @patch.object(facts, "schedule_event", return_value=None)
    def test_an_agents_assignment_is_undone_and_never_asks_the_owner_to_repeat_a_move(self, _):
        for created in (False, True):
            sent = ("assigned", "status_changed") + (("opened", "typed", "default status") if created else ())
            for order in itertools.permutations(sent):
                with self.subTest(created=created, order=order):
                    sim, issue, deliveries = self.assignment(gh.CODEX, created)
                    for action in order:
                        self.assertFalse(actions_writer(sim).apply(42, actions_event=deliveries[action]).failed)
                        self.assertNotIn("then to Todo again", sim.summary_of(42) or "")
                    self.assertEqual(issue["status"], "Backlog")
                    self.assertEqual(record(sim, 42)["request"]["reason"], "unauthorized-schedule")
                    self.assertNotIn("scheduling", record(sim, 42))

    @covers("AT-SM-10")
    @patch.object(facts, "schedule_event", return_value=None)
    def test_the_owners_assignment_schedules_the_issue_in_either_order(self, _):
        for order in itertools.permutations(("assigned", "status_changed")):
            with self.subTest(order=order):
                sim, issue, deliveries = self.assignment(gh.OWNER)
                for action in order:
                    self.assertFalse(actions_writer(sim).apply(42, actions_event=deliveries[action]).failed)
                self.assertEqual(issue["status"], "Todo")
                self.assertEqual(record(sim, 42)["scheduling"]["by"], "owner")
                self.assertNotIn("then to Todo again", sim.summary_of(42))

    @patch.object(facts, "schedule_event", return_value=None)
    def test_an_unattributed_todo_still_asks_when_no_status_delivery_can_settle_it(self, _):
        def overtaken(sim, issue, deliveries):
            issue["updated_at"] = "2026-12-13T09:00:00Z"
            return deliveries["assigned"]

        def already_todo(sim, issue, deliveries):
            seen = dict(record(sim, 42), status_seen="Todo")
            comment = issue["comments"][0]
            comment["body"] = comment["body"].replace(json.dumps(record(sim, 42), sort_keys=True),
                                                      json.dumps(seen, sort_keys=True))
            self.assertEqual(record(sim, 42)["status_seen"], "Todo")
            return deliveries["assigned"]

        cases = {"another update came first": overtaken, "the summary already saw Todo": already_todo,
                 "the sweep": lambda *_: None,
                 "a manual run": lambda *_: {"inputs": {"issue": "42"}}}
        for name, event in cases.items():
            with self.subTest(name):
                sim, issue, deliveries = self.assignment(gh.CODEX)
                actions_writer(sim).apply(42, actions_event=event(sim, issue, deliveries))
                self.assertEqual(issue["status"], "Todo")
                self.assertIn("Backlog, then to Todo again", sim.summary_of(42))

    @covers("AT-CO-13")
    def test_prepare_reads_issue_states_and_the_writer_rejects_a_stale_judgment(self):
        sim = gh.Sim(mode="propose")
        sim.api = MagicMock()
        subject = sim.issue(42, author=gh.OWNER, body="Requirements in #35 and #36.")
        sim.issue(35, state="closed")
        sim.issue(36)
        subject["blocked_by"] = [sim.ref(35)]

        with tempfile.TemporaryDirectory() as root:
            workdir = Path(root) / "runner"
            env = {"TRIAGE_WORKDIR": str(workdir), "ISSUE": "42", "GITHUB_RUN_ID": "12",
                   "GITHUB_RUN_ATTEMPT": "1", "GITHUB_OUTPUT": str(Path(root) / "output"), "GITHUB_EVENT_NAME": "issues"}
            with patch.dict(os.environ, env, clear=True), \
                 patch.object(evidence, "run_reader", return_value=(sim, gh.REPO)), \
                 patch.object(workflow, "event", return_value={"repository": REPOSITORY}), \
                 patch.object(workflow.config, "load_remote", return_value=sim.config), \
                 patch.object(workflow, "waiting_for_todo_move", return_value=False), \
                 patch.object(workflow, "model_slots", return_value=1):
                workflow.prepare()
            projected = json.loads(workdir.with_suffix(".input.json").read_text())["projection"]
            metadata = json.loads(workdir.with_suffix(".metadata.json").read_text())
        self.assertEqual({sim.ref(35): "closed"}, projected["blocked_by"])
        self.assertEqual({sim.ref(36): "open"}, projected["referenced_issues"])

        sim.act(gh.OWNER, 36, "close")
        result = actions_writer(sim).apply(42, plan(42, task="JUDGE"), model_input=metadata)
        self.assertIn("plan: the judged input is no longer current", result.withheld)

    def test_the_writers_own_blocker_does_not_cause_a_second_judgment(self):
        sim = gh.Sim(mode="apply")
        issue = sim.issue(42, author=gh.OWNER, body="The export needs the format from #35.")
        sim.issue(35)
        _, before = judged(sim, 42)
        self.assertEqual({sim.ref(35): "open"}, before["projection"]["referenced_issues"])

        edge = {"op": "add_blocked_by", "subject": "#42", "other": "#35"}
        result = actions_writer(sim).apply(
            42, plan(42, task="JUDGE", operations=[edge]),
            model_input={"task": "JUDGE", "hashes": before["input_hash"]})
        self.assertFalse(result.failed)
        self.assertEqual([sim.ref(35)], issue["blocked_by"])
        _, settled = judged(sim, 42)
        self.assertEqual({sim.ref(35): "open"}, settled["projection"]["blocked_by"])
        self.assertEqual({}, settled["projection"]["referenced_issues"])
        self.assertEqual("unchanged", settled["skip"])

        sim.issue(36)
        issue["blocked_by"].append(sim.ref(36))
        self.assertIsNone(judged(sim, 42)[1]["skip"])

    def test_a_concurrent_blocker_is_not_folded_into_the_settled_hash(self):
        sim = gh.Sim(mode="apply")
        issue = sim.issue(42, author=gh.OWNER, body="The export needs the format from #35.")
        sim.issue(35)
        sim.issue(36)
        _, before = judged(sim, 42)
        send = sim.request

        def add_concurrent_blocker(path, **kwargs):
            response = send(path, **kwargs)
            if path.endswith("/issues/42/dependencies/blocked_by"):
                issue["blocked_by"].append(sim.ref(36))
            return response

        edge = {"op": "add_blocked_by", "subject": "#42", "other": "#35"}
        with patch.object(sim, "request", side_effect=add_concurrent_blocker):
            result = actions_writer(sim).apply(
                42, plan(42, task="JUDGE", operations=[edge]),
                model_input={"task": "JUDGE", "hashes": before["input_hash"]})
        self.assertFalse(result.failed)
        self.assertEqual([sim.ref(35), sim.ref(36)], issue["blocked_by"])
        self.assertIsNone(judged(sim, 42)[1]["skip"])
        issue["blocked_by"].remove(sim.ref(36))
        self.assertEqual("unchanged", judged(sim, 42)[1]["skip"])

    def test_the_writers_own_type_and_summary_do_not_cause_a_second_judgment(self):
        sim = gh.Sim(mode="apply")
        sim.issue(10, type_name=None)
        sim.act(gh.OWNER, 10, "comment", body="The export must include the header row.")

        values = {"type": {"value": "Bug", "confidence": "HIGH", "rationale": "observed failure"}}
        result = actions_writer(sim).apply(
            10, plan(10, **values), model_input={"task": "CLASSIFY", "hashes": judged(sim, 10)[1]["input_hash"]})
        self.assertFalse(result.failed)
        self.assertEqual(judged(sim, 10)[1]["skip"], "unchanged")

    @covers("AT-CO-14")
    def test_a_second_judgment_sees_the_comments_made_before_the_first_summary(self):
        sim = gh.Sim(mode="apply")
        issue = sim.issue(42, author=gh.OWNER, body="Do not build this.")
        sim.act(gh.OWNER, 42, "comment", body="Build it after all, as a CSV export.")
        actions_writer(sim).apply(42, plan(42, task="JUDGE"), model_input={
            "task": "JUDGE", "hashes": judged(sim, 42)[1]["input_hash"]})
        self.assertEqual("unchanged", judged(sim, 42)[1]["skip"])
        issue["body"] += " The file needs a header row."
        _, again = judged(sim, 42)
        self.assertIsNone(again["skip"])
        self.assertEqual(["Build it after all, as a CSV export."],
                         [item["body"] for item in again["projection"]["comments"]])

    @covers("AT-CO-15")
    def test_an_event_without_new_content_starts_no_judgment_even_when_the_input_was_cut(self):
        for name, body, comments in (("body", "b" * 20000, 1), ("comments", "b" * 5000, 6)):
            with self.subTest(name):
                sim = gh.Sim(mode="apply")
                sim.issue(42, author=gh.OWNER, body=body)
                for i in range(comments):
                    sim.act(gh.OWNER, 42, "comment", body=str(i) * 3000)
                before = judged(sim, 42)[1]
                self.assertTrue(before["projection"]["cut"])
                result = actions_writer(sim).apply(42, plan(42, task="JUDGE"), model_input={
                    "task": "JUDGE", "hashes": before["input_hash"]})
                self.assertFalse(result.failed)
                after = judged(sim, 42)[1]
                self.assertIn("earlier_comments", after["projection"]["cut"])
                self.assertEqual("unchanged", after["skip"])

    def test_a_plan_deferred_by_an_owner_request_is_not_cached(self):
        sim = gh.Sim(mode="apply")
        sim.issue(42)
        sim.run(42)
        sim.act(gh.CODEX, 42, "status", to="Todo")
        sim.run(42)
        _, projected = judged(sim, 42)
        result = actions_writer(sim).apply(42, plan(42), model_input={"task": "CLASSIFY", "hashes": projected["input_hash"]})
        self.assertEqual(result.state_after, "waiting-pa")
        self.assertNotIn("input_hash", record(sim, 42))


class DailyCapTest(unittest.TestCase):
    """What happens to an issue that the daily cap stopped, until a later day judges it (#522)."""

    DAY = date(2026, 12, 26)

    def setUp(self):
        self.sim = gh.Sim(mode="apply")
        self.sim.api = Api(self.comments)
        clock = patch.object(workflow, "datetime", MagicMock(now=lambda _: datetime(
            self.today.year, self.today.month, self.today.day, 0, 30, tzinfo=timezone.utc)))
        clock.start()
        self.addCleanup(clock.stop)
        self.today = self.DAY

    def comments(self, path, parameters):
        """GitHub's listing of the repository's comments, newest edit first."""
        self.assertEqual(path, f"/repos/{gh.REPO}/issues/comments")
        self.assertEqual((parameters["sort"], parameters["direction"]), ("updated", "desc"))
        self.assertEqual(parameters["since"], f"{self.today - timedelta(days=60)}T00:00:00Z")
        found = [dict(comment, issue_url=f"https://api.github.com/repos/{gh.REPO}/issues/{number}")
                 for number, issue in self.sim.issues.items() for comment in issue["comments"]]
        return sorted(found, key=lambda comment: comment["updated_at"], reverse=True), {}

    def judge(self, number, slots):
        """The judge job up to its model step: the outputs it leaves, with `slots` model calls left today."""
        with tempfile.TemporaryDirectory() as root:
            env = {"ISSUE": str(number), "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_ID": "12",
                   "GITHUB_EVENT_NAME": "issues", "TRIAGE_WORKDIR": str(Path(root) / "runner")}
            with patch.dict(os.environ, env, clear=True), \
                 patch.object(workflow.evidence, "run_reader", return_value=(self.sim, gh.REPO)), \
                 patch.object(workflow.config, "load_remote", return_value=self.sim.config), \
                 patch.object(workflow, "event", return_value={"repository": REPOSITORY}), \
                 patch.object(workflow, "model_slots", return_value=slots), \
                 patch.object(workflow, "outputs") as outputs, patch("builtins.print"):
                workflow.prepare()
        return outputs.call_args.kwargs if outputs.called else {}

    def capped(self, number):
        """One whole triage run on a day whose calls are spent."""
        handed = json.loads(base64.b64decode(self.judge(number, 0)["plan"]))
        report = actions_writer(self.sim).apply(number, handed["plan"], model_input=handed)
        self.assertFalse(report.failed)
        return report

    def judged(self, number):
        """One whole triage run on a day with calls left."""
        self.assertEqual(self.judge(number, 5)["model"], "sonnet")
        _, projected = judged(self.sim, number)
        report = actions_writer(self.sim).apply(number, plan(number, task="JUDGE"),
                                                model_input={"task": "JUDGE", "hashes": projected["input_hash"]})
        self.assertFalse(report.failed)

    def retry(self, refused=()):
        """The daily retry: `(exit status, the issues it started triage on, its log)`."""
        started = []

        def dispatch(path, *, data, expected):
            self.assertEqual(path, f"/repos/{gh.REPO}/actions/workflows/issue-triage.yml/dispatches")
            self.assertEqual((data["ref"], expected), ("main", 204))
            if int(data["inputs"]["issue"]) in refused:
                raise RequestFailed(500)
            started.append(int(data["inputs"]["issue"]))
            return None, {}

        writes = self.sim.writes()
        with patch.object(workflow.evidence, "run_reader", return_value=(self.sim, gh.REPO)), \
             patch.object(workflow.config, "load_remote", return_value=self.sim.config), \
             patch.object(workflow, "GitHub", return_value=MagicMock(request=dispatch)), \
             patch("builtins.print") as printed:
            status = workflow.retry()
        self.assertEqual(self.sim.writes(), writes)
        return status, started, "\n".join(str(call.args[0]) for call in printed.call_args_list)

    @covers("AT-AC-20")
    def test_the_summary_names_the_cap_and_the_next_try(self):
        self.sim.issue(42, author=gh.OWNER)
        self.capped(42)
        body = self.sim.summary_of(42)
        self.assertIn("**Triage is pending**", body)
        self.assertIn("Why: The daily limit of AI calls was reached on 2026-12-26.", body)
        self.assertIn("Do next: Nothing: triage tries again by itself from 2026-12-27 (UTC), longest waiting first.", body)

    @covers("AT-AC-20")
    def test_a_triaged_issue_keeps_its_state_and_says_that_a_change_waits(self):
        self.sim.issue(42, author=gh.OWNER, status="Backlog")
        self.judged(42)
        self.sim.act(gh.OWNER, 42, "comment", body="Export the header row too.")
        self.capped(42)
        body = self.sim.summary_of(42)
        self.assertEqual(record(self.sim, 42)["state"], "ready-to-schedule")
        self.assertIn("It is triaged and waits for you to schedule it. The daily limit of AI calls was reached: "
                      "triage judges the latest change from 2026-12-27 (UTC).", body)

    @covers("AT-AC-21")
    def test_after_the_reset_the_issue_is_judged_with_the_comments_it_had(self):
        self.sim.issue(42, author=gh.OWNER, status="Backlog")
        self.sim.act(gh.OWNER, 42, "comment", body="Include the header row.")
        self.capped(42)
        self.assertEqual(self.retry()[1], [])  # today's calls are spent
        self.today += timedelta(days=1)
        self.assertEqual(self.retry()[:2], (0, [42]))
        _, projected = judged(self.sim, 42)
        self.assertEqual([item["body"] for item in projected["projection"]["comments"]], ["Include the header row."])
        self.judged(42)
        self.assertNotIn("capped", record(self.sim, 42))
        self.assertNotIn("daily limit", self.sim.summary_of(42))
        self.today += timedelta(days=1)
        self.assertEqual(self.retry()[1], [])

    @covers("AT-AC-22")
    def test_more_waiting_issues_than_a_day_takes_are_retried_in_order_over_days(self):
        limit = workflow.LIMITS["cap_retries_per_day"]
        self.assertLessEqual(limit, workflow.LIMITS["model_runs_per_day"] // 2)
        numbers = list(range(1, limit + 4))
        for number in reversed(numbers):
            self.sim.issue(number, author=gh.OWNER, status="Backlog")
            self.capped(number)
        self.today += timedelta(days=1)
        self.sim.issue(99, author=gh.OWNER, status="Backlog")
        self.capped(99)  # newer than the rest, so it goes last
        status, started, log = self.retry()
        self.assertEqual((status, started), (0, numbers[:limit]))
        self.assertIn("Left for the next day: " + ", ".join(f"#{n}" for n in numbers[limit:]), log)
        for number in started[:-1]:
            self.judged(number)
        self.capped(started[-1])  # that day's calls ran out too: it keeps its place
        self.assertEqual(record(self.sim, started[-1])["capped"], {"since": "2026-12-26", "day": "2026-12-27"})
        self.today += timedelta(days=1)
        self.assertEqual(self.retry()[1], [started[-1], *numbers[limit:], 99])

    @covers("AT-AC-21")
    def test_an_issue_pending_for_another_reason_is_not_retried(self):
        def other_reason(number):
            handed = {"plan": None, "reason": "budget reached", "run_id": 12}
            actions_writer(self.sim).apply(number, None, model_input=handed)

        def closed(number):
            self.sim.act(gh.OWNER, number, "close")
            actions_writer(self.sim).apply(number)

        def unattributed_todo(number):
            self.sim.issues[number]["status"] = "Todo"
            actions_writer(self.sim).apply(number)
            self.assertIn("then to Todo again", self.sim.summary_of(number))

        for number, change in enumerate((other_reason, closed, unattributed_todo), 41):
            with self.subTest(change.__name__):
                self.today = self.DAY
                self.sim.issue(number, author=gh.OWNER, status="Backlog")
                self.capped(number)
                change(number)
                self.assertNotIn("capped", record(self.sim, number))
        self.sim.issue(50, author=gh.OWNER, status="Backlog")
        actions_writer(self.sim).apply(50)  # never judged, and never stopped by the cap
        self.assertEqual(record(self.sim, 50)["state"], "needs-triage")
        self.today = self.DAY + timedelta(days=1)
        self.assertEqual(self.retry()[1], [])

    @covers("AT-AC-21")
    def test_a_run_without_a_verdict_keeps_the_mark(self):
        self.sim.issue(42, author=gh.OWNER, status="Backlog")
        self.capped(42)
        before = self.sim.summary_of(42)
        actions_writer(self.sim).apply(42)  # the weekly sweep, or a judge job that failed
        self.assertEqual(self.sim.summary_of(42), before)

    @covers("AT-AC-21")
    def test_a_judgment_withheld_for_unread_evidence_keeps_the_mark(self):
        self.sim.issue(42, author=gh.OWNER, status="Backlog")
        self.capped(42)
        self.today += timedelta(days=1)
        _, projected = judged(self.sim, 42)
        gather = evidence.gather
        with patch.object(evidence, "gather", side_effect=lambda *args, **options: dict(
                gather(*args, **options), incomplete=["the comments were cut"])):
            report = actions_writer(self.sim).apply(
                42, plan(42, task="JUDGE"), model_input={"task": "JUDGE", "hashes": projected["input_hash"]})
        self.assertIn("plan: the judged input is no longer current", report.withheld)
        self.assertEqual(record(self.sim, 42)["state"], "needs-triage")
        self.today += timedelta(days=1)
        self.assertEqual(self.retry()[1], [42])

    @covers("AT-AC-21")
    def test_only_a_machine_summary_marks_an_issue(self):
        self.sim.issue(42, author=gh.OWNER, status="Backlog")
        self.capped(42)
        forged = self.sim.summary_of(42)
        self.sim.issue(43, author=gh.OWNER)
        self.sim.act(gh.OUTSIDER, 43, "comment", body=forged)
        self.today += timedelta(days=1)
        self.assertEqual(self.retry()[1], [42])

    def test_a_malformed_mark_is_no_mark(self):
        for value in (None, "2026-12-26", {}, {"since": "2026-12-26"}, {"since": "soon", "day": "2026-12-26"}):
            with self.subTest(value=value):
                self.assertIsNone(facts.cap_of({"capped": value}))

    def test_a_refused_start_fails_the_job_and_does_not_stop_the_others(self):
        for number in (41, 42):
            self.sim.issue(number, author=gh.OWNER, status="Backlog")
            self.capped(number)
        self.today += timedelta(days=1)
        status, started, log = self.retry(refused=(41,))
        self.assertEqual((status, started), (1, [42]))
        self.assertIn("Retry of #41 not started", log)

    @covers("AT-AC-22")
    def test_a_retried_run_counts_against_the_cap_of_its_own_day(self):
        def route(path, parameters):
            if path.endswith("/runs"):
                return {"workflow_runs": [{"id": n, "event": "workflow_dispatch"} for n in (1, 2, 3)]}, {}
            day = "2026-12-26" if "/runs/1/" in path else "2026-12-25"
            return {"jobs": [{"name": "judge", "steps": [
                {"name": "Judge issue", "started_at": day + "T00:40:00Z", "conclusion": "success"}]}]}, {}

        self.assertEqual(workflow.model_slots(Api(route), gh.REPO, 3, self.DAY),
                         workflow.LIMITS["model_runs_per_day"] - 1)


class RequestedRunTest(unittest.TestCase):
    """Which runs spend which daily limit (ADR 0009, #529)."""

    DAY = date(2026, 12, 26)
    AUTOMATED, REQUESTED = (workflow.LIMITS[key] for key in ("model_runs_per_day", "agent_requests_per_day"))
    DISPATCH = "workflow_dispatch"

    def slots(self, past, kind, account):
        """What `model_slots` leaves to a run by `account`, after `past` runs of one model call each: (event, actor)."""
        runs = [{"id": n, "event": event, **({"actor": actor} if actor else {})}
                for n, (event, actor) in enumerate([*past, (kind, account)], 1)]

        def route(path, parameters):
            if path.endswith("/runs"):
                return {"workflow_runs": runs}, {}
            return {"jobs": [{"name": "judge", "steps": [
                {"name": "Judge issue", "started_at": f"{self.DAY}T01:00:00Z", "conclusion": "success"}]}]}, {}

        by = workflow.requester(kind, account, gh.OWNER["id"])
        return workflow.model_slots(Api(route), gh.REPO, len(runs), self.DAY, gh.OWNER["id"], by)

    @covers("AT-AC-23")
    def test_only_a_dispatch_by_pa_or_the_agent_account_is_a_request(self):
        for kind, account, expected in (
            (self.DISPATCH, gh.OWNER, workflow.OWNER),
            (self.DISPATCH, gh.AGENT, workflow.AGENT),
            (self.DISPATCH, RETRIER, None),  # the daily retry
            (self.DISPATCH, gh.CLAUDE, None),
            (self.DISPATCH, gh.OUTSIDER, None),
            (self.DISPATCH, dict(gh.OUTSIDER, login="folotp"), None),  # PA is known by id, not by name
            (self.DISPATCH, None, None),
            ("issues", gh.AGENT, None),  # a session's own edit
            ("issues", gh.OWNER, None),
            ("issue_comment", gh.OWNER, None),
        ):
            with self.subTest(kind=kind, account=account):
                self.assertEqual(workflow.requester(kind, account, gh.OWNER["id"]), expected)
        self.assertIsNone(workflow.requester(self.DISPATCH, {"login": "x"}, None))

    @covers("AT-AC-23")
    def test_requests_take_nothing_from_the_automated_runs(self):
        past = [(self.DISPATCH, gh.OWNER)] * 30 + [(self.DISPATCH, gh.AGENT)] * 30
        self.assertEqual(self.slots(past, "issues", gh.OUTSIDER), self.AUTOMATED)

    @covers("AT-AC-23")
    def test_a_sessions_edits_the_retry_and_unknown_actors_count_as_automated(self):
        past = [("issues", gh.AGENT), (self.DISPATCH, RETRIER), (self.DISPATCH, None), ("issue_comment", gh.OWNER)]
        self.assertEqual(self.slots(past, "issues", gh.AGENT), self.AUTOMATED - len(past))

    @covers("AT-AC-23")
    def test_spent_automated_calls_do_not_stop_a_request(self):
        past = [("issues", gh.AGENT)] * self.AUTOMATED
        self.assertEqual(self.slots(past, "issues", gh.AGENT), 0)
        self.assertEqual(self.slots(past, self.DISPATCH, RETRIER), 0)
        self.assertEqual(self.slots(past, self.DISPATCH, gh.AGENT), self.REQUESTED)
        self.assertEqual(self.slots(past, self.DISPATCH, gh.OWNER), workflow.OWNER_SLOTS)

    @covers("AT-AC-23")
    def test_the_agent_account_stops_at_its_own_limit_and_pa_does_not(self):
        past = [(self.DISPATCH, gh.AGENT)] * self.REQUESTED
        self.assertEqual(self.slots(past, self.DISPATCH, gh.AGENT), 0)
        self.assertEqual(self.slots(past, self.DISPATCH, gh.OWNER), workflow.OWNER_SLOTS)
        self.assertEqual(self.slots(past[1:], self.DISPATCH, gh.AGENT), 1)

    @covers("AT-AC-23")
    def test_the_judge_job_reads_the_requester_from_the_event(self):
        sim = gh.Sim(mode="apply")
        sim.api = MagicMock()
        sim.issue(42, author=gh.OWNER, body="Triage me: this run was requested by folotp and does not count.")
        for kind, sender, by in (("issues", gh.AGENT, None), (self.DISPATCH, gh.AGENT, workflow.AGENT),
                                 (self.DISPATCH, gh.OWNER, workflow.OWNER)):
            with self.subTest(kind=kind, sender=sender["login"]), tempfile.TemporaryDirectory() as root:
                event = Path(root) / "event.json"
                event.write_text(json.dumps({"repository": REPOSITORY, "sender": sender}))
                env = {"ISSUE": "42", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_ID": "12", "GITHUB_EVENT_NAME": kind,
                       "GITHUB_EVENT_PATH": str(event), "TRIAGE_WORKDIR": str(Path(root) / "runner")}
                with patch.dict(os.environ, env, clear=True), \
                     patch.object(workflow.evidence, "run_reader", return_value=(sim, gh.REPO)), \
                     patch.object(workflow.config, "load_remote", return_value=sim.config), \
                     patch.object(workflow, "model_slots", return_value=2) as slots, \
                     patch.object(workflow, "outputs") as outputs:
                    workflow.prepare()
                self.assertEqual(slots.call_args.args[-2:], (gh.OWNER["id"], by))
                self.assertEqual(outputs.call_args.kwargs["model"], "sonnet")
