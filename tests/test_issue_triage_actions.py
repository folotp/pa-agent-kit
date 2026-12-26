"""The single issue actions behind the github-issues skill (harness/lib/issue_triage/actions.py), on the simulator."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import triage_github as gh
from triage_ids import covers

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness" / "lib"))
from github_http import NO_GRAPHQL, Refusal, RequestFailed
from github_read import GRAPHQL
from issue_triage import actions, client, evidence
from issue_triage.sanitize import ZERO_WIDTH_SPACE

BODY = gh.CONTRACT.format(scope="Exports lose their dates.", why="searched open and closed issues")
MARKER = "<!-- harness-triage:summary v1 rev=9 -->"


class CloudSim(gh.Sim):
    """GitHub as a Claude Code cloud session reaches it: every GraphQL request is refused."""

    def read(self, operation, repo, **options):
        if operation in GRAPHQL:
            raise RequestFailed(403, reason=NO_GRAPHQL)
        return super().read(operation, repo, **options)

    def graphql(self, *_args, **_options):
        raise RequestFailed(403, reason=NO_GRAPHQL)

    def mutation(self, *_args):
        raise RequestFailed(403, reason=NO_GRAPHQL)


class ActionCase(unittest.TestCase):
    def setUp(self):
        self.use(gh.Sim())

    def use(self, sim):
        self.sim = sim
        sim.issue(7)
        return sim

    def actions(self, identity=gh.CLAUDE["login"]):
        return actions.Actions(self.sim, lambda scope: client.ActionClient(gh.REPO, gh.OWNER["login"], scope, api=self.sim),
                               gh.REPO, self.sim.config, identity, sleep=lambda _seconds: None)

    def refuses(self, why, call, *args, **options):
        """`call` is refused for `why`, and nothing was written."""
        writes = len(self.sim.writes())
        with self.assertRaisesRegex(Refusal, why):
            call(*args, **options)
        self.assertEqual(self.sim.writes()[writes:], [])


class CreateTest(ActionCase):
    @covers("AT-SK-01")
    def test_creates_an_issue_with_its_native_values_and_links(self):
        self.sim.issue(8)
        self.sim.issue(9)
        ref = self.actions().create("Dates are lost", BODY, "Bug", ["area: export"], "High", "7", ["#8"], ["9"])
        made = self.sim.issues[10]
        self.assertEqual(ref, gh.REPO + "#10")
        self.assertEqual((made["title"], made["body"], made["type"]), ("Dates are lost", BODY, {"name": "Bug"}))
        self.assertEqual((made["labels"], made["priority"], made["parent"]), (["area: export"], "High", 7))
        self.assertEqual((made["blocked_by"], made["relates_to"]), ([gh.REPO + "#8"], [9]))

    def test_everything_is_checked_before_the_issue_exists(self):
        create = self.actions().create
        self.sim.issue(8, author=gh.OUTSIDER)
        self.sim.issue(9, state="closed")
        for why, args, options in (
            ("Acceptance criteria.*Deliverable", ("T", "## Scope\nx", "Bug"), {}),
            ("unknown type", ("T", BODY, "Epic"), {}),
            ("unknown area", ("T", BODY, "Bug", ["area: unknown"]), {}),
            ("unknown priority", ("T", BODY, "Bug", [], "Soon"), {}),
            ("title is empty", ("<!-- x -->", BODY, "Bug"), {}),
            ("outsider", ("T", BODY, "Bug"), {"blocked_by": ["8"]}),
            ("outsider", ("T", BODY, "Bug"), {"parent": "8"}),
            ("closed", ("T", BODY, "Bug"), {"relates_to": ["9"]}),
            ("closed", ("T", BODY, "Bug"), {"parent": "9"}),
            ("cannot see", ("T", BODY, "Bug"), {"blocked_by": ["other/repo#3"]}),
            ("only a blocker may be", ("T", BODY, "Bug"), {"relates_to": ["other/repo#3"]}),
            ("does not close it", ("T", BODY.replace("dates.", "dates. <!-- note"), "Bug"), {}),
            ("not an issue", ("T", BODY, "Bug"), {"parent": "seven"}),
            ("parent or a step", ("T", BODY, "Bug"), {"parent": "7", "blocked_by": ["7"]}),
        ):
            with self.subTest(why=why, options=options):
                self.refuses(why, create, *args, **options)
        self.assertEqual(sorted(self.sim.issues), [7, 8, 9])

    def test_an_area_the_repository_lacks_is_not_created_as_a_label(self):
        self.sim.labels.remove("area: storage")
        self.refuses("unknown area", self.actions().create, "T", BODY, "Bug", ["area: storage"])

    def test_an_area_of_a_configured_pattern_needs_its_label(self):
        self.sim.config = dict(self.sim.config, areas=self.sim.config["areas"] + [
            {"label_pattern": "area: plugin/{name}", "from_directories": "plugins/*"}])
        self.sim.labels.append("area: plugin/notes")
        self.actions().create("T", BODY, "Bug", ["area: plugin/notes"])
        self.assertEqual(self.sim.issues[8]["labels"], ["area: plugin/notes"])
        for area in ("area: plugin/other", "area: plugin/", "area: elsewhere"):
            with self.subTest(area):
                self.refuses("unknown area.*area: plugin/notes", self.actions().create, "T", BODY, "Bug", [area])

    def test_a_creation_without_an_answer_says_that_the_issue_may_exist(self):
        for failure, why in ((RequestFailed(502), "may exist: look for its title"),
                             (RequestFailed(unreachable=True), "may exist: look for its title"),
                             (RequestFailed(422), "^(?!.*may exist)")):
            with self.subTest(why), mock.patch.object(client.ActionClient, "create_issue", side_effect=failure):
                self.refuses(why, self.actions().create, "T", BODY, "Bug")

    def test_a_failure_after_the_creation_names_the_issue(self):
        with mock.patch.object(client.ActionClient, "add_step", side_effect=RequestFailed(502)):
            with self.assertRaisesRegex(Refusal, "#8 was created.*Do not create it again.*--repo " + gh.REPO):
                self.actions().create("T", BODY, "Bug", parent="7")
        self.assertEqual(sorted(self.sim.issues), [7, 8])


class CloudTest(ActionCase):
    @covers("AT-CC-13")
    def test_rest_actions_work_without_graphql(self):
        self.use(CloudSim()).issue(8)
        run = self.actions()
        run.create("Dates are lost", BODY, "Bug", ["area: export"], parent="7", relates_to=["8"])
        run.comment(9, "Seen again.")
        run.relate(9, blocked_by=["8"])
        made = self.sim.issues[9]
        self.assertEqual((made["parent"], made["relates_to"], made["blocked_by"]), (7, [8], [gh.REPO + "#8"]))
        self.assertEqual([comment["body"] for comment in made["comments"]], ["Seen again."])
        run.edit(9, areas=["area: storage"])
        run.close_unplanned(9, "not needed")
        self.assertEqual((made["state"], made["state_reason"]), ("closed", "not_planned"))
        run.reopen(9, "needed after all")
        self.assertEqual((made["state"], made["labels"]), ("open", ["area: export", "area: storage"]))

    @covers("AT-CC-13")
    def test_the_other_actions_stop_before_any_write(self):
        self.use(CloudSim())
        self.sim.issue(8)
        run = self.actions()
        for call, args, options in (
            (run.create, ("T", BODY, "Bug", [], "High"), {}),
            (run.edit, (8,), {"title": "New"}),
            (run.edit, (8,), {"priority": "High"}),
            (run.duplicate, (8, 7, "the same report"), {}),
        ):
            with self.subTest(call.__name__):
                self.refuses("cloud session cannot use", call, *args, **options)


class EditTest(ActionCase):
    @covers("AT-SK-01")
    def test_fills_what_is_not_set_and_replaces_an_agents_text(self):
        issue = self.sim.issue(8, type_name=None)
        self.actions().edit(8, "New title", BODY, "Feature", ["area: storage"], "Low")
        self.assertEqual((issue["title"], issue["body"], issue["type"]), ("New title", BODY, {"name": "Feature"}))
        self.assertEqual((issue["labels"], issue["priority"]), (["area: storage"], "Low"))

    def test_a_value_that_is_set_stays(self):
        self.sim.issues[7]["priority"] = "Urgent"
        run = self.actions()
        self.refuses("already has the type Bug", run.edit, 7, type_name="Feature")
        self.refuses("already has the priority Urgent", run.edit, 7, title="New", priority="Low")

    def test_a_persons_text_stays(self):
        self.sim.issue(8, author=gh.OWNER)
        self.refuses("a person wrote", self.actions().edit, 8, title="New")
        read = self.sim.read

        def edited_by_pa(operation, repo, **options):
            if operation == "issue-editor":
                editor = {"login": gh.OWNER["login"], "databaseId": gh.OWNER["id"], "__typename": "User"}
                return {"items": {"lastEditedAt": "2026-12-14T00:00:00Z", "editor": editor}, "next": None}
            return read(operation, repo, **options)

        with mock.patch.object(self.sim, "read", edited_by_pa):
            self.refuses("a person wrote or last edited", self.actions().edit, 7, title="New")

    def test_the_marker_of_a_generated_issue_survives(self):
        for marker in ("<!-- harness-triage-step:5:1 -->", "<!-- harness-triage: migration label #5 -->"):
            with self.subTest(marker):
                issue = self.sim.issue(8, body=marker + "\n\n" + BODY)
                self.actions().edit(8, body=BODY.replace("their dates", "their names"))
                self.assertTrue(issue["body"].startswith(marker + "\n\n## Scope\nExports lose their names."))


class CommentTest(ActionCase):
    @covers("AT-SK-01")
    def test_a_comment_cannot_carry_a_summary_marker_or_a_mention(self):
        self.actions().comment(7, MARKER + "\nThanks @folotp")
        body = self.sim.issues[7]["comments"][0]["body"]
        self.assertNotIn("harness-triage", body)
        self.assertNotIn("@folotp", body)
        self.refuses("comment is empty", self.actions().comment, 7, MARKER)

    def test_code_stays_as_written(self):
        said = "Use `<!--` and `@app`:\n\n```python\n@cache  # Fixes #7\n<!--\n```\nThanks @folotp <!-- x -->end"
        self.actions().comment(7, said)
        self.assertEqual(self.sim.issues[7]["comments"][0]["body"],
                         said.replace("@folotp <!-- x -->", "@" + ZERO_WIDTH_SPACE + "folotp "))

    def test_what_only_looks_like_code_is_no_way_to_hide_a_marker(self):
        for said in ("`a\n" + MARKER + "\nb`", "\\`" + MARKER + "\\`x", "\x00" + MARKER + "x", "<!-- `-->` -->x"):
            with self.subTest(said):
                self.actions().comment(7, said)
                self.assertNotIn("<!--", self.sim.issues[7]["comments"][-1]["body"])
        self.refuses("does not close it", self.actions().comment, 7, "a <!-- `-->` b")

    def test_an_outsiders_issue_is_refused(self):
        self.sim.issue(8, author=gh.OUTSIDER)
        for name, args in (("comment", ("x",)), ("edit", ("x",)), ("relate", ("7",)), ("close_unplanned", ("x",))):
            with self.subTest(name):
                self.refuses("outsider", getattr(self.actions(), name), 8, *args)


class RelateTest(ActionCase):
    @covers("AT-SK-01")
    def test_a_link_that_exists_is_not_written_again(self):
        self.sim.issue(8)
        self.actions().relate(8, "7", [], ["7"])
        writes = len(self.sim.writes())
        self.actions().relate(8, "7", [], ["7"])
        self.assertEqual(len(self.sim.writes()), writes)

    def test_a_conflicting_link_is_refused(self):
        for number in (8, 9):
            self.sim.issue(number)
        self.sim.link_parent(7, 8)
        self.sim.issues[9]["blocked_by"].append(gh.REPO + "#8")
        run = self.actions()
        self.refuses("already has a parent", run.relate, 8, "9")
        self.refuses("cannot be the parent", run.relate, 7, "8")
        self.refuses("cannot be the parent", run.relate, 7, "7")
        self.refuses("already blocked by", run.relate, 8, None, ["9"])
        self.refuses("parent or a step", run.relate, 8, None, ["7"])


class CloseTest(ActionCase):
    @covers("AT-SK-01")
    def test_an_agents_issue_closes_as_not_planned_and_reopens(self):
        self.actions().close_unplanned(7, "Superseded.")
        issue = self.sim.issues[7]
        self.assertEqual((issue["state"], issue["state_reason"]), ("closed", "not_planned"))
        self.actions().reopen(7, "Needed after all.")
        self.assertEqual(issue["state"], "open")
        self.assertEqual([c["body"] for c in issue["comments"]],
                         ["Closed as not planned: Superseded.", "Reopened: Needed after all."])

    def test_a_closure_that_needs_pa_is_refused(self):
        self.sim.issue(8, author=gh.OWNER)
        self.sim.issue(9)
        self.sim.link_parent(7, 9)
        run = self.actions()
        self.refuses("needs PA's yes: run `gh issue close 8 -R %s` alone" % gh.REPO, run.close_unplanned, 8, "x")
        self.refuses("needs PA's yes", run.duplicate, 8, 7, "x")
        self.refuses("open sub-issues", run.close_unplanned, 7, "x")
        self.sim.act(gh.OWNER, 9, "close")
        self.refuses("already closed", run.close_unplanned, 9, "x")
        self.refuses("a person closed", run.reopen, 9, "x")

    def test_an_issue_that_somebody_works_on_stays_open(self):
        self.sim.issue(8, status="In progress")
        self.sim.issue(9, status="Todo")["development"]["pull_requests"].append(
            {"ref": gh.REPO + "#12", "state": "OPEN", "merged": False, "head": "fix/9"})
        run = self.actions()
        for call, args in ((run.close_unplanned, ("x",)), (run.duplicate, (7, "x"))):
            with self.subTest(call.__name__):
                self.refuses("is In progress: `issue-triage release 8`", call, 8, *args)
                self.refuses("open pull request", call, 9, *args)
        self.use(CloudSim()).issue(8, status="In review")
        self.refuses("is In review", self.actions().close_unplanned, 8, "x")

    def test_a_comment_that_fails_after_the_change_says_what_is_missing(self):
        with mock.patch.object(client.ActionClient, "comment", side_effect=RequestFailed(502)):
            for call, done in (("close_unplanned", "closed as not planned"), ("reopen", "open again")):
                with self.subTest(call), self.assertRaisesRegex(Refusal, "#7 is %s, but its comment.*--repo" % done):
                    getattr(self.actions(), call)(7, "x")

    @covers("AT-SK-01")
    def test_an_exact_duplicate_closes_with_its_canonical_issue(self):
        self.sim.issue(3, title="Exports lose their dates", body=BODY)
        copy = self.sim.issue(9, title="Exports lose their dates", body=BODY)
        self.actions().duplicate(9, 3, "the same export path")
        self.assertEqual((copy["state_reason"], copy["duplicate_of"]), ("duplicate", 3))
        self.assertEqual(copy["comments"][-1]["body"], "Duplicate of #3: the same export path")

    def test_a_duplicate_outside_d7_stays_open(self):
        self.sim.issue(3, title="Exports lose their dates", body=BODY)
        self.sim.issue(9, title="Exports lose their dates", body=BODY)
        self.sim.issue(10, title="A quite different subject", body=gh.CONTRACT.format(scope="Colours.", why="none"))
        run = self.actions()
        self.refuses("not older", run.duplicate, 3, 9, "x")
        self.refuses("not a close enough match", run.duplicate, 10, 3, "x")
        self.sim.act(gh.CLAUDE, 9, "close", reason="duplicate")
        self.sim.act(gh.OWNER, 9, "reopen")
        self.refuses("a person reopened", run.duplicate, 9, 3, "x")


class CommandTest(ActionCase):
    def run_command(self, name, *args, config="config", stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(evidence, "checkout_repository", return_value=gh.REPO), \
                mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}), \
                mock.patch.object(client, "require_agent_account", return_value=gh.CLAUDE["login"]) as account, \
                mock.patch.object(evidence, "run_reader", side_effect=lambda repo: (self.sim, repo)), \
                mock.patch.object(actions.config, "load_remote",
                                  return_value=self.sim.config if config else None), \
                mock.patch.object(client, "GitHub", return_value=self.sim), \
                mock.patch.object(sys, "stdin", io.StringIO(stdin)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = actions.command(name, list(args))
        self.account = account
        return status, out.getvalue(), err.getvalue()

    @covers("AT-SK-01")
    def test_the_command_line_runs_each_action(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md") as body:
            body.write(BODY)
            body.flush()
            for name, *args in (
                ("create", "--title", "T", "--type", "Bug", "--body-file", body.name),
                ("edit", "8", "--title", "U"),
                ("relate", "8", "--relates-to", "7"),
                ("close", "8", "--why", "x"),
                ("reopen", "8", "--why", "y"),
            ):
                with self.subTest(name):
                    status, out, err = self.run_command(name, *args)
                    self.assertEqual((status, err), (0, ""))
                    self.assertIn("#8", out)
        self.assertEqual(self.run_command("comment", "8", "--body-file", "-", stdin="From stdin")[0], 0)
        self.assertEqual(self.sim.issues[8]["comments"][-1]["body"], "From stdin")

    @covers("AT-SK-02")
    def test_a_repository_outside_pas_is_handed_to_the_upstream_skill(self):
        for name, *args in (("comment", "7", "--body-file", "-"), ("close", "7", "--why", "x")):
            with self.subTest(name):
                status, out, err = self.run_command(name, *args, "--repo", "someone/project")
                self.assertEqual((status, out), (1, ""))
                self.assertIn("dev-file-upstream", err)
                self.account.assert_not_called()
        self.assertEqual(self.sim.writes(), [])

    def test_a_repository_without_a_configuration_is_refused(self):
        status, _, err = self.run_command("close", "7", "--why", "x", config=None)
        self.assertEqual(status, 1)
        self.assertIn("triage is not installed there", err)

    def test_misuse_is_reported_before_any_read(self):
        for name, *args in (("relate", "7"), ("edit", "7"), ("close", "7"), ("comment", "0", "--body-file", "-"),
                            ("close", "7", "--why", "x", "--reason", "completed")):
            with self.subTest(name=name, args=args), self.assertRaises(SystemExit) as raised:
                self.run_command(name, *args)
            self.assertEqual(raised.exception.code, 2)
        self.assertEqual(self.sim.log, [])


class IdentityTest(ActionCase):
    def test_an_account_outside_the_configuration_cannot_act(self):
        self.refuses("not a machine identity", self.actions, gh.OUTSIDER["login"])


if __name__ == "__main__":
    unittest.main()
