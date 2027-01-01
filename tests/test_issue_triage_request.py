"""`issue-triage run` starts the triage workflow on the issues PA named (ADR 0009, #529)."""

import contextlib
import io
import os
import unittest
from unittest import mock

import triage_github as gh
import triage_support as support
from triage_ids import covers
from github_http import Refusal, RequestFailed
from issue_triage import client, evidence, limits, request


class RunCommandTest(unittest.TestCase):
    def setUp(self):
        self.sim = gh.Sim()
        for number in (7, 8):
            self.sim.issue(number)
        self.started, self.refused = [], ()

    def dispatch(self, path, *, data, expected):
        self.assertEqual((path, expected), (f"/repos/{gh.REPO}/actions/workflows/issue-triage.yml/dispatches", 204))
        self.assertEqual(data["ref"], "main")
        number = int(data["inputs"]["issue"])
        if number in self.refused:
            raise RequestFailed(403)
        self.started.append(number)
        return None, {}

    def run_command(self, *args, configured=True, account=None):
        """`(exit status, stdout, stderr)` of the whole command, as `harness/issue-triage run` dispatches it."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(evidence, "checkout_repository", return_value=gh.REPO), \
                mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}), \
                mock.patch.object(client, "require_agent_account", side_effect=account,
                                  return_value=gh.AGENT["login"]), \
                mock.patch.object(evidence, "run_reader", side_effect=lambda repo: (self.sim, repo)), \
                mock.patch.object(request.config, "load_remote",
                                  return_value=self.sim.config if configured else None), \
                mock.patch.object(request, "GitHub", return_value=mock.Mock(request=self.dispatch)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = support.load_command().main(["run", *args])
        self.assertEqual(self.sim.writes(), [])
        return status, out.getvalue(), err.getvalue()

    def nothing_started(self, why, *args, **options):
        status, out, err = self.run_command(*args, **options)
        self.assertEqual((status, out, self.started), (1, "", []))
        self.assertIn(why, err)

    @covers("AT-AC-24")
    def test_it_starts_the_workflow_once_for_each_issue(self):
        status, out, err = self.run_command("7", "8", "7")
        self.assertEqual((status, err, self.started), (0, "", [7, 8]))
        self.assertIn("#7, #8", out)
        self.assertIn(f"https://github.com/{gh.REPO}/actions/workflows/issue-triage.yml", out)

    @covers("AT-AC-24")
    def test_a_pull_request_stops_it_before_any_start(self):
        read = self.sim.read

        def with_pull(operation, repo, **options):
            answer = read(operation, repo, **options)
            if operation == "issue" and options["number"] == 8:
                answer = dict(answer, items=dict(answer["items"], pull_request={"url": "x"}))
            return answer

        with mock.patch.object(self.sim, "read", side_effect=with_pull):
            self.nothing_started("#8 is a pull request", "7", "8")

    @covers("AT-AC-24")
    def test_a_repository_without_triage_or_not_pas_is_refused(self):
        self.nothing_started("triage is not installed there", "7", configured=False)
        self.nothing_started("dev-file-upstream", "7", "--repo", "someone/project")

    @covers("AT-AC-24")
    def test_another_account_is_refused(self):
        self.nothing_started("only the agent account", "7", account=Refusal("only the agent account writes triage"))

    def test_a_refused_start_is_reported_and_does_not_stop_the_others(self):
        self.refused = (7,)
        status, out, err = self.run_command("7", "8")
        self.assertEqual((status, self.started), (1, [8]))
        self.assertNotIn("#7", out)
        self.assertIn("triage of #7 not started", err)

    def test_misuse_is_reported_before_any_read(self):
        most = limits.LIMITS["agent_requests_per_day"]
        for args in ((), ("0",), ("x",), tuple(str(n) for n in range(1, most + 2))):
            with self.subTest(args=args[:2]), self.assertRaises(SystemExit) as raised:
                self.run_command(*args)
            self.assertEqual(raised.exception.code, 2)
        self.assertEqual((self.sim.log, self.started), ([], []))


if __name__ == "__main__":
    unittest.main()
