"""PA's approval of `issue-triage take` and `migrate` (ADR 0001 D6 and D11, #240).

The policy's row must stay an `ask` that both clients render, and every spelling that runs either command must
reach PA or be refused: the rendered rules carry the literal forms, the guard every other one. Antigravity has no
rule that asks PA, so the guard refuses both commands there (#404).
"""

import json
import re
import subprocess
import sys
import unittest

import test_guard_approvals as approvals
from test_github_policy import codex_rules
from test_guard import ROOT, antigravity, claude, claude_rule_matches
from triage_ids import covers

ROW = "triage_take_or_migrate"
COMMANDS = ("take", "migrate")
# Forms that a client's own rule must ask about, in Claude Code and in Codex.
RENDERED = [
    "issue-triage {c} 5",
    "harness/issue-triage {c} 5",
    "./harness/issue-triage {c} 5",
    ".harness/issue-triage {c} 5",
    "./.harness/issue-triage {c} 5",
    "python3 harness/issue-triage {c} 5",
    "python3 .harness/issue-triage {c} 5",
    "./dev x harness/issue-triage {c} 5",
    "./dev x .harness/issue-triage {c} 5",
]
# Forms that only Claude Code's patterns can express beside the guard.
CLAUDE_ONLY = [
    "python3 -IB harness/issue-triage {c} 5",
    "./dev x python3 harness/issue-triage {c} 5",
]
# Forms that no rendered rule matches.
GUARD_ONLY = [
    "/usr/bin/python3 -IB harness/issue-triage {c} 5",
    "python3.13 harness/issue-triage {c} 5",
    "$PWD/harness/issue-triage {c} 5",
    "cd harness && ./issue-triage {c} 5",
    "env X=1 harness/issue-triage {c} 5",
    "command harness/issue-triage {c} 5",
    "uv run harness/issue-triage {c} 5",
    "mise exec -- harness/issue-triage {c} 5",
    "bash -c 'harness/issue-triage {c} 5'",
    "echo $(harness/issue-triage {c} 5)",
    "harness/issue-triage '{c}' 5",
    "harness/issue-triage 2>/dev/null {c} 5",
    "T=harness/issue-triage; $T {c} 5",
    "harness/issue-tria* {c} 5",
    "harness/iss*-triage {c} 5",
    "harness/*triage {c} 5",
    "python3 h*/i*e {c} 5",
    "T=harness/iss*; $T {c} 5",
    "echo 'harness/issue-triage {c} 5' | sh",
    "printf 'harness/issue-triage {c} 5' | env X=1 /bin/bash -s",
    "sh <(echo 'harness/issue-triage {c} 5')",
    "rg x <(harness/issue-triage {c} 5)",
    "harness/issue-triage ask 5 --question \"$(harness/issue-triage {c} 5)\"",
    "harness/issue-triage ask 5 --question 'x' && harness/issue-triage {c} 5",
    "python3 -c \"import subprocess; subprocess.run(['harness/issue-triage', '{c}', '5'])\"",
]
HIDDEN = [
    'c=take; harness/issue-triage "$c" 5',
    "harness/issue-triage $(echo take) 5",
    "harness/issue-triage {take,5}",
    "echo take 5 | xargs harness/issue-triage",
]
OTHERS = [
    "harness/issue-triage claim 5",
    "harness/issue-triage apply 5 --json",
    "harness/issue-triage preview 5",
    "./dev x harness/issue-triage queue owner",
    "python3 harness/issue-triage release 5",
    'harness/issue-triage ask 5 --question "May I take $n?"',
    "harness/issue-triage ask 5 --question 'take 6 or migrate 7?'",
    "harness/issue-triage create --title 'x' --body-file body.md",
    "harness/issue-triage ask 5 --question 'May I run issue-triage take 5?'",
    "harness/issue-triage create --title 'issue-triage take fails' --body-file body.md",
    "harness/issue-triage close 5 --why=\"issue-triage migrate 7 did it\"",
    "rg 'issue-triage (take|migrate)' docs",
    "cat docs/x.md | grep 'issue-triage take' | head -5",
    "echo \"$n take 5\"",
    "cat harness/issue-triage",
    "grep -n 'issue-triage take' harness/issue-triage.md",
    "git commit -m 'feat: issue-triage take asks PA'",
    "gh issue comment 5 --body 'run issue-triage take 5'",
    "python3 -m unittest tests/test_issue_triage_approval.py",
]


