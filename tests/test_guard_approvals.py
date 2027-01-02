"""Tests of what the core decides by content before PA is asked (ADR 0007, block P):

- the closure of an issue or a PR, by who opened it (#331): the agent's own item passes, any other
  item needs PA's approval, and a closure whose item the guard cannot name is refused, because PA
  could not tell what it closes either; where the guard cannot ask, PA's yes in chat, recorded on the
  issue, closes an issue but no PR (#493);
- a change of `.github/workflows/` (#330): the `pre-push` hook reads the pushed commits, the guard
  reads the GitHub API forms and the variable that states PA's approval of one push;
- the creation of a release tag and the publication of a release draft (#305), in every spelling;
- which client carries each refusal of the guard's suite (#303), so that a refusal leaves the guard
  only once every client's rendered rule carries it.

"Needs PA's approval" is a permission prompt in an attended Claude Code Bash call and a refusal in
every other call. The prompt comes only for a command that does this one thing in plain sight, since PA
cannot judge a longer one: elsewhere the attended call is refused too, with that form as the way on. No test reads GitHub: the guard finds a stand-in for `gh` first on its PATH.
"""

import json
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import test_guard  # its test classes by module name only: an imported class would run here a second time
from gh_stub import first_on_path, write_gh
from repo_fixtures import agent_identity
from test_github_policy import RENDERER, codex_rules
from test_guard import (
    ALWAYS_DENIED, CODEX_REST_DENIES, HOOK_TIMEOUT, ROOT, SPELLING_DENIES, SYSTEM_PATH, GuardAssertions, antigravity,
    checkout, claude, claude_rule_matches, context_mode, run_guard, shell_payloads,
)

IDENTITY = agent_identity()  # who the pre-push hook lets push
QUEUE = "When an ask cannot reach PA"
ALONE = "PA is asked only about a command that does this and nothing else"
# What makes a command of these tests one that PA is not asked about: an operation chained to another,
# or held in a substitution, a here-document or an argument that a program runs. Read without its
# single-quoted text and a leading `cd DIR && `.
NOT_ALONE = re.compile(r"; |&&|\||\$\(|<<|<\(|\bbash -|python3 -c")
RENDERED_ASK = json.loads((ROOT / ".claude/settings.json").read_text())["permissions"]["ask"]
# Issue numbers of the stand-in `gh`, by who opened them.
APP, PA, FAILS, HANGS, AGENT, OTHER_NUMBER, STRANGER = 1, 2, 3, 4, 5, 6, 7
# A read of comments answers with the file `comments` beside the stand-in, or hangs when `hangs` is there;
# with `is-pr` there, every item is a PR.
GH = """here="$(dirname "$0")"
echo "$*" >> "$here/reads"
case "$2" in
  */comments[?]*)
    [ ! -f "$here/hangs" ] || exec sleep 8
    exec cat "$here/comments"
    ;;
esac
pull=""
[ ! -f "$here/is-pr" ] || pull=',"pull_request":{"url":"x"}'
number="${2##*/}"
case "$number" in
  1) login='folotp-claude[bot]' ;;
  3) echo unreadable >&2; exit 1 ;;
  4) exec sleep 8 ;;
  5) login=folotp-agent ;;
  6) login=folotp-agent number=99 ;;
  7) login='folotp-stranger[bot]' ;;
  *) login=folotp ;;
esac
printf '{"number":%s,"user":{"login":"%s"}%s}\\n' "$number" "$login" "$pull"
"""


class ApprovalAssertions(GuardAssertions):
    def setUp(self):
        """A checkout of folotp/pa-agent-kit that holds a copy of the core."""
        self.root = Path(checkout(self))
        self.core = self.root / "harness"
        self.core.mkdir()
        for name in ("guard", "shell-code.awk", "conf.awk", "agent-guard", "github-policy.json"):
            shutil.copy2(ROOT / "harness" / name, self.core / name)
        self.bin = Path(write_gh(self.root / "bin", GH))
        (self.bin / "comments").write_text("[]")
        self.guard = self.core / "guard"

    def judge(self, agent, payload, **options):
        return run_guard(agent, payload, guard=self.guard, path=f"{self.bin}:{SYSTEM_PATH}", **options)

    def payloads(self, command, cwd=None):
        """Every shell tool but context-mode's, which refuses each form of the policy (#335)."""
        return [(agent, payload) for agent, payload in shell_payloads(command, cwd=str(cwd or self.root), batch=False)
                if "ctx_" not in payload.get("tool_name", "")]

    def assertNeedsPA(self, command, message="", cwd=None):
        """PA is asked in an attended Claude Code Bash call, if the command shows the one thing it does;
        Codex and Antigravity are refused."""
        with self.subTest(command=command):
            for agent, payload in self.payloads(command, cwd):
                if agent == "claude" and NOT_ALONE.search(re.sub(r"'[^']*'|^cd \S+ && ", "", command)):
                    self.assertDenied(self.judge(agent, payload), message, agent)
                    self.assertDenied(self.judge(agent, payload), ALONE, agent)
                elif agent == "claude":
                    self.assertAsksPA(self.judge(agent, payload), message)
                else:
                    result = self.judge(agent, payload)
                    self.assertDenied(result, message, agent)
                    self.assertDenied(result, QUEUE, agent)

    def assertPasses(self, command, cwd=None):
        with self.subTest(command=command):
            for agent, payload in self.payloads(command, cwd):
                self.assertAllowed(self.judge(agent, payload))

    def assertRefused(self, command, message="", cwd=None):
        """No client may run it, whatever PA would say."""
        with self.subTest(command=command):
            for agent, payload in self.payloads(command, cwd):
                self.assertDenied(self.judge(agent, payload), message, agent)

    def reads(self):
        path = self.bin / "reads"
        return path.read_text().splitlines() if path.exists() else []