def forms(templates):
    return [template.replace("{c}", command) for template in templates for command in COMMANDS]


@covers("AT-CD-16")
class PolicyRowTest(unittest.TestCase):
    def test_the_row_asks_for_both_commands(self):
        rows = {row["id"]: row for row in json.loads((ROOT / "harness/github-policy.json").read_text())["operations"]}
        self.assertIn(ROW, rows, "the policy lost the row of take and migrate")
        self.assertEqual(rows[ROW]["decision"], "ask")
        for command in COMMANDS:
            self.assertIn(["harness/issue-triage", command], rows[ROW]["prefixes"])
            self.assertIn([".harness/issue-triage", command], rows[ROW]["prefixes"])

    def test_each_client_asks_for_the_literal_forms(self):
        asks = json.loads((ROOT / ".claude/settings.json").read_text())["permissions"]["ask"]
        prompts = [rule["pattern"] for rule in codex_rules(ROOT / ".codex/rules/github.rules")
                   if rule["decision"] == "prompt"]
        for command in forms(RENDERED):
            with self.subTest(command=command):
                self.assertTrue(claude_rule_matches(command, asks))
                self.assertTrue(approvals.codex_rule_matches(command, prompts))
        for command in forms(CLAUDE_ONLY):
            with self.subTest(command=command):
                self.assertTrue(claude_rule_matches(command, asks))


class GuardTest(approvals.ApprovalAssertions):
    def judged(self, agent, command, mode="default", **options):
        payload = antigravity(command) if agent == "antigravity" else {**claude(command, mode), "cwd": str(self.root)}
        return self.judge(agent, payload, **options)

    @covers("AT-CD-12", "AT-CD-16")
    def test_every_spelling_needs_pa_and_names_the_queue(self):
        for command in forms(CLAUDE_ONLY + GUARD_ONLY) + HIDDEN:
            self.assertNeedsPA(command, "issue-triage take")
            with self.subTest(command=command):
                self.assertDenied(self.judged("codex", command), "issue-triage ask", "codex")

    @covers("AT-CD-12", "AT-CD-15", "AT-CD-16")
    def test_a_literal_form_goes_to_the_rule_that_reaches_pa_and_is_queued_elsewhere(self):
        cloud = {"CLAUDE_CODE_REMOTE": "true"}
        for command in forms(RENDERED):
            with self.subTest(command=command):
                self.assertAsksPA(self.judged("claude", command), "issue-triage take")
                self.assertAllowed(self.judged("codex", command))
                self.assertAllowed(self.judged("claude", command, env=cloud))
                for refused in (self.judged("claude", command, mode="bypassPermissions"),
                                self.judged("claude", command, mode="auto", env=cloud)):
                    self.assertDenied(refused, "issue-triage ask", "claude")

    @covers("AT-CD-23")
    def test_antigravity_is_refused_both_commands_in_every_form(self):
        for command in forms(RENDERED + CLAUDE_ONLY + GUARD_ONLY) + HIDDEN:
            with self.subTest(command=command):
                result = self.judged("antigravity", command)
                self.assertDenied(result, "#404", "antigravity")
                self.assertDenied(result, "issue-triage ask", "antigravity")

    @covers("AT-CC-03")
    def test_no_other_subcommand_needs_an_approval_in_any_client(self):
        settings = json.loads((ROOT / ".claude/settings.json").read_text())["permissions"]
        stopped = [rule["pattern"] for rule in codex_rules(ROOT / ".codex/rules/github.rules") if rule["decision"] != "allow"]
        names = subprocess.run([sys.executable, str(ROOT / "harness/issue-triage"), "--help"], capture_output=True, text=True)
        others = set("|".join(re.findall(r"issue-triage ([a-z|-]+)", names.stdout + names.stderr)).split("|")) - set(COMMANDS)
        self.assertLessEqual({"apply", "claim", "create", "relate", "queue"}, others)
        for name in sorted(others):
            command = "harness/issue-triage %s 5" % name
            with self.subTest(command=command):
                self.assertFalse(claude_rule_matches(command, settings["ask"] + settings["deny"]))
                self.assertFalse(approvals.codex_rule_matches(command, stopped))
                self.assertPasses(command)

    @covers("AT-CD-23")
    def test_every_other_subcommand_and_every_mention_passes(self):
        for command in OTHERS:
            self.assertPasses(command)


if __name__ == "__main__":
    unittest.main()