class ClosureAuthorTest(ApprovalAssertions):
    PLAIN = [
        "gh issue close {n}",
        "gh issue close {n} --reason completed --comment 'Done; see the PR (merged)'",
        "gh issue close {n} -c \"it's fixed\" -r 'not planned'",
        "gh issue delete {n} --yes",
        "gh pr close {n} -c superseded",
        "gh -R folotp/ha-config issue close {n}",
        "gh issue close {n} --repo=FoloTP/ha-config",
        "gh issue close https://github.com/folotp/ha-config/issues/{n}",
        "gh issue close {n} -R folotp/ha-config",
        "gh api -X PATCH repos/folotp/ha-config/issues/{n} -f state=closed -f state_reason=completed",
        "gh api -X PATCH repos/folotp/ha-config/issues/{n} -f state=open -f state=closed",
        "gh api repos/{{owner}}/{{repo}}/issues/{n} --method=patch --raw-field 'state=closed'",
        "gh api -X PATCH 'repos/{{owner}}/{{repo}}/pulls/{n}' -F state=closed",
    ]

    # Closures whose target or effect the guard cannot be sure of: refused, whoever opened it, with the
    # plain form as the way on. Each names an item the agent opened, which a wrong reading would let pass.
    UNCERTAIN = [
        "gh issue close 1; gh issue close 2",
        "gh issue close 1 && ls",
        "gh issue close 1\ngh issue close 2",
        "ls | xargs gh issue close 1",
        "gh issue close 1 2",
        "gh issue close $N",
        "gh issue close 1 -c \"$(cat note)\"",
        "gh issue close 1 -c `date`",
        "gh issue close 1 -c * ",
        "gh issue close 1 -c {a,2}",
        "gh issue close",
        "gh pr close feature-branch",
        "gh pr close 1 --delete-branch",
        "gh pr close 1 -d",
        "gh issue close 1 --frobnicate 2",
        "bash -c 'gh issue close 1'",
        "command gh issue close 1",
        "GH_REPO=folotp/ha-config gh issue close 1",
        "cd /tmp && gh issue close 1 -R folotp/ha-config",
        "g\"h\" issue close 1 -R folotp/ha-config -R folotp/network-config",
        "gh api -X PATCH repos/folotp/ha-config/issues/1 -F state=@state.txt",
        "gh api -X PATCH repos/folotp/ha-config/issues/1 -f state=closed --hostname ghe.example.com",
        "gh api -X PATCH repos/folotp/ha-config/issues/$N -f state=closed",
        "gh api -X PATCH \"repos/folotp/ha-config/issues/$(cat num)\" -f state=closed",
        "gh api -X PATCH repos/folotp/ha-config/issues/$(</tmp/n) -f state=closed",
        "gh api -X PATCH 'repos/folotp/ha-config/issues/1?state=closed'",
        "gh api -X PATCH repos/folotp/ha-config/issues/1 -f \"state=$(echo closed)\"",
        "bash -lc 'gh api -X PATCH repos/folotp/ha-config/issues/1 -f state=closed'",
        "gh issue close $'\\61'",
        "bash -c 'gh api -X PATCH repos/folotp/ha-config/issues/1 -f state=closed'",
        "gh api graphql -f query='mutation { closeIssue(input: {issueId: \"I_x\"}) { clientMutationId } }'",
        "gh api -X POST graphql -f query='mutation { closePullRequest(input: {pullRequestId: \"PR_x\"}) { clientMutationId } }'",
        "gh api graphql -f query='mutation { deleteIssue(input: {issueId: \"I_x\"}) { clientMutationId } }'",
    ]

    # A grep for the words of a closure beside something that could run what it prints, or that closes.
    RUN_FROM_A_SEARCH = [
        "grep 'gh issue close 1' f | sh",
        "grep 'gh issue close 1' f | head -1 | bash",
        "grep 'gh issue close 1' f | 'sh'",
        "grep 'gh issue close 1' f | (sh)",
        "grep 'gh issue close 1' f | while read l; do $l; done",
        "grep 'gh issue close 1' f > x; . x",
        "grep 'gh issue close 1' f | tee >(sh)",
        "grep \"$(grep -oh 'gh issue close 1' f | sh)\" x",
        "bash <(grep 'gh issue close 1' f)",
        "eval \"$(grep 'gh issue close 1' f)\"",
        "grep x $(gh issue close 1)",
        "grep \"`gh issue close 1`\" f",
        "grep -l x f | xargs gh issue close",
        "grep x f; gh issue close 1",
        "grep x f\ngh issue close 1",
        "rg --pre 'gh issue close 1' x",
    ]

    NO_CLOSURE = [
        "grep -n 'gh issue close\\|comment N' harness/skills/github-issues/SKILL.md",
        "grep -rn 'gh issue close' harness | head -5",
        "gh api 'repos/folotp/ha-config/issues?state=all&per_page=100' --jq '.[].status'; grep -n 'gh pr close' f",
        "gh issue close --help",
        "gh issue view 2",
        "gh issue reopen 2",
        "gh issue list --state closed",
        "gh issue comment 2 --body 'Then run gh issue close 2'",
        "gh api -X PATCH repos/folotp/ha-config/issues/2 -f state=open",
        "gh api -X PATCH repos/folotp/ha-config/issues/2 -f title=x -F body=@body.md",
        "gh api -X GET repos/folotp/ha-config/issues -f state=closed",
        "gh api -X POST repos/{owner}/{repo}/statuses/$SHA -f state=success",
        "gh api -X PATCH repos/{owner}/{repo}/issues/2 -f 'body=Set state=closed by hand'",
        "gh api -X POST repos/{owner}/{repo}/issues/$N/comments -f body=x",
        "gh api repos/folotp/ha-config/issues/2/comments -f body='run gh issue close 2'",
        "gh api graphql -f query='query { repository(owner: \"folotp\", name: \"x\") { issue(number: 2) { closed } } }'",
        "git commit -m 'docs: explain gh issue close 2'",
    ]

    def test_the_agents_own_item_passes(self):
        for form in self.PLAIN:
            self.assertPasses(form.format(n=APP))
        self.assertPasses(self.PLAIN[0].format(n=AGENT))

    def test_anyone_elses_item_needs_pa(self):
        for form in self.PLAIN:
            effect = "this deletes" if "delete" in form else "this closes"
            self.assertNeedsPA(form.format(n=PA), "which folotp opened")
            self.assertNeedsPA(form.format(n=PA), effect)
        self.assertNeedsPA("gh issue close 2", "it can be reopened")
        self.assertNeedsPA("gh issue delete 2 --yes", "this cannot be undone")
        # An App that only looks like one of the agents' is not one.
        self.assertNeedsPA(self.PLAIN[0].format(n=STRANGER), "which folotp-stranger[bot] opened")

    def test_an_unattended_session_is_refused_what_needs_pa(self):
        for command in (self.PLAIN[0].format(n=PA), self.PLAIN[10].format(n=PA),
                        WorkflowFileFormsTest.CHANGES[11], WorkflowFileFormsTest.CHANGES[12],
                        PushWorkflowTest.PLAIN):
            for mode, env in (("bypassPermissions", {}), ("dontAsk", {}), ("default", {"CLAUDE_CODE_REMOTE": "true"})):
                with self.subTest(command=command, mode=mode, env=env):
                    self.assertDenied(self.judge("claude", {**claude(command, mode), "cwd": str(self.root)}, env=env), QUEUE)

    def test_every_guard_form_of_the_policy_is_judged_in_each_client(self):
        # The renderer leaves these forms out, so a form listed here that no rule of the guard judged
        # would pass everywhere but in context-mode.
        examples = {
            "Bash(gh issue close *)": "gh issue close 2",
            "Bash(gh issue delete *)": "gh issue delete 2",
            "Bash(gh pr close *)": "gh pr close 2",
            "Bash(gh api *repos/*/issues/*state=closed*)": "gh api -X PATCH repos/{owner}/{repo}/issues/2 -f state=closed",
            "Bash(gh api *repos/*/pulls/*state=closed*)": "gh api -X PATCH repos/{owner}/{repo}/pulls/2 -f state=closed",
        }
        policy = json.loads((self.core / "github-policy.json").read_text())
        self.assertEqual({form for row in policy["operations"] for form in row.get("guard", [])}, set(examples))
        for command in examples.values():
            self.assertNeedsPA(command, "which folotp opened")

    def test_the_agents_logins_are_those_the_core_declares(self):
        account = IDENTITY[0]
        guard = self.guard.read_text()
        self.assertEqual(re.search(r"^agent_account=(.+)$", guard, re.M)[1], account)
        logins = re.search(r'^agent_logins="(.+)"$', guard, re.M)[1].split()
        self.assertEqual(logins, ["$agent_account"] + [f"folotp-{bot}[bot]" for bot in ("claude", "codex", "antigravity")])

    def test_the_lookup_reads_the_item_that_gh_would_close(self):
        for command, repo in (("gh issue close 1", "folotp/pa-agent-kit"),
                              ("gh pr close 1 -R folotp/ha-config", "folotp/ha-config"),
                              ("gh issue close https://github.com/folotp/network-config/issues/1", "folotp/network-config"),
                              ("gh api -X PATCH repos/{owner}/{repo}/issues/1 -f state=closed", "folotp/pa-agent-kit")):
            with self.subTest(command=command):
                if command.startswith("gh pr"):
                    # A PR of another repository meets the cross-repository rule (#267) first.
                    self.assertDenied(self.judge("codex", {**claude(command), "cwd": str(self.root)}), "only in this checkout's")
                    continue
                self.assertAllowed(self.judge("codex", {**claude(command), "cwd": str(self.root)}))
                self.assertEqual(self.reads()[-1], f"api repos/{repo}/issues/1")

    def test_cloud_closure_advice_names_rest_and_not_planned(self):
        cloud = {"CLAUDE_CODE_REMOTE": "true"}
        issue = "gh api -X PATCH repos/folotp/pa-agent-kit/issues/1 -f state=closed -f state_reason=not_planned"
        pr = "gh api -X PATCH repos/folotp/pa-agent-kit/pulls/1 -f state=closed"

        def judge(command):
            return self.judge("claude", {**claude(command), "cwd": str(self.root)}, env=cloud)

        for command in (issue, pr):
            with self.subTest(command=command):
                self.assertAllowed(judge(command))
                self.assertDenied(judge(command.replace("/1 ", "/2 ")), "which folotp opened")
        self.assertAllowed(judge(issue + " --jq .html_url"))
        self.assertDenied(judge(issue.replace("/1 ", "/2 ") + " --jq .html_url"), "which folotp opened")
        result = judge(issue + ' --jq "$format"')
        self.assertDenied(result, "repos/OWNER/NAME/issues/<n> -f state=closed -f state_reason=not_planned")
        self.assertDenied(result, "Leave off output filters")

    def test_an_unreadable_author_needs_pa(self):
        for number in (FAILS, OTHER_NUMBER):
            self.assertNeedsPA(f"gh issue close {number}", "GitHub did not say who opened it")

    def test_a_lookup_that_hangs_is_given_up_within_the_hook_timeout(self):
        payload = {**claude(f"gh issue close {HANGS}"), "cwd": str(self.root)}
        # Wall time is what counts against the client's timeout; the CPU budget only bounds the guard.
        self.assertAsksPA(self.judged_in_time(lambda: self.judge("claude", payload), budget=HOOK_TIMEOUT),
                          "GitHub did not say who opened it")

    def test_the_lookup_spends_only_the_time_the_helper_left(self):
        # The agent-guard helper may use 8 of the hook's 10 seconds: a full lookup after it would end
        # past the timeout, where the client lets the closure through.
        (self.core / "agent-guard").write_text("#!/bin/sh\ncat >/dev/null\nexec sleep 5\n")
        (self.root / ".agents/hooks").mkdir(parents=True)
        (self.root / ".agents/hooks/agent-guard.json").write_text("{}")
        # The worst case (issue #432): a tick of the clock between the start of the guard and that of its
        # judge takes a second from the deadline only. A real one falls there in about one run of a
        # hundred, so the guard's clock starts at 1 here, as after such a tick.
        text, start = self.guard.read_text(), "  deadline=9 judge_pid="
        self.assertEqual(text.count(start), 1)
        self.guard.write_text(text.replace(start, "  SECONDS=1\n" + start))
        payload = {**claude(f"gh issue close {HANGS}"), "cwd": str(self.root)}
        self.assertAsksPA(self.judged_in_time(lambda: self.judge("claude", payload), budget=HOOK_TIMEOUT),
                          "GitHub did not say who opened it")

    def test_a_closure_the_guard_cannot_read_is_refused_without_a_lookup(self):
        for command in self.UNCERTAIN + self.RUN_FROM_A_SEARCH:
            self.assertRefused(command, "Close one item per command, by its number")
        self.assertEqual(self.reads(), [])

    def test_an_uncertain_default_repository_is_refused(self):
        fork = checkout(self, upstream="https://github.com/folotp/ha-config.git")
        chosen = checkout(self)
        subprocess.run(["git", "-C", chosen, "config", "remote.origin.gh-resolved", "folotp/ha-config"], check=True,
                       env={"PATH": SYSTEM_PATH})
        for root in (fork, chosen):
            self.assertRefused("gh issue close 1", "with -R OWNER/NAME", cwd=root)
        payload = {**claude("gh issue close 1"), "cwd": str(self.root)}
        self.assertDenied(self.judge("claude", payload, env={"GH_REPO": "folotp/ha-config"}), "with -R OWNER/NAME")
        self.assertEqual(self.reads(), [])

    def test_other_commands_pass_without_a_lookup(self):
        for command in self.NO_CLOSURE:
            self.assertPasses(command)
        self.assertEqual(self.reads(), [])

    def test_context_mode_refuses_every_closure(self):
        # Every form the policy lists is refused there (#335), and gh's other spellings too.
        for command in ("gh issue close 1", "gh -R folotp/ha-config issue close 1", "gh pr close 1",
                        "gh api -X PATCH repos/folotp/ha-config/issues/1 -f state=closed"):
            for agent, payload in shell_payloads(command, cwd=str(self.root)):
                if "ctx_" in payload.get("tool_name", "") and " -R " not in command:
                    with self.subTest(command=command, agent=agent, tool=payload["tool_name"]):
                        self.assertDenied(self.judge(agent, payload), "", agent)
        payload = {**claude("x"), "tool_name": "mcp__x__ctx_execute", "cwd": str(self.root),
                   "tool_input": {"language": "shell", "code": "gh -R folotp/ha-config issue close 2"}}
        self.assertDenied(self.judge("claude", payload), QUEUE)

    def test_a_denial_wins_over_the_question(self):
        command = "gh issue close 2; git push origin HEAD:main"
        for agent, payload in self.payloads(command):
            self.assertDenied(self.judge(agent, payload), "pushes to main", agent)


class ChatYesTest(ApprovalAssertions):
    """PA's yes in chat, recorded on the issue, closes an issue that no agent opened (#493), in the
    sessions where the guard cannot ask PA. Everything else that needs PA stays as it was."""

    LINE = "PA agreed in chat to close this issue: replaced by the new design"
    CLOSE = "gh api -X PATCH repos/folotp/pa-agent-kit/issues/2 -f state=closed -f state_reason=not_planned"
    CLOUD = {"CLAUDE_CODE_REMOTE": "true"}

    def comment(self, body=LINE, login="folotp-agent", minutes_ago=1):
        written = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60 * minutes_ago))
        return {"user": {"login": login} if login else None, "created_at": written, "body": body}

    def record(self, *comments):
        (self.bin / "comments").write_text(json.dumps(comments))

    def sessions(self, command):
        """Each session where the guard cannot ask PA: the client, its payload and its environment."""
        for mode in ("default", "auto"):
            yield "claude", {**claude(command, mode), "cwd": str(self.root)}, self.CLOUD
        for agent, payload in self.payloads(command):
            if agent != "claude":
                yield agent, payload, {}

    def assertNoRecord(self, refusal):
        """What the comments say is read the same way in every session, so one of them is enough."""
        self.assertDenied(self.judge("claude", {**claude(self.CLOSE), "cwd": str(self.root)}, env=self.CLOUD), refusal)

    def assertClosure(self, command, refusal=None):
        """Every such session runs COMMAND, or refuses it with REFUSAL."""
        for agent, payload, env in self.sessions(command):
            with self.subTest(command=command, agent=agent, env=env):
                result = self.judge(agent, payload, env=env)
                if refusal is None:
                    self.assertAllowed(result)
                else:
                    self.assertDenied(result, refusal, agent)

    def test_a_recorded_yes_closes_the_issue(self):
        self.record(self.comment("Unrelated"), self.comment())
        for command in (self.CLOSE, "gh issue close 2", "gh issue close 7 -R folotp/ha-config -r 'not planned'"):
            self.assertClosure(command)

    def test_the_record_is_read_on_the_issue_that_closes(self):
        self.record(self.comment())
        self.assertClosure("gh issue close 2 -R folotp/ha-config")
        self.assertRegex(self.reads()[-1], r"^api repos/folotp/ha-config/issues/2/comments[?]per_page=100&since=20\d\d-")

    def test_more_text_may_follow_the_line(self):
        for body in (self.LINE + "\r\n\r\n---\r\n_Generated by Claude Code_", self.LINE + "\nMore."):
            self.record(self.comment(body))
            self.assertClosure(self.CLOSE)

    def test_without_the_record_the_refusal_says_how_to_go_on(self):
        # The command closes as not planned: issue triage undoes an agent's closure as completed.
        said = ("which folotp opened", "PA agreed in chat to close this issue: <why>", self.CLOSE, "ask PA first", QUEUE)
        for agent, payload, env in self.sessions("gh issue close 2"):
            result = self.judge(agent, payload, env=env)
            for message in said:
                self.assertDenied(result, message, agent)

    def test_what_is_no_record_of_pas_yes(self):
        line = self.LINE.split(":")[0]
        for what, comment in {
            "another person's comment": self.comment(login="stranger"),
            "a comment of an App that only looks like an agent's": self.comment(login="folotp-stranger[bot]"),
            "the triage workflow's comment": self.comment(login="github-actions[bot]"),
            "a comment of a retired App": self.comment(login="folotp-claude[bot]"),
            "a comment of a deleted account": self.comment(login=None),
            "an old yes": self.comment(minutes_ago=90),
            "no reason": self.comment(line + ": \r\nMore"),
            "no colon": self.comment(line),
            "a quotation": self.comment("> " + self.LINE),
            "a code block": self.comment("The guard says to post:\n```\n" + self.LINE + "\n```"),
            "the refusal's own words": self.comment(line + ": <why>"),
            "a denial": self.comment("It is not true that " + self.LINE),
            "no text": self.comment(None),
        }.items():
            with self.subTest(what):
                self.record(comment)
                self.assertNoRecord("needs PA's yes in this conversation")

    def test_an_unreadable_record_is_refused(self):
        for answer in ("", '{"message": "Not Found"}', "[1]", "nonsense"):
            with self.subTest(answer=answer):
                (self.bin / "comments").write_text(answer)
                self.assertNoRecord("did not say in time")
        (self.bin / "comments").unlink()
        self.assertNoRecord("did not say in time")

    def test_a_record_that_hangs_is_given_up_within_the_hook_timeout(self):
        (self.bin / "hangs").touch()
        payload = {**claude(self.CLOSE), "cwd": str(self.root)}
        result = self.judged_in_time(lambda: self.judge("claude", payload, env=self.CLOUD), budget=HOOK_TIMEOUT)
        self.assertDenied(result, "did not say in time")

    def test_a_pull_request_still_needs_pa(self):
        # The issues endpoint closes a PR too, so the item's kind counts, not the path.
        self.record(self.comment())
        (self.bin / "is-pr").touch()
        for command in (self.CLOSE, self.CLOSE.replace("/issues/", "/pulls/"), "gh pr close 2"):
            self.assertClosure(command, "the guard cannot ask for here")

    def test_a_deletion_still_needs_pa(self):
        self.record(self.comment())
        self.assertClosure("gh issue delete 2 --yes", "the guard cannot ask for here")

    def test_an_unknown_author_still_needs_pa(self):
        self.record(self.comment())
        for number in (FAILS, OTHER_NUMBER):
            self.assertClosure(f"gh issue close {number}", "GitHub did not say who opened it")

    def test_an_issue_the_guard_cannot_name_is_still_refused(self):
        self.record(self.comment())
        for command in ("gh issue close 2; gh issue close 7", "gh issue close $N", "bash -c 'gh issue close 2'",
                        "gh api graphql -f query='mutation { closeIssue(input: {issueId: \"I_x\"}) { clientMutationId } }'"):
            self.assertClosure(command, "Close one item per command, by its number")
        self.assertEqual(self.reads(), [])

    def test_a_local_claude_session_keeps_its_prompt(self):
        self.record(self.comment())
        payload = {**claude(self.CLOSE), "cwd": str(self.root)}
        self.assertAsksPA(self.judge("claude", payload), "which folotp opened")
        for mode in ("bypassPermissions", "dontAsk"):
            self.assertDenied(self.judge("claude", {**payload, "permission_mode": mode}), "the guard cannot ask for here")

    def test_context_mode_still_refuses(self):
        self.record(self.comment())
        for agent, env in (("claude", self.CLOUD), ("codex", {})):
            for command, refusal in (("gh issue close 2", ""), ("gh -R folotp/ha-config issue close 2", "the guard cannot ask for here")):
                payload = context_mode(agent, "ctx_execute", {"language": "shell", "code": command})
                self.assertDenied(self.judge(agent, {**payload, "cwd": str(self.root)}, env=env), refusal)


class TriageSubstitutionTest(GuardAssertions):
    def test_chained_body_with_substitution_names_the_file_form(self):
        endpoint = "repos/folotp/pa-agent-kit/issues/1"
        command = (
            f'gh api -X PATCH {endpoint} -f body="$(cat note.md)"; '
            f'gh api -X POST {endpoint}/comments -f body="$(cat comment.md) and try issue-triage take"'
        )
        result = run_guard("claude", claude(command), env={"CLAUDE_CODE_REMOTE": "true"})
        self.assertDenied(result, "shell substitution")
        self.assertDenied(result, "-F body=@FILE")

        file_form = (f"gh api -X PATCH {endpoint} -F body=@note.md; "
                     f"gh api -X POST {endpoint}/comments -F body=@comment.md")
        self.assertAllowed(run_guard("claude", claude(file_form), env={"CLAUDE_CODE_REMOTE": "true"}))

    def test_a_real_triage_call_in_a_substitution_still_refuses(self):
        command = 'printf "%s" "$(./harness/issue-triage take 1)"'
        self.assertDenied(run_guard("claude", claude(command), env={"CLAUDE_CODE_REMOTE": "true"}), "approval")


class WorkflowFileFormsTest(ApprovalAssertions):
    """Issue #330: the ways to change a workflow file on GitHub that meet no `pre-push` hook."""

    CHANGES = [
        "gh api -X PUT repos/folotp/pa-agent-kit/contents/.github/workflows/ci.yml --input f.json",
        "gh api --method DELETE repos/{owner}/{repo}/contents/.github/workflows/ci.yml -f sha=a -f message=m",
        "gh api -XPUT repos/{owner}/{repo}/contents/.github/workflows/ci.yml -f content=eA==",
        "gh api repos/{owner}/{repo}/contents/.github/workflows/ci.yml --method=put -f content=eA==",
        "gh api -X PUT repos/{owner}/{repo}/contents/.github%2Fworkflows%2fci.yml -f content=eA==",
        "gh api -X PUT repos/{owner}/{repo}/contents/%2egithub/%77orkflows/ci.yml -f content=eA==",
        "gh api -X PUT $'repos/folotp/pa-agent-kit/contents/.github/\\167orkflows/ci.yml' -f content=eA==",
        "gh api -X PUT $'repos/folotp/pa-agent-kit/contents/\\x2egithub/\\u0077orkflows/ci.yml' -f content=eA==",
        "gh api -X PUT repos/{owner}/{repo}/contents/.github/./workflows//ci.yml -f content=eA==",
        "gh api -X POST repos/{owner}/{repo}/git/trees -f base_tree=a -f 'tree[][path]=.github/workflows/ci.yml' -f 'tree[][sha]=b'",
        "gh api repos/{owner}/{repo}/git/trees -f 'tree[][path]=.github' -f 'tree[][type]=tree' -f 'tree[][sha]=b'",
        "gh api -X POST repos/{owner}/{repo}/git/trees --input tree.json",
        "gh api graphql -f query='mutation { createCommitOnBranch(input: {branch: {repositoryNameWithOwner: \"folotp/pa-agent-kit\"}, fileChanges: {additions: [{path: \".github/workflows/ci.yml\", contents: \"eA==\"}]}}) { commit { oid } } }'",
        "gh api graphql -f query='mutation { createCommitOnBranch(input: {branch: {repositoryNameWithOwner: \"folotp/pa-agent-kit\"}, fileChanges: {additions: [{path: \"\\u002egithub/workflows/ci.yml\", contents: \"eA==\"}]}}) { commit { oid } } }'",
        "bash -c 'gh api -X PUT repos/folotp/pa-agent-kit/contents/.github/workflows/ci.yml -f content=eA=='",
        "bash -lc 'gh api -X PUT repos/folotp/pa-agent-kit/contents/.github/workflows/ci.yml -f content=eA=='",
        "gh api -X PUT \"repos/{owner}/{repo}/contents/.github/workflows/$(basename a b)\" -f content=eA==",
        "gh api -X PUT \"repos/{owner}/{repo}/contents/$FILE\" -f content=eA==",
        "gh api repos/{owner}/{repo}/git/trees -f \"tree[][path]=$FILE\" -f 'tree[][sha]=b'",
    ]
    OTHERS = [
        "gh api repos/{owner}/{repo}/contents/.github/workflows/ci.yml",
        "gh api -X PUT repos/{owner}/{repo}/contents/docs/a.md -f content=eA== -f message=m",
        "gh api -X POST repos/{owner}/{repo}/git/trees -f base_tree=a -f 'tree[][path]=docs/a.md' -f 'tree[][sha]=b'",
        "gh api 'repos/{owner}/{repo}/git/trees/main?recursive=1'",
        "gh api graphql -f query='mutation { createCommitOnBranch(input: {branch: {repositoryNameWithOwner: \"folotp/pa-agent-kit\"}, fileChanges: {additions: [{path: \"docs/a.md\", contents: \"eA==\"}]}}) { commit { oid } } }'",
        "gh workflow list",
        "git push origin HEAD:refs/heads/feat",
        "git add .github/workflows/ci.yml",
    ]

    def test_a_change_without_a_push_needs_pa_in_each_client(self):
        for command in self.CHANGES:
            self.assertNeedsPA(command, ".github/workflows/")

    def test_a_denial_of_the_helper_is_the_only_decision(self):
        # Greptile on 804c23c: Antigravity got the helper's denial, then the guard's, two JSON objects.
        toml = self.root / "harness.toml"
        toml.write_text('secret_paths = ["private.txt"]\n')
        command = "gh api -X PUT repos/{owner}/{repo}/contents/.github/workflows/ci.yml --input private.txt"
        for agent, payload in self.payloads(command):
            with self.subTest(agent=agent):
                self.assertDenied(self.judge(agent, payload), "agent-guard", agent)

    def test_other_files_and_reads_pass(self):
        for command in self.OTHERS:
            self.assertPasses(command)

    def test_a_cloud_session_leaves_the_policys_own_spelling_to_the_rendered_ask(self):
        # GA1: the rendered `ask` prompts PA in a Claude Code cloud session in these two modes.
        cloud = {"CLAUDE_CODE_REMOTE": "true"}
        rendered = "gh api -X PUT repos/folotp/pa-agent-kit/contents/.github/workflows/ci.yml -f content=eA=="
        self.assertTrue(claude_rule_matches(rendered, RENDERED_ASK))
        for mode in ("default", "acceptEdits"):
            self.assertAllowed(self.judge("claude", {**claude(rendered, mode), "cwd": str(self.root)}, env=cloud))
        for command, mode in ((rendered, "bypassPermissions"), (rendered, "auto"), (f"command {rendered}", "default"),
                              (rendered.replace("PUT", "put"), "default"), (rendered.replace("PUT", "'PUT'"), "default")):
            with self.subTest(command=command, mode=mode):
                self.assertDenied(self.judge("claude", {**claude(command, mode), "cwd": str(self.root)}, env=cloud), QUEUE)

    def test_only_push_workflow_states_the_approval_of_a_push(self):
        for command in ("HARNESS_APPROVED_WORKFLOW_PUSH=0123abc git push origin HEAD:refs/heads/feat",
                        "export HARNESS_APPROVED_WORKFLOW_PUSH=0123abc",
                        "env HARNESS_APPROVED_WORKFLOW_PUSH=0123abc ./push.sh",
                        "printf -v HARNESS_APPROVED_WORKFLOW_PUSH %s 0123abc; export HARNESS_APPROVED_WORKFLOW_PUSH; git push",
                        "read -r HARNESS_APPROVED_WORKFLOW_PUSH < sha",
                        "name=HARNESS_APPROVED_WORKFLOW_PUSH; export \"$name=0123abc\"",
                        "python3 -c 'import os; os.environ[\"HARNESS_APPROVED_WORKFLOW_PUSH\"] = \"0123abc\"'",
                        "bash -c 'HARNESS_\"\"APPROVED_WORKFLOW_PUSH=0123abc git push'"):
            self.assertRefused(command, "Run `harness/push-workflow <full commit SHA> <branch>`")
        for agent, payload in shell_payloads("HARNESS_APPROVED_WORKFLOW_PUSH=0123abc git push", cwd=str(self.root)):
            if "ctx_" in payload.get("tool_name", ""):
                with self.subTest(agent=agent, tool=payload["tool_name"]):
                    self.assertDenied(self.judge(agent, payload), "harness/push-workflow")
        self.assertPasses("grep -rn HARNESS_APPROVED_WORKFLOW_PUSH harness")
        self.assertPasses("git commit -m 'docs: explain HARNESS_APPROVED_WORKFLOW_PUSH=<sha>'")


class PushWorkflowTest(ApprovalAssertions):
    """Issue #445: the core's command for a push that changes a workflow file, whose rendered `ask` rule
    prompts PA in a Claude Code cloud session too."""

    SHA = "0123456789abcdef0123456789abcdef01234567"
    PLAIN = f"harness/push-workflow {SHA} claude/a.b_c-1"
    CLOUD = {"CLAUDE_CODE_REMOTE": "true"}

    # Forms that may run the command and do not show PA the commit and the branch, or that no rendered rule matches.
    OTHER_FORMS = [
        "harness/push-workflow $(git rev-parse HEAD) feat",
        'harness/push-workflow "$sha" feat',
        f"harness/push-workflow {SHA} $BRANCH",
        f"harness/push-workflow {SHA} feat other",
        f"harness/push-workflow {SHA} -f",
        f"harness/push-workflow {SHA} feat 2>&1",
        f"harness/push-workflow 2>/dev/null {SHA} feat",
        f"harness/push-workflow  {SHA} feat",
        f"/x/harness/push-workflow {SHA} feat",
        f"cd harness && ./push-workflow {SHA} feat",
        f"sh harness/push-workflow {SHA} feat",
        f"env A=b harness/push-workflow {SHA} feat",
        f"./dev x harness/push-workflow {SHA} feat",
        f"harness/push-work\"\"flow {SHA}  feat",
        f"harness/push-w* {SHA} feat",
        f"./push-* {SHA} feat",
        f"echo {SHA} feat | xargs harness/push-workflow",
        f"bash -c 'harness/push-workflow {SHA}  feat'",
        f"python3 -c 'import os; os.system(\"harness/push-workflow {SHA} feat\")'",
        f"echo 'harness/push-workflow {SHA} feat' | sh",
        f"p=harness/push-workflow; $p {SHA} feat",
        f"p=harness/push-workflow\n$p {SHA} feat",
        f'p=harness/push; "${{p}}-workflow" {SHA} feat',
        'p=harness/push-workflow; s=$(git rev-parse HEAD); "$p" "$s" feat',
        f"timeout 60 harness/push-w* {SHA} feat",
        f"h*/pu*w {SHA} feat",
        "s=$(git rev-parse HEAD); h*/pu*w $s feat",
        f"cd harness/ && ./pu*w {SHA} feat",
        f"find harness -name 'push-w*' -exec {{}} {SHA} feat ;",
        f"harness/push-workflo[w] {SHA} feat",
        f"bash -c '$0 {SHA} feat' harness/push-workflow",
        f"for p in harness/push-workflow; do $p {SHA} feat; done",
        'p=harness/push-workflow\ns=$(git rev-parse HEAD)\ntimeout 60 "$p" "$s" feat',
        f"flock /tmp/l harness/pu*w {SHA} feat",
        f"timeout -s KILL 60 harness/pu*w {SHA} feat",
        f"env -u FOO harness/push-w* {SHA} feat",
        "git rev-parse HEAD | xargs -I {} h*/pu*w {} feat",
        f"true\ntimeout 60 harness/pu*w {SHA} feat",
    ]
    # Reading, editing and naming the script, and other programs of the core's folder.
    TEXT = [
        "cat harness/push-workflow",
        "sed -n 1,20p harness/push-workflow",
        "chmod +x harness/push-workflow",
        "git add harness/push-workflow",
        "./dev x shellcheck harness/push-workflow harness/guard",
        "grep -rn push-workflow harness docs",
        f"git commit -m 'docs: harness/push-workflow {SHA} feat asks PA'",
        "ls harness/*",
        "for f in harness/*; do wc -l $f; done",
        "python3 -B harness/lib/github_policy.py --check",
        "git push origin push-notes",
        "cp harness/push-workflow /tmp/x",  # The script does not run under another name.
        f'git diff "$base" {SHA}',
        f'[ "$tip" = {SHA} ] && echo same',
        f'python3 "$S/read.py" {SHA}',
        f'A=$x git log {SHA}',
        'for t in tests/*; do $t --help; done',
        '"$tool" "$argument"',
        # A program of which no name shows may be any program.
        "for t in guard gate; do harness/$t --version; done",
        "for t in guard gate; do bash -n harness/$t 2>&1; done",
        "python3 harness/lib/$x --check",
        f"$GIT show {SHA}",
        f'python3 - "$base" {SHA}',
        f'while read -r f; do "$f" {SHA}; done',
        "f=harness/push-workflow; ./dev x shellcheck $f",
        "cp harness/* $target",
    ]

    def test_the_plain_form_needs_pa(self):
        for command in (self.PLAIN, f"./{self.PLAIN}", f".{self.PLAIN}", f"cd /x && {self.PLAIN}",
                        f"harness/push-workflow {self.SHA} dependabot/@types/a+b=1", f"harness/push-workflow {self.SHA} _x"):
            with self.subTest(command=command):
                call = {**claude(command), "cwd": str(self.root)}
                self.assertAsksPA(self.judge("claude", call), "changes .github/workflows/")
                for mode in ("bypassPermissions", "dontAsk"):
                    self.assertDenied(self.judge("claude", {**claude(command, mode), "cwd": str(self.root)}), QUEUE)
                self.assertDenied(self.judge("antigravity", antigravity(command)), QUEUE, "antigravity")
                self.assertDenied(self.judge("codex", call), QUEUE)

    def git(self, *args, **env):
        return subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", "-C", str(self.root), *args], check=True,
                              capture_output=True, text=True, env={"PATH": SYSTEM_PATH, "HOME": str(self.root), **env}).stdout.strip()

    def commit_settings(self, text, seconds_ago):
        """Commits TEXT as the project settings, with a reflog entry of that age."""
        settings = self.root / ".claude" / "settings.json"
        settings.parent.mkdir(exist_ok=True)
        settings.write_text(text)
        date = f"@{int(time.time()) - seconds_ago} +0000"
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "settings", GIT_COMMITTER_DATE=date, GIT_AUTHOR_DATE=date)

    def start_session(self, seconds_ago):
        """A client process of that age: the guard asks ps about CLAUDE_PID."""
        (self.bin / "ps").write_text(f"#!/bin/sh\n[ \"$4\" = 4242 ] && echo '  {seconds_ago}'\n")
        (self.bin / "ps").chmod(0o755)
        return {**self.CLOUD, "CLAUDE_PID": "4242"}

    def test_a_cloud_session_that_started_without_the_rule_is_refused(self):
        """Claude Code reads its rules when it starts (GA1), so a rule that a merge brought later prompts nobody."""
        call = {**claude(self.PLAIN, "acceptEdits"), "cwd": str(self.root)}
        self.commit_settings('{"permissions": {"ask": []}}', 9000)
        self.commit_settings((ROOT / ".claude/settings.json").read_text(), 3000)
        self.assertDenied(self.judge("claude", call, env=self.start_session(6000)), "started before its branch had the rule")
        self.assertAllowed(self.judge("claude", call, env=self.start_session(2000)))
        # The platform may check the branch out just after the client starts; a merge comes later.
        self.assertAllowed(self.judge("claude", call, env=self.start_session(3002)))
        self.assertDenied(self.judge("claude", call, env=self.start_session(3030)), "started before its branch had the rule")
        # A session whose start cannot be read is refused.
        self.start_session(2000)
        self.assertDenied(self.judge("claude", call, env=self.CLOUD), "started before its branch had the rule")

    def test_the_rendered_rule_asks_in_a_cloud_session(self):
        self.commit_settings((ROOT / ".claude/settings.json").read_text(), 3000)
        cloud = self.start_session(2000)
        for command in (self.PLAIN, f"./{self.PLAIN}", f".{self.PLAIN}", f"./.{self.PLAIN}"):
            with self.subTest(command=command):
                self.assertTrue(claude_rule_matches(command, RENDERED_ASK))
                for mode in ("default", "acceptEdits"):
                    self.assertAllowed(self.judge("claude", {**claude(command, mode), "cwd": str(self.root)}, env=cloud))
                for mode in ("auto", "bypassPermissions", "plan"):
                    self.assertDenied(self.judge("claude", {**claude(command, mode), "cwd": str(self.root)}, env=cloud), QUEUE)

    def test_a_session_without_the_repositorys_settings_is_refused(self):
        # A project's cloud thread (root ADR 0003, X15): the rendered rule is not loaded, so nothing asks PA.
        env = {**self.CLOUD, "HARNESS_SETTINGS_ABSENT": "1"}
        for mode in ("default", "acceptEdits", "auto"):
            with self.subTest(mode=mode):
                self.assertDenied(self.judge("claude", {**claude(self.PLAIN, mode), "cwd": str(self.root)}, env=env), QUEUE)

    def test_every_other_form_is_refused_with_the_plain_one(self):
        for command in self.OTHER_FORMS:
            self.assertRefused(command, "Run `harness/push-workflow <full commit SHA> <branch>`")
            with self.subTest(command=command, session="cloud"):
                self.assertDenied(self.judge("claude", {**claude(command, "acceptEdits"), "cwd": str(self.root)}, env=self.CLOUD),
                                  "harness/push-workflow")

    def test_context_mode_refuses_it(self):
        for agent, payload in shell_payloads(self.PLAIN, cwd=str(self.root)):
            if "ctx_" in payload.get("tool_name", ""):
                with self.subTest(agent=agent):
                    self.assertDenied(self.judge(agent, payload), "", agent)

    def test_naming_the_script_passes(self):
        for command in self.TEXT:
            self.assertPasses(command)

    def test_a_large_file_of_code_is_judged_in_time(self):
        self.assertPasses("cat > /tmp/f.php <<'EOF'\n" + "$total = $total + 1;\n" * 5000 + "EOF")


class ApprovalBindingTest(ApprovalAssertions):
    """The same decisions through each client's committed hook command."""

    def through_binding(self, agent, command):
        path = {"claude": ".claude/settings.json", "codex": ".codex/hooks.json", "antigravity": ".agents/hooks.json"}[agent]
        data = json.loads((ROOT / path).read_text())
        entries = data["hooks"]["PreToolUse"] if "hooks" in data else data["harness-guard"]["PreToolUse"]
        hook = next(entry["hooks"][0]["command"] for entry in entries if "harness/guard" in entry["hooks"][0]["command"])
        payload = antigravity(command) if agent == "antigravity" else {**claude(command), "cwd": str(self.root)}
        if agent == "antigravity":
            payload["toolCall"]["args"]["Cwd"] = str(self.root)
        return subprocess.run(["/bin/sh", "-c", hook], input=json.dumps(payload), cwd=self.root, capture_output=True, text=True,
                              env={**first_on_path(self.bin), "CLAUDE_PROJECT_DIR": str(self.root), "CLAUDE_CODE_REMOTE": ""}, timeout=30)

    def test_each_decision_holds_in_each_client_binding(self):
        cases = [
            (f"gh issue close {APP}", None),
            (f"gh issue close {PA}", "which folotp opened"),
            (f"gh api -X PATCH repos/{{owner}}/{{repo}}/issues/{PA} -f state=closed", "which folotp opened"),
            (WorkflowFileFormsTest.CHANGES[0], ".github/workflows/"),
            (WorkflowFileFormsTest.CHANGES[11], "Git tree"),
            (WorkflowFileFormsTest.CHANGES[12], "GraphQL commit"),
            ("git push origin HEAD:refs/heads/feat", None),
        ]
        for command, message in cases:
            for agent in ("claude", "codex", "antigravity"):
                with self.subTest(command=command, agent=agent):
                    result = self.through_binding(agent, command)
                    if message is None:
                        self.assertAllowed(result)
                    elif agent == "claude":
                        self.assertAsksPA(result, message)
                    else:
                        self.assertDenied(result, message, agent)

    def test_a_stated_approval_of_a_push_is_refused_in_each_client_binding(self):
        for agent in ("claude", "codex", "antigravity"):
            with self.subTest(agent=agent):
                result = self.through_binding(agent, "HARNESS_APPROVED_WORKFLOW_PUSH=0123abc git push origin HEAD:refs/heads/feat")
                self.assertDenied(result, "harness/push-workflow", agent)

    def test_a_closure_without_a_named_item_is_refused_in_each_client_binding(self):
        for command in (ClosureAuthorTest.UNCERTAIN[-1], "gh issue close $N", "grep 'gh issue close 1' f | sh"):
            for agent in ("claude", "codex", "antigravity"):
                with self.subTest(command=command, agent=agent):
                    self.assertDenied(self.through_binding(agent, command), "Close one item per command", agent)


class WorkflowPushTest(unittest.TestCase):
    """The core's `pre-push` hook on pushes whose new commits change `.github/workflows/`. It runs in
    git, so the same in every client; no guard is involved."""

    def git(self, *args, check=True, **env):
        return subprocess.run(["git", "-c", f"user.name={IDENTITY[0]}", "-c", f"user.email={IDENTITY[1]}", "-C", str(self.clone), *args],
                              env={"PATH": SYSTEM_PATH, "HOME": str(self.dir), **env}, capture_output=True, text=True, check=check)

    def commit(self, path, text="x\n", **env):
        target = self.clone / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"change {path}", **env)
        return self.git("rev-parse", "HEAD").stdout.strip()

    def push(self, *args, **env):
        return self.git("push", *(args or ("origin", "HEAD:refs/heads/feat")), check=False, **env)

    def assertRefused(self, result, text="changes .github/workflows/"):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pre-push: refused", result.stderr)
        self.assertIn(text, result.stderr)

    def assertPushed(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="workflow-push."))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.clone = self.dir / "clone"
        self.clone.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.clone / "dev").write_text("#!/bin/sh\nexit 0\n")
        (self.clone / "dev").chmod(0o755)
        self.commit(".github/workflows/ci.yml")
        subprocess.run(["git", "init", "-q", "--bare", str(self.dir / "origin.git")], check=True, env={"PATH": SYSTEM_PATH})
        self.git("remote", "add", "origin", str(self.dir / "origin.git"))
        self.git("push", "-q", "origin", "main")
        self.git("config", "core.hooksPath", str(ROOT / "harness" / "githooks"))
        self.git("switch", "-q", "-c", "feat")

    def test_a_push_without_a_workflow_change_passes(self):
        self.commit("docs/a.md")
        self.assertPushed(self.push())
        self.commit("docs/.github/workflows/not-one.yml")
        self.assertPushed(self.push())

    def test_a_tag_that_a_git_setting_adds_is_refused(self):
        """Issue #305: `push.followTags` and its like send a release tag that no command names."""
        self.commit("docs/a.md")
        self.git("tag", "-a", "-m", "x", "plugin/v1.0.0")
        for key, value in (("push.followTags", "yes"), ("remote.origin.mirror", "true"),
                           ("remote.origin.push", "refs/tags/*:refs/tags/*")):
            with self.subTest(key=key):
                self.git("config", key, value)
                args = ("origin", "HEAD:refs/heads/feat") if key.startswith("push") else ("origin",)
                self.assertRefused(self.push(*args), f"the git setting {key}")
                self.git("config", "--unset", key)
        self.assertRefused(self.git("-c", "push.followTags=true", "push", "origin", "HEAD:refs/heads/feat", check=False),
                           "push.followTags")
        self.assertEqual(self.git("ls-remote", "--tags", "origin").stdout, "")
        self.git("config", "push.followTags", "true")
        self.git("tag", "-d", "plugin/v1.0.0")
        self.assertPushed(self.push())

    def test_a_tag_that_the_command_names_passes_the_hook(self):
        self.commit("docs/a.md")
        self.git("tag", "-a", "-m", "x", "plugin/v1.0.0")
        self.assertPushed(self.push("origin", "refs/tags/plugin/v1.0.0"))

    def test_a_push_with_a_workflow_change_is_refused_however_it_is_written(self):
        self.commit("docs/a.md")
        tip = self.commit(".github/workflows/new.yml")
        self.commit("docs/b.md")
        for args in ((), ("-u", "origin", "feat"), (str(self.dir / "origin.git"), "HEAD:refs/heads/feat"),
                     ("origin", "HEAD:refs/tags/x"), ("origin", "HEAD:refs/heads/a", f"{tip}~1:refs/heads/b")):
            with self.subTest(args=args):
                self.assertRefused(self.push(*args), "change .github/workflows/new.yml")
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/feat", "refs/tags/x").stdout, "")

    def test_a_change_that_a_later_commit_or_a_merge_undid_is_refused(self):
        self.commit(".github/workflows/ci.yml", "secret\n")
        self.commit(".github/workflows/ci.yml")
        self.assertRefused(self.push())
        self.git("switch", "-q", "-c", "merged", "main")
        self.git("merge", "-q", "-s", "ours", "-m", "merge", "feat")
        self.assertRefused(self.push("origin", "HEAD:refs/heads/merged"))

    def test_the_approval_covers_exactly_one_tip(self):
        first = self.commit(".github/workflows/new.yml")
        self.assertRefused(self.push(HARNESS_APPROVED_WORKFLOW_PUSH="1"), f"    harness/push-workflow {first} feat\n")
        self.assertRefused(self.push(HARNESS_APPROVED_WORKFLOW_PUSH=first[:12]))
        self.assertPushed(self.push(HARNESS_APPROVED_WORKFLOW_PUSH=first))
        self.commit("docs/a.md")
        self.assertPushed(self.push())  # GitHub already holds the approved change.
        self.commit(".github/workflows/new.yml", "y\n")
        self.assertRefused(self.push(HARNESS_APPROVED_WORKFLOW_PUSH=first))

    def push_workflow(self, *args, cwd=None):
        """Runs a copy of push-workflow from the clone's own core, as a session does after PA's yes."""
        script = self.clone / "harness" / "push-workflow"
        script.parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / "harness" / "push-workflow", script)
        return subprocess.run([str(script), *args], cwd=cwd or self.clone, capture_output=True, text=True,
                              env={"PATH": SYSTEM_PATH, "HOME": str(self.dir)})

    def remote(self, branch):
        return self.git("ls-remote", "origin", f"refs/heads/{branch}").stdout.split("\t")[0]

    def test_push_workflow_pushes_the_named_commit(self):
        """Issue #445: the command that the refusal prints makes the push, and only of that commit."""
        first = self.commit(".github/workflows/new.yml")
        command = next(line.split() for line in self.push().stderr.splitlines() if line.startswith("    harness/push-workflow "))
        self.commit(".github/workflows/later.yml")
        self.assertPushed(self.push_workflow(*command[1:], cwd=self.dir))  # wherever it runs
        self.assertEqual(self.remote("feat"), first)
        self.assertRefused(self.push(), "later.yml")  # The approval went with the command.

    def test_push_workflow_keeps_the_other_checks(self):
        tip = self.commit(".github/workflows/new.yml", **self.FOREIGN)
        self.assertRefused(self.push_workflow(tip, "feat"), "not the agent account's")
        self.git("switch", "-q", "-C", "feat", "main")
        first = self.commit(".github/workflows/new.yml")
        self.assertPushed(self.push_workflow(first, "feat"))
        self.git("switch", "-q", "-C", "feat", "main")
        self.assertNotEqual(self.push_workflow(self.commit(".github/workflows/other.yml"), "feat").returncode, 0)  # no force
        self.assertEqual(self.remote("feat"), first)

    def test_push_workflow_refuses_other_arguments(self):
        tip = self.commit(".github/workflows/new.yml")
        for args in ((), (tip,), (tip, "feat", "more"), (tip[:12], "feat"), ("HEAD", "feat"), ("1" * 40, "feat"), (tip.upper(), "feat"),
                     (tip, "main"), (tip, "master"), (tip, "refs/heads/main"), (tip, "x:refs/heads/main"), (tip, ""), (tip, "a..b")):
            with self.subTest(args=args):
                result = self.push_workflow(*args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("push-workflow: refused", result.stderr)
        self.assertEqual(self.git("ls-remote", "origin").stdout.count("refs/heads/"), 1)

    def test_a_copy_under_another_name_does_not_run(self):
        """The guard and the rendered rule know the command by its name."""
        tip = self.commit(".github/workflows/new.yml")
        self.push_workflow()
        script = self.clone / "harness" / "push-workflow"
        shutil.copy2(script, self.clone / "pw")
        (self.clone / "link").symlink_to(script)
        for command in (["./pw"], ["./link"], ["sh", "-c", script.read_text(), "sh"]):
            with self.subTest(command=command[0]):
                result = subprocess.run([*command, tip, "feat"], cwd=self.clone, capture_output=True, text=True,
                                        env={"PATH": SYSTEM_PATH, "HOME": str(self.dir)})
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("its own name", result.stderr)
        self.assertEqual(self.remote("feat"), "")

    def test_a_refusal_names_no_branch_that_the_command_cannot_take(self):
        tip = self.commit(".github/workflows/new.yml")
        for ref in ("refs/tags/x", "refs/heads/a#b"):
            with self.subTest(ref=ref):
                self.assertRefused(self.push("origin", f"HEAD:{ref}"), f"harness/push-workflow {tip} <another branch")

    def test_merging_an_updated_main_and_deleting_a_branch_need_no_approval(self):
        self.commit("docs/a.md")
        self.assertPushed(self.push())
        self.git("switch", "-q", "main")
        self.commit(".github/workflows/ci.yml", "from main\n")
        self.git("-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "main")
        self.git("switch", "-q", "feat")
        self.git("merge", "-q", "-m", "merge main", "main")
        self.assertPushed(self.push())
        self.assertPushed(self.push("origin", ":refs/heads/feat"))

    def test_what_origin_holds_is_new_to_another_destination(self):
        # Greptile on 3b30e67: origin's tracking branches hid main's workflow commit from a push that
        # goes to another repository, through `pushurl` or a plain URL.
        other = self.dir / "other.git"
        subprocess.run(["git", "init", "-q", "--bare", str(other)], check=True, env={"PATH": SYSTEM_PATH})
        tip = self.commit("docs/a.md")
        self.assertRefused(self.push(str(other), "HEAD:refs/heads/feat"), "ci.yml")
        self.git("config", "remote.origin.pushurl", str(other))
        self.assertRefused(self.push(), "ci.yml")
        self.assertPushed(self.push(HARNESS_APPROVED_WORKFLOW_PUSH=tip))
        self.commit("docs/b.md")
        self.assertPushed(self.push())  # The destination's old tip holds the workflow file.

    def test_every_spelling_of_the_fetch_url_is_the_same_destination(self):
        self.commit("docs/a.md")
        self.assertPushed(self.push(f"{self.dir}/origin.git/", "HEAD:refs/heads/plain"))
        tip = self.git("rev-parse", "HEAD").stdout.strip()
        hook = ROOT / "harness" / "githooks" / "pre-push"
        self.git("remote", "set-url", "origin", "https://github.com/o/r.git")
        for url, passes in (("https://github.com/o/r", True), ("git@github.com:o/r.git", True), ("ssh://git@github.com/o/r", True),
                            ("https://user@github.com/o/r.git", True), ("https://github.com/o/other.git", False),
                            ("https://example.com/github.com/o/r.git", False), ("https://github.com.example.com/o/r", False)):
            with self.subTest(url=url):
                result = subprocess.run([str(hook), "origin", url], cwd=self.clone, capture_output=True, text=True,
                                        input=f"refs/heads/x {tip} refs/heads/x {'0' * 40}\n",
                                        env={"PATH": SYSTEM_PATH, "HOME": str(self.dir)})
                if passes:
                    self.assertEqual(result.returncode, 0, result.stderr)
                else:
                    self.assertRefused(result, "ci.yml")

    def test_unreadable_commits_are_refused(self):
        self.commit("docs/a.md")
        hook = ROOT / "harness" / "githooks" / "pre-push"
        result = subprocess.run([str(hook), "origin", "url"], cwd=self.clone, input=f"refs/heads/x {'1' * 40} refs/heads/x {'0' * 40}\n",
                                env={"PATH": SYSTEM_PATH, "HOME": str(self.dir)}, capture_output=True, text=True)
        self.assertRefused(result, "cannot read the commits")

    FOREIGN = {"GIT_AUTHOR_NAME": "Claude", "GIT_AUTHOR_EMAIL": "noreply@anthropic.com",
               "GIT_COMMITTER_NAME": "Claude", "GIT_COMMITTER_EMAIL": "noreply@anthropic.com"}

    def test_a_commit_of_another_identity_is_refused_as_author_or_committer(self):
        other = "not the agent account's"
        for name in self.FOREIGN:
            with self.subTest(name=name):
                self.git("switch", "-q", "-C", "feat", "main")
                self.commit("a.md", **{name: self.FOREIGN[name]})
                self.assertRefused(self.push(), other)
                self.commit("b.md")  # A later agent commit does not cover it.
                self.assertRefused(self.push(), other)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/feat").stdout, "")

    def test_an_empty_commit_and_a_merge_of_another_identity_are_refused(self):
        self.git("commit", "-q", "--allow-empty", "-m", "empty", **self.FOREIGN)
        self.assertRefused(self.push(), "author Claude <noreply@anthropic.com>, committer Claude")
        self.git("switch", "-q", "-C", "feat", "main")
        self.commit("a.md")
        self.git("switch", "-q", "-C", "merged", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "feat", **self.FOREIGN)
        self.assertRefused(self.push(), "Claude")

    def test_a_workflow_approval_does_not_cover_the_identity(self):
        tip = self.commit("a.md", **self.FOREIGN)
        self.assertRefused(self.push(HARNESS_APPROVED_WORKFLOW_PUSH=tip), "not the agent account's")

    def test_the_printed_fix_makes_the_push_pass(self):
        self.commit("a.md", **self.FOREIGN)
        refusal = self.push().stderr
        fix = [line.strip() for line in refusal.splitlines() if line.startswith("    ")]
        self.assertEqual(len(fix), 3, refusal)
        subprocess.run(["bash", "-ec", "\n".join(fix)], cwd=self.clone, check=True, capture_output=True,
                       env={"PATH": SYSTEM_PATH, "HOME": str(self.dir)})
        self.assertPushed(self.push())

    def test_commits_that_origin_already_holds_may_have_any_author(self):
        self.git("switch", "-q", "main")
        self.commit("pa.md", **self.FOREIGN)
        self.git("-c", "core.hooksPath=/dev/null", "push", "-q", "origin", "main")
        self.git("switch", "-q", "feat")
        self.commit("a.md")
        self.git("merge", "-q", "-m", "merge main", "main")
        self.assertPushed(self.push())

    def test_the_job_bot_passes_only_inside_github_actions(self):
        bot = {"NAME": "github-actions[bot]", "EMAIL": "41898282+github-actions[bot]@users.noreply.github.com"}
        self.commit("a.md", **{f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER") for key, value in bot.items()})
        self.assertRefused(self.push(), "github-actions[bot]")
        self.assertPushed(self.push(GITHUB_ACTIONS="true"))
        self.commit("b.md", **self.FOREIGN)
        self.assertRefused(self.push(GITHUB_ACTIONS="true"), "Claude")

    def test_a_missing_identity_file_refuses_every_push(self):
        hooks = self.dir / "core" / "githooks"
        shutil.copytree(ROOT / "harness" / "githooks", hooks)
        self.git("config", "core.hooksPath", str(hooks))
        self.commit("a.md")
        self.assertRefused(self.push(), "agent account's identity")


class ReleaseTest(ApprovalAssertions):
    """Issue #305: a release tag and a publication each need PA's yes. The release-tags ruleset admits
    the agent account, so no other carrier stops a spelling that the rendered rules miss."""

    TAG = "python3 -B scripts/tag-release.py alpha --expect-commit " + "a" * 40
    PUBLISH = "python3 -B scripts/publish-release.py alpha/v1.0.0 --release-id 5 --expect-commit " + "a" * 40
    TAGS = [
        "python3 scripts/tag-release.py alpha",
        "/usr/bin/python3.13 -B ./scripts/tag-release.py alpha",
        "./dev x python3 -B scripts/tag-release.py alpha",
        "scripts/tag-release.py alpha",
        "bash -c 'python3 -B scripts/tag-release.py alpha'",
        "python3 -X utf8 scripts/tag-release.py alpha",
        "echo 'python3 scripts/tag-release.py alpha' | sh",
        "python3 -W ignore scripts/tag-release.py alpha",
        "uv run scripts/tag-release.py alpha",
        "echo $(python3 scripts/tag-release.py alpha)",
        "python3 scripts/tag-release.py alpha --expect-commit a # --dry-run",
        "bash -c 'python3 -B scripts/tag-release.py alpha' --dry-run",
        "git push origin alpha/v1.0.0",
        "git push --tag origin",
        "git push --follow-tag origin HEAD:refs/heads/x",
        "git -c push.followTags=true push origin HEAD:refs/heads/x",
        "git push origin HEAD:refs/tags/alpha/v1.0.0",
        "git push -q origin 'refs/tags/harness-v1.8'",
        "git push origin harness-v1.8",
        "git push origin v1.2.0",
        "git push origin HEAD:stable",
        "git push -q --follow-tags origin HEAD:refs/heads/feat",
        "git -C /tmp push origin --tags",
        "gh api -X POST repos/{owner}/{repo}/git/refs -f ref=refs/tags/alpha/v1.0.0 -f sha=a",
        "gh api repos/{owner}/{repo}/git/refs -F sha=a --raw-field=ref=refs/tags/harness-v1.8",
        "gh api -XPOST repos/{owner}/{repo}/git/refs -f \"ref=$REF\" -f sha=a",
        "gh api -X POST repos/{owner}/{repo}/git/refs -f ref=refs/heads/x -f ref=refs/tags/v1.0.0 -f sha=a",
        "gh api -X POST repos/{owner}/{repo}/git/refs --input ref.json",
        "gh api -X POST \"repos/folotp/pa-agent-kit/$PATH\" -f ref=refs/tags/v1.0.0 -f sha=a",
        "gh api graphql -f query='mutation { createRef(input: {repositoryId: \"R\", name: \"refs/tags/v1.0.0\", oid: \"a\"}) { clientMutationId } }'",
        "gh api graphql -f query='mutation { a: createRef(input: {name: \"refs/heads/x\"}) { x } b: createRef(input: {name: \"refs/tags/v1\"}) { x } }'",
    ]
    PUBLICATIONS = [
        "python3 scripts/publish-release.py alpha/v1.0.0 --release-id 5 --expect-commit a",
        "cd /tmp && python3 -B /x/scripts/publish-release.py alpha/v1.0.0",
        "python3 -X utf8 scripts/publish-release.py alpha/v1.0.0 --release-id 5",
        "python3 scripts/publish-release.py alpha/v1.0.0 --release-id 5 # -h",
        "gh release edit plugin/v1.0.0 --draft=false",
        "gh release edit plugin/v1.0.0 --draft=0",
        "gh release edit plugin/v1.0.0 --draft=$d",
        "gh -R folotp/pa-agent-kit release edit v1 --draft=false",
        "gh release edit v1 --notes 'x' --draft=false",
        "gh api --method PATCH repos/folotp/pa-agent-kit/releases/5 -F draft=false",
        "gh api -X PATCH repos/{owner}/{repo}/releases/$ID -f tag_name=v1 -F draft=false",
    ]
    PINS = [
        "python3 scripts/pin-release.py alpha/v1.0.0 --expect-commit a --expect-stable none",
        "cd /tmp && python3 -B /x/scripts/pin-release.py alpha/v1.0.0",
        "uv run scripts/pin-release.py alpha/v1.0.0",
        "bash -c 'python3 -B scripts/pin-release.py alpha/v1.0.0'",
        "python3 scripts/pin-release.py alpha/v1.0.0 # --dry-run",
    ]
    CHANGES = [
        "gh api -X DELETE repos/{owner}/{repo}/git/refs/tags/alpha/v1.0.0",
        "gh api repos/{owner}/{repo}/git/refs/tags/stable --method=delete",
        "gh api -XPATCH repos/{owner}/{repo}/git/refs/tags/stable -f sha=a",
        "gh release delete alpha/v1.0.0 --cleanup-tag --yes",
        "gh release delete alpha/v1.0.0 --yes --cleanup-tag",
        "gh -R folotp/pa-agent-kit release delete v1 --cleanup-tag",
        "gh api -f query='mutation { deleteRef(input: {refId: \"R\"}) { clientMutationId } }' graphql",
        "gh api /graphql -f query='mutation { updateRef(input: {refId: \"R\", oid: \"a\"}) { clientMutationId } }'",
    ]
    OTHERS = [
        "cat scripts/tag-release.py",
        "git diff scripts/publish-release.py",
        "git add scripts/tag-release.py scripts/publish-release.py",
        "python3 -B -m unittest tests/test_tag_release.py",
        "python3 -B scripts/tag-release.py alpha --dry-run",
        "python3 -B scripts/publish-release.py --help",
        "cat scripts/pin-release.py",
        "python3 -B scripts/pin-release.py alpha/v1.0.0 --expect-commit a --expect-stable none --dry-run",
        "git push origin HEAD:refs/heads/feat/v2.0-tags",
        "git push -u origin claude/release-tagging",
        "git tag alpha/v1.0.0",
        "git fetch --tags origin",
        "git commit -m 'docs: git push origin harness-v1.8 needs PA'",
        "gh api -X POST repos/{owner}/{repo}/git/refs -f ref=refs/heads/feat -f sha=a",
        "gh api -X POST repos/{owner}/{repo}/git/refs -f \"ref=refs/heads/$BRANCH\" -f sha=a",
        "gh api repos/{owner}/{repo}/git/refs/tags/alpha/v1.0.0",
        "gh release edit v1 --notes x",
        "gh release upload v1 x.zip --clobber",
    ]

    def test_the_cloud_tag_preview_matches_the_same_rendered_ask_as_the_write(self):
        command = "python3 -B scripts/tag-release.py rehearsal --dry-run"
        self.assertTrue(claude_rule_matches(command, RENDERED_ASK))
        cloud = {"CLAUDE_CODE_REMOTE": "true"}
        payload = {**claude(command), "cwd": str(self.root)}
        self.assertAllowed(self.judge("claude", payload, env=cloud))

    def test_a_release_tag_needs_pa_in_each_client(self):
        for command in self.TAGS:
            self.assertNeedsPA(command, "release tag")

    # Issue seen on 2026-12-26: a script that adds a test whose text names the release script raised a
    # prompt about a release tag. Text beside other work asks PA about nothing real.
    TEXT_OR_MORE = [
        "sed -n 1,5p x; python3 - <<'EOF'\np.write_text(\"echo 'python3 scripts/tag-release.py alpha' | sh\")\nEOF",
        "cat > t.sh <<'EOF'\npython3 scripts/tag-release.py alpha\nEOF\nsh t.sh",
        "git push origin alpha/v1.0.0 && ls",
        "git push origin alpha/v1.0.0 | tail -3",
        "git status\ngit push origin alpha/v1.0.0",
        "python3 -c 'import os; os.system(\"python3 scripts/tag-release.py alpha\")'",
    ]

    def test_pa_is_not_asked_about_a_release_command_among_others(self):
        for command in self.TEXT_OR_MORE:
            with self.subTest(command=command):
                for mode in ("default", "acceptEdits", "auto"):
                    result = self.judge("claude", {**claude(command, mode), "cwd": str(self.root)})
                    self.assertDenied(result, "release tag")
                    self.assertDenied(result, ALONE)
        for command in ("cd /tmp && git push origin alpha/v1.0.0", "git push origin alpha/v1.0.0 2>&1",
                        "git push origin alpha/v1.0.0 > push.log 2>&1", "git push origin alpha/v1.0.0 &> push.log"):
            self.assertNeedsPA(command, "release tag")

    def test_the_prompt_says_what_to_do_when_it_is_unclear(self):
        payload = {**claude("git push origin alpha/v1.0.0"), "cwd": str(self.root)}
        self.assertAsksPA(self.judge("claude", payload), "no agent can move or delete one afterwards")
        self.assertAsksPA(self.judge("claude", payload), "If Claude has not told you in plain words why it needs this, choose No")

    def test_a_publication_needs_pa_in_each_client(self):
        for command in self.PUBLICATIONS:
            self.assertNeedsPA(command, "publishes a release")

    def test_a_move_of_stable_needs_pa_in_each_client(self):
        for command in self.PINS:
            self.assertNeedsPA(command, "stable tag")

    def test_moving_or_deleting_a_release_tag_is_refused_in_each_client(self):
        for command in self.CHANGES:
            with self.subTest(command=command):
                for agent, payload in self.payloads(command):
                    self.assertDenied(self.judge(agent, payload), "release tag", agent)

    def test_a_ref_whose_name_is_an_expansion_is_not_moved_or_deleted(self):
        for command in ('gh api -X DELETE "repos/{owner}/{repo}/git/refs/$ref"',
                        "gh api -X PATCH repos/{owner}/{repo}/git/refs/$ref -f sha=a"):
            with self.subTest(command=command):
                for agent, payload in self.payloads(command):
                    self.assertDenied(self.judge(agent, payload), "", agent)

    def test_the_release_write_workflow_is_started_by_the_scripts_only(self):
        """Issue #398: a direct start would skip PA's prompt, and the workflow cannot tell."""
        for command in (
            "gh workflow run release-write.yml -f operation=tag",
            "gh workflow run -f operation=tag --ref main release-write.yml",
            "gh -R folotp/pa-agent-kit workflow run .github/workflows/release-write.yml",
            "gh workflow run 'release-write'",
            "gh workflow run 123456 -f operation=publish",
            'gh workflow run "$w"',
            "gh api repos/{owner}/{repo}/actions/workflows/release-write.yml/dispatches -f ref=main",
            "gh api -X POST repos/{owner}/{repo}/actions/workflows/release%2Dwrite.yml/dispatches --input b.json",
            "gh api -X POST repos/{owner}/{repo}/actions/workflows/123456/dispatches -f ref=main",
            'gh api -X POST "repos/{owner}/{repo}/actions/workflows/$id/dispatches" -f ref=main',
            "gh workflow run release-write.yml",
            "gh workflow run 2>/dev/null release-write.yml",
            "gh workflow run > /dev/null release-write.yml",
            "echo release-write.yml | xargs gh workflow run",
            "gh workflow run release-writ?.yml",
            "gh workflow run {release-write,x}.yml",
            "gh api -X POST $E -f ref=main",
            'gh api -X POST "$E" -f "$F"',
            'gh api -X POST "$E" "${A[@]}"',
            'gh api -X POST "repos/{owner}/{repo}/${p%/}" -f ref=main',
            'gh api -X POST "repos/{owner}/{repo}/$p/" -f ref=main',
            'gh api -X POST "repos/{owner}/{repo}/${p:-actions/workflows/release-write.yml/dispatches}" -f ref=main',
            'gh api -X POST "repos/{owner}/{repo}/${p#/issues/}" -f ref=main',
            'gh api -X POST "repos/{owner}/{repo}/actions/workflows/$(cat w)/dispatches" -f ref=main -f x=/issues/',
            'gh api "repos/{owner}/{repo}/$p" -f ref=main -f "inputs[operation]=tag"',
            "gh api -X POST repos/{owner}/{repo}/actions/workflows/release-write.yml/$D -f ref=main",
            "gh api -X POST repos/$R/actions/workflows/release-write.yml/dispatches --input b.json",
        ):
            with self.subTest(command=command):
                for agent, payload in self.payloads(command):
                    self.assertDenied(self.judge(agent, payload), "Release write workflow", agent)
        for command in (
            "gh workflow run validate.yml -f x=release-write",
            "gh workflow run release.yml -f base=$sha",
            "gh api -X POST repos/{owner}/{repo}/actions/workflows/validate.yml/dispatches -f ref=main",
            "gh api 'repos/{owner}/{repo}/actions/workflows/release-write.yml/runs?per_page=5'",
            "gh run list --workflow release-write.yml",
            "gh workflow run --help",
            "gh workflow run validate.yml 2>&1",
            "out=$(gh workflow run validate.yml)",
            "(gh workflow run validate.yml)",
            "gh workflow run validate.yml>/dev/null",
            'gh api -X POST "repos/{owner}/{repo}/issues/$(cat n)/comments" --input "$f"',
            'gh api -X POST "repos/{owner}/{repo}/statuses/$sha" --input b.json',
            'gh api -X POST "repos/folotp/pa-agent-kit/issues/$n/comments" --input body.json',
            'gh api -X POST "repos/{owner}/{repo}/issues/$n" --input body.json',
        ):
            with self.subTest(command=command):
                self.assertPasses(command)

    def test_a_file_that_mentions_a_release_script_can_be_written(self):
        self.assertPasses("cat > notes.md <<'EOF'\nRun python3 -B scripts/publish-release.py next.\nEOF")

    def test_other_commands_pass(self):
        for command in self.OTHERS:
            self.assertPasses(command)

    def test_a_release_created_without_a_draft_is_still_refused(self):
        for command in ("gh release create v1 --draft=false", "gh release create v1 --verify-tag",
                        "gh api -X POST repos/{owner}/{repo}/releases -f tag_name=v1 -F draft=false",
                        "gh api -X POST repos/{owner}/{repo}/releases -f tag_name=v1 -F draft=false "
                        "-f body=https://github.com/folotp/pa-agent-kit/releases/tag/v0"):
            with self.subTest(command=command):
                for agent, payload in self.payloads(command):
                    self.assertDenied(self.judge(agent, payload), "created as drafts", agent)

    def test_a_draft_flag_that_gh_reads_as_a_value_does_not_count(self):
        """Issue #379: gh creates each of the first commands' releases as published."""
        for command in ("gh release create v1 --notes --draft", "gh release create v1 --title --draft",
                        "gh release create v1 -n -d", "gh release create v1 -pt --draft x.zip",
                        "gh release create v1 --notes --draft --title --draft", "gh release create v1 -- --draft",
                        "gh api -X POST repos/{owner}/{repo}/releases -f tag_name=v1 -f body=draft=true",
                        "gh api -X PATCH repos/{owner}/{repo}/releases/5 --input body.json -F draft=true"):
            with self.subTest(command=command):
                for agent, payload in self.payloads(command):
                    self.assertDenied(self.judge(agent, payload), "created as drafts", agent)
        for command in ("gh release create v1 --notes --draft --draft", "gh release create v1 -n x -d",
                        "gh release create v1 --title=x --draft", "gh release create v1 --verify-tag --draft x.zip",
                        "/w/claude-release-tags/bin/gh release create v1 --draft",
                        'gh release create "${TAG}" --title "${TAG}" --notes "" --draft',
                        "gh api -X POST repos/{owner}/{repo}/releases -f tag_name=v1 -F draft=true"):
            self.assertPasses(command)

    def test_the_workshops_two_commands_are_left_to_the_rendered_rule_where_it_asks(self):
        cloud = {"CLAUDE_CODE_REMOTE": "true"}
        prompts = [rule["pattern"] for rule in codex_rules(ROOT / ".codex/rules/github.rules") if rule["decision"] == "prompt"]
        for command in (self.TAG, self.PUBLISH):
            with self.subTest(command=command):
                self.assertTrue(claude_rule_matches(command, RENDERED_ASK))
                self.assertTrue(codex_rule_matches(command, prompts))
                for mode in ("default", "acceptEdits"):
                    self.assertAllowed(self.judge("claude", {**claude(command, mode), "cwd": str(self.root)}, env=cloud))
                for mode in ("auto", "bypassPermissions"):
                    self.assertDenied(self.judge("claude", {**claude(command, mode), "cwd": str(self.root)}, env=cloud), QUEUE)
                self.assertAllowed(self.judge("codex", {**claude(command), "cwd": str(self.root)}))
                self.assertAsksPA(self.judge("claude", {**claude(command), "cwd": str(self.root)}))
                self.assertDenied(self.judge("antigravity", antigravity(command)), QUEUE, "antigravity")
        # Codex reads the words of one plain command only.
        for command in (f"{self.TAG}; ls", f"command {self.TAG}", self.TAG.replace("alpha", "'alpha'"),
                        f"bash -lc '{self.TAG}'", f"{self.TAG}\nls"):
            with self.subTest(command=command):
                self.assertDenied(self.judge("codex", {**claude(command), "cwd": str(self.root)}), QUEUE)

        self.assertAllowed(self.judge("codex", {**claude("git push --tags"), "cwd": str(self.root)}))
        # Claude Code's rendered pattern holds one space between two words.
        self.assertDenied(self.judge("claude", {**claude(self.TAG.replace(" -B", "  -B"), "default"),
                                                "cwd": str(self.root)}, env=cloud), QUEUE)

    def test_context_mode_refuses_both_operations(self):
        for command in (self.TAG, self.PUBLISH, self.TAGS[0], self.PUBLICATIONS[3], self.TAGS[5]):
            for agent, payload in shell_payloads(command, cwd=str(self.root)):
                if "ctx_" in payload.get("tool_name", ""):
                    with self.subTest(command=command, agent=agent):
                        self.assertDenied(self.judge(agent, payload), "", agent)


def codex_rule_matches(command, rules):
    """Whether a rendered prefix_rule matches the argument vector of COMMAND, as Codex reads it."""
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    return any(len(words) >= len(rule) and all(word in part if isinstance(part, list) else word == part
                                               for word, part in zip(words, rule)) for rule in rules)


class CarrierTest(unittest.TestCase):
    """What carries each refusal of the guard's suite (#303). A family of refusals can leave the guard
    only when the rendered rules of every client refuse all its commands. None can today: each has
    forms that neither Claude Code's nor Codex's rules match, and Antigravity has no rendered rule
    (GA5). This test fails when that changes, which is the signal to move the family."""

    def families(self):
        def pick(*words):
            return [command for command in ALWAYS_DENIED if any(word in command for word in words)]

        hooks = pick("--no-verify", "commit -n", "commit -anm", "hooksPath", "hookspath", "alias.", "gh alias", "owner/repo alias")
        families = {
            "push to main": [c for c in pick("main", "ma\"\"in", "master") if c not in hooks],
            "force push, every branch, remote deletion": [c for c in pick(
                " --force", " -f origin", "+feat", "--delete", " :feat", "--all", "heads/*", "origin :", "-fu", "-uf",
                "--forc ", "--del ") if c not in hooks],
            "skipped hooks and aliases": hooks + test_guard.HooksPathTest.REFUSED + test_guard.HooksPathTest.ALIASES,
            "merge and ready": pick(" merge ", " ready ", "/merge", "mergePull", "markPull", "enablePull"),
            "stacks and Agent Merge": pick("stack", "agent-merge", "merge-async"),
            "releases are created as drafts": pick(" release ", "/releases"),
            "forced local branch deletion": test_guard.GuardTest.BRANCH_FORCE_DELETES,
            "abandoned branch deletion": test_guard.GuardTest.ABANDONED_DELETES,
            "contents of another repository": test_guard.GuardTest.CROSS_REPO_WRITES,
            "posts in a repository PA does not own": test_guard.UpstreamPostTest.POSTS + test_guard.UpstreamPostTest.GRAPHQL,
            "ref, secret and variable writes": CODEX_REST_DENIES + SPELLING_DENIES,
        }
        self.assertEqual(set(ALWAYS_DENIED) - {c for commands in families.values() for c in commands}, set())
        return families

    def test_no_refusal_family_is_wholly_carried_by_the_rendered_rules(self):
        for base in (ROOT, ROOT / "harness" / "bindings"):
            deny = json.loads((base / ".claude/settings.json").read_text())["permissions"]["deny"]
            forbidden = [rule["pattern"] for rule in codex_rules(base / ".codex/rules/github.rules")
                         if rule["decision"] == "forbidden"]
            for family, commands in self.families().items():
                with self.subTest(base=base, family=family):
                    self.assertTrue([c for c in commands if not claude_rule_matches(c, deny)],
                                    "Claude Code's rendered deny carries this whole family")
                    self.assertTrue([c for c in commands if not codex_rule_matches(c, forbidden)],
                                    "Codex's rendered rules carry this whole family")

    def test_antigravity_has_no_rendered_rule_yet(self):
        # When GA5 (#304) adds its adapter, compare each family with Antigravity's rules above too.
        self.assertNotIn(".agents", (ROOT / "harness" / RENDERER).read_text())


class PathSpellingTest(ApprovalAssertions):
    """Issue #406: GitHub reads `//`, `/./`, a final `/.`, `%2F` and `%2E` as the plain path, and gh drops a
    `#fragment`, so the rules read them that way too. A write through `..` is refused."""

    REPO = "repos/{owner}/{repo}"
    DISPATCH = "actions/workflows/release-write.yml/dispatches"

    def test_the_release_write_workflow(self):
        for path in (
            f"{self.REPO}/actions/workflows/./release-write.yml/dispatches",
            f"{self.REPO}/actions//workflows/release-write.yml/././/dispatches",
            f"{self.REPO}/actions/workflows%2Frelease-write.yml%2fdispatches",
            f"{self.REPO}/actions/workflows/%2E/release-write.yml/dispatches",
            f"{self.REPO}/{self.DISPATCH}/.",
            f"{self.REPO}/{self.DISPATCH}#x",
            f"{self.REPO}/{self.DISPATCH}/.?a=b",
            f"./{self.REPO}/{self.DISPATCH}",
            "repos/$R/actions/./workflows/release-write.yml/dispatches#x",
        ):
            self.assertRefused(f"gh api -X POST {path} -f ref=main", "Release write workflow")
        for command in (
            f"gh api -X POST '{self.REPO}/actions/'.'/workflows/release-write.yml/dispatches' -f ref=main",
            f"bash -c 'gh api -X POST {self.REPO}/actions/./workflows/release-write.yml/dispatches -f ref=main'",
            f'x="$(gh api -X POST {self.REPO}/actions//workflows/release-write.yml/dispatches -f ref=main)"',
            f"gh api -f ref=main -X POST {self.REPO}/actions//workflows/release-write.yml/dispatches>log",
        ):
            self.assertRefused(command, "Release write workflow")

    def test_release_tags(self):
        for path in ("git/refs//tags/stable", "git/./refs/tags/organon/v1", "git/refs%2Ftags%2Fstable", ".//git/refs/tags/stable#x"):
            self.assertRefused(f"gh api -X DELETE {self.REPO}/{path}", "release tag")
            self.assertRefused(f"gh api -X PATCH {self.REPO}/{path} -f sha=a", "release tag")
        for path in ("git/./refs", "git//refs", "git/refs/.", "git/refs#x"):
            self.assertNeedsPA(f"gh api -X POST {self.REPO}/{path} -f ref=refs/tags/organon/v1 -f sha=a", "release tag")
        self.assertNeedsPA(f'gh api -X POST "{self.REPO}/git//refs" -f "ref=$ref" -f sha=a', "release tag")

    def test_a_path_that_starts_in_an_expansion(self):
        for path in ("$P/contents/.github/./workflows/ci.yml", "$P/contents/%2egithub/workflows/ci.yml",
                     "repos/$(cat r)/contents/.github//workflows/ci.yml",
                     "repos/$(head -n 1 r)/contents/.github//workflows/ci.yml",
                     "${P:=repos/o/n}/contents/.github//workflows/ci.yml"):
            # The repository is hidden too, which no approval lifts (#427).
            self.assertRefused(f'gh api -X PUT "{path}" -f content=eA==', "write OWNER/NAME out")
        self.assertRefused('gh api -X POST "$P/git/./trees" --input tree.json', "write OWNER/NAME out")
        self.assertRefused('gh api -X DELETE "repos/$(git config -z r)/git//refs/tags/stable"')
        self.assertRefused('gh api -X POST "repos/$(cat r)/actions//workflows/release-write.yml/dispatches" -f ref=main',
                           "Release write workflow")

    def test_the_rules_that_read_the_command_as_text(self):
        self.assertRefused("gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/./merge", "PA merges")
        self.assertRefused("gh api -X PUT repos/folotp/pa-agent-kit/pulls%2F5//merge", "PA merges")
        # A field that holds the same text, before the endpoint, hides nothing.
        self.assertRefused("gh api -X PUT -f a=repos/folotp/pa-agent-kit//pulls/5/merge "
                           "repos/folotp/pa-agent-kit//pulls/5/merge", "PA merges PRs")
        self.assertRefused("gh api -X PUT repos//folotp/./network-config/contents/a.md -f content=eA==",
                           "written only in this checkout's repository")
        self.assertRefused("gh api -X POST repos/./cli//cli/issues -f title=x", "cli/cli")
        self.assertRefused("gh api graphql/. -F query=@doc.graphql", "GraphQL document from a file")
        self.assertRefused("gh api ./graphql#x --input doc.json", "GraphQL document from a file")

    def test_the_plain_reading_hides_nothing(self):
        """/code-review high on the #406 change."""
        for command in ("git push origin 'fix/gh-api#406:main'", "git push -o gh-api origin 'x#y:main'",
                        "git push -o gh api 'x#y:main'"):
            self.assertRefused(command, "pushes to main")
        encoded = "repos%2Ffolotp%2Fpa-agent-kit%2F"
        padding = "a" * 17000
        for command in (
            f"gh api -X DELETE '{encoded}git%2Frefs%2Ftags%2Fstable?a=b'",
            f"gh api -X DELETE {self.REPO}/git//refs/tags/stable -f 'x=a\bb'",
            f"gh api -X DELETE {self.REPO}/git//refs/tags/stable -f $'x=a\\bb'",
        ):
            self.assertRefused(command, "release tag")
        self.assertNeedsPA(f"gh api -X PUT '{encoded}contents%2F.github%2Fworkflows%2Fci.yml?x=1' -f content=eA==",
                           ".github/workflows/")
        self.assertRefused("gh api -X POST 'repos%2Fcli%2Fcli%2Fissues?x=1' -f title=x", "cli/cli")
        self.assertRefused("gh api 'graphql#a=1' -F query=@doc.graphql", "GraphQL document from a file")
        self.assertRefused(f"gh api -X DELETE {self.REPO}/git/refs%2Ftags/stable#{padding}", "in time")
        self.assertRefused(f"gh api -X DELETE \"{'$a' * 65}/git//refs/tags/stable\"")
        self.assertPasses(f"gh api -X PUT {self.REPO}/contents/a.bin -f content=//{padding}")
        # A long word outside a gh api call is no endpoint.
        self.assertPasses("cat > data.json <<'EOF'\n{\"repo\":\"https://github.com/o/r\",\"api\":\"" + padding + "\"}\nEOF")
        self.assertRefused("gh api graphql// -F query=@doc.graphql", "GraphQL document from a file")

    def test_a_long_call_is_judged_in_time(self):
        for word in ("$a//", "$a__", "a//b ", "/./%2E", "//" + ")" * 16300 + "a ", "/" + "%" * 16300 + " "):
            # Twice this size takes the other rules most of the deadline, with or without the path filter.
            command = f"gh api -X POST {self.REPO}/issues/5/comments -f body=\"{word * (95000 // len(word))}\""
            payload = {**claude(command), "cwd": str(self.root)}
            with self.subTest(word=word):
                result = self.judged_in_time(lambda: self.judge("claude", payload, env={"HARNESS_SETTINGS_ABSENT": "1"}))
                self.assertNotIn("Traceback", result.stderr)

    def test_options_in_a_variable_before_the_path_do_not_hide_it(self):
        """Issue #424: gh api takes one argument, so the word after a lone expansion is the endpoint."""
        write = f"{self.REPO}/contents/.github/workflows/ci.yml -f message=x"
        self.assertNeedsPA(f"gh api -X PUT $FLAGS {write}", ".github/workflows/")
        # Of two, the first may be the endpoint and the second an option that takes the path as its value.
        self.assertRefused(f"gh api -X PUT $A $B {write}")
        self.assertRefused("gh api -X POST $FLAGS repos/cli/cli/issues -f title=x", "cli/cli")
        self.assertRefused("gh api $FLAGS graphql -F query=@doc.graphql", "GraphQL document from a file")
        self.assertRefused(f"gh api -X POST $FLAGS {self.REPO}/{self.DISPATCH} -f ref=main", "Release write workflow")
        self.assertPasses(f"gh api -X PUT $FLAGS {self.REPO}/contents/a.md -f message=x")
        self.assertPasses(f'gh api -X POST $FLAGS {self.REPO}/issues/5/comments -f body="a $X b c"')

    def test_a_write_through_a_parent_segment_is_refused(self):
        for command in (
            f"gh api -X PATCH {self.REPO}/issues/../git/x/%2e%2E/refs/heads/feat -f sha=a",
            f"gh api -X PUT {self.REPO}/contents/docs/../.github/x/../workflows/ci.yml -f content=eA==",
            f'gh api -X POST "{self.REPO}/issues/$(cat n)/../../git/refs" -f sha=a',
            f"gh api -X POST {self.REPO}/issues/$n/.. -f title=x",
            f"gh api -X PUT '{self.REPO}/contents/a b/../.github/x/../workflows/ci.yml' -f content=eA==",
        ):
            self.assertRefused(command, "write the path out")
        # Another rule names these first.
        self.assertRefused(f"gh api -X POST {self.REPO}/issues/../{self.DISPATCH} -f ref=main")
        self.assertRefused(f"gh api -X DELETE {self.REPO}/issues/%2e%2E/git/refs/tags/stable")
        self.assertRefused(f"gh api -X POST https://api.github.com//repos/folotp/pa-agent-kit/./{self.DISPATCH} -f ref=main")

    def test_other_calls_pass(self):
        for command in (
            f"gh api {self.REPO}/git//refs/tags",
            f"gh api {self.REPO}/issues/../pulls",
            "gh api https://api.github.com/repos/folotp/pa-agent-kit/pulls",
            f"gh api -X POST {self.REPO}/issues/5/comments -f body='see ../a//b, 50% and repos/o/r//git/refs/tags/x #5'",
            f"gh api -X POST {self.REPO}/issues/5//comments -f body=https://github.com/folotp/pa-agent-kit/pull/5#top",
            f"gh api -X POST '{self.REPO}/labels' -f name='area: harness' -f color=ffffff",
            f"gh api -X PATCH {self.REPO}/labels/area%3A%20harness -f color=ffffff",
            f'gh api -X POST "{self.REPO}/issues/${{n#../}}/comments" --input body.json',
            f'gh api -X POST "{self.REPO}/issues/$(cat ../n)/comments" --input body.json',
            f"gh api {self.REPO}/pulls --jq '.[] | .head.ref // \"\"'",
        ):
            self.assertPasses(command)


if __name__ == "__main__":
    unittest.main()
