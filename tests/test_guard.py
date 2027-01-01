"""Tests of the guard (harness/guard) and of its bindings.

The guard runs as a subprocess with each agent's payload shape: Claude Code and Codex
(`tool_name`, `tool_input.command`, `permission_mode`; deny = exit 2) and Antigravity
(`toolCall.name`, `toolCall.args.CommandLine`; deny = a JSON decision on stdout, exit 0).
It needs jq on the system PATH, as in a real hook.
"""

import fnmatch
import json
import os
import re
import resource
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "harness" / "guard"
# The hook timeout the bindings give the guard; past it a client lets the call through.
HOOK_TIMEOUT = json.loads((ROOT / "harness/bindings/.claude/settings.json").read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"]
# CPU seconds a guard run may take in a timing test. GitHub's runner needs 2 to 3 times those of a Mac
# (up to 7.6 s measured), and past the hook timeout itself a client lets the call through.
CPU_BUDGET = HOOK_TIMEOUT * 0.9
CLAUDE_MATCHER = "^(Bash|Edit|Write|MultiEdit|NotebookEdit|Read|Grep|Glob|mcp__.*__ctx_(execute|batch|index|search|resume|stats|doctor))$"
SYSTEM_PATH = "/usr/bin:/bin"

# Needs PA's approval (issue #305), so a refusal wherever the guard cannot ask.
PUBLISH = "gh api --method PATCH repos/folotp/pa-agent-kit/releases/5 -F draft=false"

ALWAYS_DENIED = [
    "git push origin main",
    "git push origin HEAD:main",
    "git push origin HEAD:refs/heads/main",
    "git -C /tmp/x push origin master",
    "cd /tmp && git push origin main",
    "git push --force origin feat",
    "git push -f origin feat",
    "git push --force-with-lease=feat origin feat",
    "git push origin +feat",
    "git push --delete origin feat",
    "git push origin :feat",
    "git commit --no-verify -m wip",
    "git push --no-verify origin HEAD:refs/heads/feat",
    "gh pr merge 83 --squash",
    "gh pr ready 83",
    "gh api -X PUT repos/o/r/pulls/83/merge",
    "ls; gh pr merge 83",
    # Session 24 (K3): quoting, escapes and continued lines are removed before matching.
    '"git" push origin main',
    "\\git push origin main",
    'git push origin "main"',
    "git push origin 'main'",
    'git push origin HEAD:"main"',
    "git push origin $'main'",
    'git push origin HEAD:ma""in',
    "git push origin \\\nmain",
    "git push \\\n  --force origin feat",
    # K3: every branch, wildcard and matching refspecs, combined and abbreviated flags.
    "git push origin --all",
    "git push origin 'refs/heads/*:refs/heads/*'",
    "git push origin :",
    "git push -fu origin feat",
    "git push -uf origin feat",
    "git push --forc origin feat",
    "git push --del origin feat",
    # K3: hooks skipped and verbs hidden on the command line.
    "git commit -n -m wip",
    "git commit -anm wip",
    "git -c core.hooksPath=/dev/null commit -m wip",
    "git -c core.hookspath=/dev/null commit -m wip",
    "git --config-env=core.hooksPath=EMPTY commit -m wip",
    "git -c alias.p=push p origin main",
    "git -c alias.c=commit c -m wip",
    # K2: flags before the verb, and the GraphQL mutations anywhere.
    "gh pr -R folotp/pa-agent-kit merge 5",
    "gh pr --repo folotp/pa-agent-kit ready 5",
    "gh pr -R folotp/pa-agent-kit merge --help",
    "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"X\"}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { markPullRequestReadyForReview(input: {pullRequestId: \"X\"}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {pullRequestId: \"X\"}) { clientMutationId } }'",
    # K8: releases are created as drafts. Publishing one needs PA's approval (test_guard_approvals.py).
    "gh release create plugin/v1.0.0",
    "gh release create plugin/v1.0.0 --notes x",
    "gh release create plugin/v1.0.0 --draft=false",
    "gh release -R o/r new plugin/v1.0.0",
    "gh api -X POST repos/o/r/releases -f tag_name=v1",
    "gh api repos/o/r/releases -f tag_name=v1",
    # Codex second read of 24b (C4): inherited flags before the command group.
    "gh -R owner/repo pr merge 5 --squash",
    "gh --repo owner/repo pr ready 5",
    "gh -R owner/repo release create v1 --notes x",
    "gh -R owner/repo api -X PUT repos/o/r/pulls/5/merge",
    # C5: a quoted separator must not cut a command in two; quoted text is not an option.
    "git -C '/tmp/a;b' push origin HEAD:main",
    'git -C "/tmp/a|b" push --force origin feat',
    "gh release create v1 --notes 'Use --draft for previews'",
    'gh release create v1 --notes "x -d y"',
    "gh release create v1 --title $'a --draft b'",
    # Issue #416: GitHub's stack extension merges, marks PRs ready and force-pushes, under each
    # name that runs it.
    "gh stack merge",
    "gh stack merge 415 --yes --squash",
    "gh stack merge --help",
    "gh -R owner/repo stack merge 415",
    "gh extension exec stack merge 415",
    "gh ext exec gh-stack merge 415",
    "/x/gh/extensions/gh-stack/gh-stack merge 415",
    "gh stack link --open 412 414",
    "gh stack link 412 414 --open=true",
    "gh stack alias",
    "gh stack alias st",
    "gh stack push",
    "gh stack push --remote origin",
    "gh stack sync --prune",
    "gh stack submit --auto",
    "gh stack submit --open",
    "command gh-stack push",
    # Found by the review of #418: the binary after any word, a flag before the verb, and a link that
    # pushes main.
    "harness/gh-token.sh claude -- gh-stack merge 5",
    "GH_TOKEN=x gh-stack push",
    "timeout 60 gh-stack push",
    "x=$(gh-stack push)",
    "bash -c 'gh-stack push'",
    "gh stack --open=true link 412 414",
    "gh stack --open link 412 414",
    "gh stack link main feat-a",
    "gh stack link feat-a master --base main",
    "bash -c 'gh stack merge 415'",
    # The path of a merge in a variable, which no pattern of the policy names.
    'gh api -X PUT "$BASE/pulls/5/merge-async"',
    'gh api --method put "agents/$BASE/pulls/5/agent-merge" --input body.json',
    # Issue #418: a stored gh alias hides the verb of every later command, whatever it expands to.
    "gh alias set m 'pr merge'",
    "gh alias set m 'stack merge'",
    "gh alias set --clobber m 'pr view'",
    "gh alias --clobber set m 'pr merge'",
    "gh alias set --shell m 'gh pr merge \"$1\"'",
    "gh -R owner/repo alias set m 'pr merge'",
    "/usr/local/bin/gh alias set m -",
    "gh alias import aliases.yml",
    "gh alias import - --clobber",
    "echo 'm: pr merge' | gh alias import",
    "bash -c 'gh alias set m \"pr merge\"'",
    "harness/gh-token.sh claude -- gh alias set m 'pr merge'",
]

ALWAYS_ALLOWED = [
    "git status",
    "git push origin HEAD:refs/heads/kit-core-guard",
    "git push origin feat-main",
    "git log --oneline main",
    "gh pr create --draft --base main --head feat",
    "gh pr view 83",
    "./dev gate",
    "./dev ci",
    "grep -n deploy docs/x.md",
    # Near misses of the session 24 patterns (K2, K3, K8).
    "git push origin HEAD:mainline",
    "git push origin feature/main-fix",
    "git push origin 'HEAD:refs/heads/feat'",
    "git push -o ci.skip origin HEAD:refs/heads/feat",
    "git push -u origin HEAD:refs/heads/feat",
    "git log --grep main",
    "git commit -m 'fix n'",
    "git commit -sm wip",
    "git commit --amend --no-edit",
    "git -C /tmp/x status",
    "git config --get core.hooksPath",
    "gh pr view 5",
    "gh pr create --title 'ready to merge' --body x",
    "gh pr -R folotp/pa-agent-kit view 5",
    "gh release create v1 --draft",
    "gh release create plugin/v1.0.0 -d --notes x",
    "gh release create plugin/v1.0.0 --draft=true",
    "gh release view plugin/v1.0.0",
    "gh release upload plugin/v1.0.0 x.zip",
    "gh api repos/o/r/releases",
    "gh api -X POST repos/folotp/r/releases -F draft=true -f tag_name=v1",
    # Near misses of the Codex C4 and C5 fixes.
    "gh -R owner/repo pr view 5",
    "gh --repo owner/repo release view v1",
    "gh -R owner/repo release create v1 --draft --notes 'a; b'",
    "bash -c 'gh release create v1 --draft'",
    "git commit -m 'fix; see -n'",
    "git -C '/tmp/a;b' push origin HEAD:refs/heads/feat",
    # Issue #416: a stack can still be created, read, extended and dissolved.
    "gh stack view --json",
    "gh stack link 412 414",
    "gh stack link feat-merge feat-push",
    "gh stack init feat-a",
    "gh stack rebase --upstack",
    "gh stack unstack 415",
    "gh stack add -Am 'handle --open in link'",
    "git -C ../gh-stack push origin HEAD:refs/heads/feat",
    "git --git-dir=/x/gh-stack push origin HEAD:refs/heads/feat",
    "gh stack link --base main feat-a feat-b",
    "gh stack link feat-a feat-main --base=master",
    'gh api "agents/$BASE/pulls/5/agent-merge"',
    "gh api -X POST repos/{owner}/{repo}/stacks -F 'pull_requests[]=412' -F 'pull_requests[]=414'",
    "gh api -X POST repos/{owner}/{repo}/stacks/415/add -F 'pull_requests[]=416'",
    "gh api -X POST repos/{owner}/{repo}/stacks/415/unstack",
    "gh extension list",
    "git stash push -m 'gh stack'",
    # Issue #418: reading and removing gh aliases.
    "gh alias list",
    "gh alias delete m",
    "gh alias delete --all",
    "gh alias delete set",
]

RELEASES = [
    "./dev deploy --domain light",
    "./dev apply",
    '"./dev" deploy --check',
    "'./dev' 'apply'",
    "/x/repo/.harness/dev deploy --check",
    "mise exec -- ./dev deploy --restart",
    "bash -c './dev apply'",
    "harness/gate release deploy",
    ".harness/gate --stage2 deploy",
]


def rendered_policy_samples():
    """(Claude permissions key, command) for each Bash rule the renderer wrote for the workshop.

    Read from the generated `.claude/settings.json`, not from the policy, so that the guard's own
    projection of github-policy.json is checked against what github_policy.py actually renders.
    In a sample, `*repos/*/` becomes gh's placeholders for the current repository and every other `*` an
    argument.
    """
    permissions = json.loads((ROOT / ".claude" / "settings.json").read_text())["permissions"]
    for key in ("ask", "deny"):
        for rule in permissions[key]:
            pattern = rule[len("Bash("):-1]
            yield key, pattern.replace("*repos/*/", "repos/{owner}/{repo}/").replace("*", "7")


def run_guard(agent, payload, env=None, path=SYSTEM_PATH, guard=GUARD):
    """The guard's result on PAYLOAD, with the output that `assertAllowed` expects as `allowed_output`."""
    full_env = {"PATH": path}
    full_env.update(env or {})
    data = payload if isinstance(payload, str) else json.dumps(payload)
    result = subprocess.run(
        ["/bin/bash", str(guard), agent], input=data, env=full_env, capture_output=True, text=True, timeout=30
    )
    tool = payload.get("tool_name") if isinstance(payload, dict) else None
    listed = tool in ALLOWED_CONTEXT_MODE and (Path(guard).parent.parent / ".claude/settings.json").exists()
    result.allowed_output = ALLOW if agent == "claude" and listed else ""
    return result


def claude(command, mode="default", tool="Bash"):
    return {"tool_name": tool, "tool_input": {"command": command}, "permission_mode": mode, "cwd": "/x"}


def antigravity(command, tool="run_command"):
    return {"toolCall": {"name": tool, "args": {"CommandLine": command, "Cwd": "/x"}}, "conversationId": "c"}


# context-mode's tool names as each client spells them: Claude Code names the plugin's server
# `plugin_context-mode_context-mode`; Codex replaces hyphens with underscores in a server name.
CONTEXT_MODE = {"claude": "mcp__plugin_context-mode_context-mode__", "codex": "mcp__context_mode__"}
CONTEXT_MODE_AGENTS = tuple(CONTEXT_MODE)
# The tools that the guard answers `allow` for in Claude Code (issue #492), and that answer.
ALLOWED_CONTEXT_MODE = tuple(CONTEXT_MODE["claude"] + "ctx_" + tool for tool in (
    "execute", "batch", "index", "search", "resume", "stats", "doctor"))
ALLOW = ('{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"allow","permissionDecisionReason":'
         '"harness guard: the repository allows this context-mode tool, and no rule refuses the call"}}\n')


def context_mode(agent, tool, args, mode="default"):
    return {"tool_name": CONTEXT_MODE[agent] + tool, "tool_input": args, "permission_mode": mode, "cwd": "/x"}


def empty_alternatives(source):
    """The numbers of the lines of a bash script where a regular expression (after `=~`, or in a `…_re` variable)
    has an empty alternative: `(|`, `|)`, `()` or `||`."""
    found = []
    for number, line in enumerate(source.splitlines(), 1):
        match = re.search(r"(?:=~\s+|\b\w+_re=)(.*)", line)
        if line.lstrip().startswith("#") or not match:
            continue
        pattern = re.sub(r"\\.", "x", match[1])
        pattern = re.sub(r"\[\^?\]?(?:\[:\w+:\]|[^\]])*\]", "x", pattern)  # a bracket expression holds no operator
        pattern = re.split(r"\s(?:&&|\|\||\]\])(?:\s|$)", pattern)[0]
        if re.search(r"\((?:\||\))|\|(?:\||\))", pattern):
            found.append(number)
    return found


class GuardAssertions(unittest.TestCase):
    def assertDenied(self, result, message="", agent="claude"):
        if agent == "antigravity":
            self.assertEqual(result.returncode, 0, result.stderr)
            decision = json.loads(result.stdout)
            self.assertEqual(decision["decision"], "deny")
            self.assertIn(message, decision["reason"])
        else:
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn(message, result.stderr)

    def assertAllowed(self, result):
        # An empty stderr too: a Bash error in the guard (a misspelled command, a bad test) prints
        # there and lets the call pass, which would read as an allow.
        # The output is empty, or `allow` for a context-mode tool on the repository's list (issue #492).
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, getattr(result, "allowed_output", ""))
        self.assertEqual(result.stderr, "")

    def assertAsksPA(self, result, message=""):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        decision = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "ask")
        self.assertIn(message, decision["permissionDecisionReason"])

    # The environment of the guard runs of the two helpers below, unless a call gives its own `env`.
    ENV = None

    def assertDeniedEverywhere(self, command, *messages, tools="", cwd="/x", env=None):
        """Every shell tool whose name holds TOOLS refuses COMMAND, with each of MESSAGES."""
        for agent, payload in shell_payloads(command, cwd=cwd):
            tool = payload.get("tool_name", "")
            if tools in tool:
                with self.subTest(command=command, agent=agent, tool=tool, env=env):
                    result = run_guard(agent, payload, env=env or self.ENV)
                    for message in messages or ("",):
                        self.assertDenied(result, message, agent)

    def assertAllowedEverywhere(self, command, batch=True, cwd="/x", env=None):
        """Every shell tool passes COMMAND; without BATCH, all but ctx_batch, which runs its
        commands one by one and judges the text as written (as for #212)."""
        for agent, payload in shell_payloads(command, cwd=cwd, batch=batch):
            with self.subTest(command=command, agent=agent, tool=payload.get("tool_name"), env=env):
                self.assertAllowed(run_guard(agent, payload, env=env or self.ENV))

    def judged_in_time(self, call, budget=CPU_BUDGET):
        """The result of CALL, a guard run, after checking its time.

        The budget is CPU time of the guard and every process it waited for (jq, git), which the
        machine's load does not change: the suite runs its shards in parallel, and wall time then
        grew past 5 s for a run that takes 1.5 s alone, on main as on this branch. Wall time is
        bounded by the hook timeout itself, past which a client lets the call through. The deadline
        of the guard (issue #382) denies before that and hides the CPU time of the judge it stops, so
        a verdict of the deadline fails here: a rule must decide.
        """
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        start = time.monotonic()
        result = call()
        wall = time.monotonic() - start
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu = after.ru_utime - before.ru_utime + after.ru_stime - before.ru_stime
        self.assertNotIn("takes too long to judge", result.stdout + result.stderr)
        self.assertLess(cpu, budget, "CPU seconds of the guard and its children")
        self.assertLess(wall, HOOK_TIMEOUT, "wall seconds, against the hook timeout")
        return result


class GuardTest(GuardAssertions):
    def test_always_denied_in_every_agent_and_mode(self):
        for command in ALWAYS_DENIED:
            with self.subTest(command):
                self.assertDenied(run_guard("claude", claude(command)))
                self.assertDenied(run_guard("codex", claude(command, "bypassPermissions")))
                self.assertDenied(run_guard("antigravity", antigravity(command)), agent="antigravity")

    def test_no_agent_prints_the_sessions_credential(self):
        for command in ("gh auth token", "gh auth token --hostname github.com", "/usr/bin/gh auth token | cat",
                        "T=$(gh auth token)", "bash -c 'gh auth token'", "gh auth status --show-token",
                        "gh auth status --hostname github.com -t", "gh auth status -at", "gh auth status --show-token=true",
                        "gh auth status  -t", "gh auth status\t--show-token", "git credential-osxkeychain get < q",
                        "git-credential-store --file /x get < q",
                        "echo url=https://github.com | gh auth git-credential get", "git credential fill < q",
                        "git -C /x -c a.b=c credential fill"):
            with self.subTest(command):
                self.assertDenied(run_guard("claude", claude(command)), "prints the session's GitHub credential")
                self.assertDenied(run_guard("codex", claude(command)), "prints the session's GitHub credential")
                self.assertDenied(run_guard("antigravity", antigravity(command)), "gh api user", "antigravity")
        for command in ("gh auth status", "gh auth status --active --hostname github.com", "gh api user --jq .login",
                        "gh auth login", "gh auth setup-git", "git log --grep credential",
                        "git commit -m 'docs: never run gh auth token'",
                        "git -c 'credential.helper=!gh auth git-credential' ls-remote origin",
                        "cat > notes.md <<'EOF'\nNever run gh auth token.\nEOF"):
            with self.subTest(command):
                self.assertAllowed(run_guard("claude", claude(command)))

    def test_no_agent_reads_a_github_credential_from_the_keychain(self):
        for command in ("security find-internet-password -s github.com -w", "security dump-keychain -d login.keychain",
                        "security -q find-generic-password -s 'gh:github.com' -w"):
            with self.subTest(command):
                self.assertDenied(run_guard("claude", claude(command)), "from the Keychain")
        self.assertAllowed(run_guard("claude", claude("security find-generic-password -s hcp-terraform-token")))
        for item in ("github-owner-token", "github-app-key", "gh:github.com"):
            for command in (f"security find-generic-password -w -s {item}", f"security find-generic-password -s {item} -a claude -g"):
                with self.subTest(command):
                    self.assertDenied(run_guard("claude", claude(command)), "from the Keychain")
                    self.assertDenied(run_guard("codex", claude(command)), "from the Keychain")

    def test_release_handoff_uses_the_hooks_working_directory(self):
        payload = antigravity("./dev deploy")
        payload["toolCall"]["args"]["Cwd"] = "/a directory/repo"
        self.assertDenied(run_guard("antigravity", payload),
                          'PA runs in a terminal: cd "/a directory/repo" && ./dev deploy',
                          "antigravity")

    def test_ordinary_commands_pass_everywhere(self):
        for command in ALWAYS_ALLOWED:
            with self.subTest(command):
                self.assertAllowed(run_guard("claude", claude(command, "bypassPermissions")))
                self.assertAllowed(run_guard("codex", claude(command)))
                self.assertAllowed(run_guard("antigravity", antigravity(command)))

    def test_release_passes_where_a_prompt_is_answered(self):
        for mode in ("default", "acceptEdits", "plan", "auto"):
            for command in RELEASES:
                with self.subTest(mode=mode, command=command):
                    self.assertAllowed(run_guard("claude", claude(command, mode)))

    def test_release_is_denied_where_nobody_answers(self):
        for command in RELEASES:
            with self.subTest(command):
                self.assertDenied(run_guard("claude", claude(command, "bypassPermissions")), "permission mode 'bypassPermissions'")
                self.assertDenied(run_guard("codex", claude(command, "dontAsk")), "permission mode 'dontAsk'")
                self.assertDenied(run_guard("claude", claude(command, "")), "permission mode 'not given'")
                self.assertDenied(run_guard("claude", claude(command), {"CLAUDE_CODE_REMOTE": "true"}), "a cloud session")
                self.assertDenied(run_guard("antigravity", antigravity(command)), "release verbs", "antigravity")

    def test_baseline_recovery_requires_an_attended_session(self):
        for command in ("./dev gate --baseline HEAD", "mise exec -- ./dev gate --baseline HEAD",
                        ".harness/gate --baseline HEAD", ".harness/gate check --baseline HEAD"):
            with self.subTest(command=command):
                self.assertAllowed(run_guard("claude", claude(command)))
                self.assertDenied(run_guard("claude", claude(command), {"CLAUDE_CODE_REMOTE": "true"}), "baseline recovery")
                self.assertDenied(run_guard("codex", claude(command, "dontAsk")), "baseline recovery")
                self.assertDenied(run_guard("antigravity", antigravity(command)), "baseline recovery", "antigravity")
        self.assertAllowed(run_guard("codex", claude("./dev gate HEAD", "dontAsk")))

    def test_other_tools_are_not_judged(self):
        self.assertAllowed(run_guard("claude", claude("git push origin main", tool="Read")))
        self.assertAllowed(run_guard("codex", claude("*** push origin main", "bypassPermissions", tool="apply_patch")))
        self.assertAllowed(run_guard("antigravity", antigravity("git push origin main", tool="view_file")))

    def test_context_mode_code_gets_the_shell_policy(self):
        # Issue #135: ctx_execute and ctx_batch run shell text outside the Bash sandbox, so each
        # refusal and each pass of a Bash call holds through them, in both clients.
        for agent in CONTEXT_MODE_AGENTS:
            for command in ALWAYS_DENIED:
                with self.subTest(agent=agent, command=command):
                    self.assertDenied(run_guard(agent, context_mode(
                        agent, "ctx_execute", {"language": "shell", "code": command, "intent": "x"})))
                    self.assertDenied(run_guard(agent, context_mode(
                        agent, "ctx_batch", {"commands": ["git status", command], "queries": ["q"]})))
            for command in ALWAYS_ALLOWED:
                with self.subTest(agent=agent, command=command):
                    self.assertAllowed(run_guard(agent, context_mode(
                        agent, "ctx_execute", {"language": "shell", "code": command})))
                    self.assertAllowed(run_guard(agent, context_mode(
                        agent, "ctx_batch", {"commands": [command, "git status --short"], "queries": ["q"]})))

    def test_context_mode_refuses_every_rendered_policy_form(self):
        # Issue #335: the clients' rendered rules apply to their shell tool only, so an `ask`
        # run through ctx_execute or ctx_batch raised no prompt. The guard refuses there each
        # form the renderer wrote (ask, pa and a deny that GitHub does not enforce), and an
        # `ask` names the shell tool, where PA is asked. Every sample runs in both clients'
        # ctx_execute; the batch, wrapper and separator variants share one code path, so they
        # run in Claude Code only.
        for key, command in rendered_policy_samples():
            # A form the guard already refuses through Bash (a deny, or a form it decides
            # on content) keeps that refusal's more specific message.
            refused_anyway = run_guard("claude", claude(command)).returncode == 2
            message = "through the shell tool" if key == "ask" and not refused_anyway else ""
            with self.subTest(command=command):
                self.assertDenied(run_guard("codex", context_mode(
                    "codex", "ctx_execute", {"language": "shell", "code": command})), message)
                self.assertDenied(run_guard("claude", context_mode(
                    "claude", "ctx_batch", {"commands": ["git status", command], "queries": ["q"]})), message)
            for code in (command, f"cd /tmp && {command}"):
                with self.subTest(code=code):
                    self.assertDenied(run_guard("claude", context_mode(
                        "claude", "ctx_execute", {"language": "shell", "code": code})), message)

    def policy_form_payloads(self, script):
        """(agent, payload, reason) for each tool that the guard judges by the policy's forms, running SCRIPT.

        The guard drops a line that names no program it judges, so the scripts' other lines hold `git`. Each
        FORM in SCRIPT becomes a form that no other rule refuses for REASON: context-mode judges every
        rendered form, and the Codex shell tool only the patterns that Codex's own rules cannot express."""
        for tool, arguments in (("ctx_execute", {"language": "shell", "code": script.replace("FORM", "gh secret set X")}),
                                ("ctx_batch", {"commands": [script.replace("FORM", "gh secret set X")], "queries": ["q"]})):
            yield "claude", context_mode("claude", tool, arguments), "PA does it"
        call = "gh api --method DELETE repos/folotp/pa-agent-kit/actions/secrets/X"
        yield "codex", claude(script.replace("FORM", call), tool="exec_command"), "Codex's rules cannot express this form"

    def test_a_long_script_is_searched_for_policy_forms_in_time(self):
        # Issue #470: Bash compiled the forms again for each line, 5 s on macOS for these 400 lines, and a
        # busy machine then passed the deadline. The guard takes under 1 s now, and GitHub's runner 2 to 3
        # times that.
        lines = [f"echo 'through git {i}'" for i in range(400)]
        for agent, payload, _ in self.policy_form_payloads("\n".join(lines)):
            with self.subTest(agent=agent, tool=payload["tool_name"]):
                self.assertAllowed(self.judged_in_time(lambda: run_guard(agent, payload), HOOK_TIMEOUT * 0.35))
        for position in (0, 200, 400):
            script = "\n".join([*lines[:position], "FORM", *lines[position:]])
            for agent, payload, reason in self.policy_form_payloads(script):
                with self.subTest(agent=agent, tool=payload["tool_name"], position=position):
                    self.assertDenied(run_guard(agent, payload), reason)

    def test_a_policy_form_in_a_long_line_or_nested_code_is_refused(self):
        filler = "\n".join(f"ls git{i}" for i in range(20))
        for script in (f"FORM -f note={'a' * 9000}", f"{filler}\nbash -c 'FORM'"):
            for agent, payload, reason in self.policy_form_payloads(script):
                with self.subTest(agent=agent, tool=payload["tool_name"], script=script[-60:]):
                    self.assertDenied(run_guard(agent, payload), reason)

    def test_a_grep_that_fails_leaves_the_policy_forms_to_bash(self):
        # Only grep's "no line matches" may spare the forms: after any other status Bash judges every command.
        path = self.with_program("grep", "exit 2\n")
        for script in ("\n".join([*[f"ls git{i}" for i in range(20)], "FORM"]), f"FORM -f note={'a' * 9000}"):
            for agent, payload, reason in self.policy_form_payloads(script):
                with self.subTest(agent=agent, tool=payload["tool_name"], script=script[-60:]):
                    self.assertDenied(run_guard(agent, payload, path=path), reason)

    def test_a_grep_that_ends_at_a_match_does_not_spare_the_policy_forms(self):
        # A grep whose output is unread may end at its first match. Where a client ignores SIGPIPE, the
        # writer then fails with status 1, the one that grep gives for "no line matches". The script is
        # longer than a pipe holds.
        path = self.with_program("grep", "head -n 1 >/dev/null\nexit 0\n")
        script = "\n".join(["FORM", *[f"ls git{i}{'x' * 5000}" for i in range(30)]])
        for agent, payload, reason in self.policy_form_payloads(script):
            with self.subTest(agent=agent, tool=payload["tool_name"]):
                result = subprocess.run(["/bin/bash", str(GUARD), agent], input=json.dumps(payload), env={"PATH": path},
                                        capture_output=True, text=True, timeout=30, restore_signals=False)
                self.assertDenied(result, reason)

    def test_a_policy_form_in_a_field_value_of_a_long_script_is_refused(self):
        # The mask hides a field value from the first list of commands, so that list cannot answer for it. The
        # variable keeps the rule that reads a whole GraphQL document out of the way.
        filler = "\n".join(f"ls git{i}" for i in range(20))
        for mutation in ("updateRef", "deleteRef"):
            call = "M=mutation\ngh api graphql -f query=\"$M { %s(input: {refId: \\\"X\\\"}) { clientMutationId } }\"" % mutation
            for script in (f"{filler}\n{call}", f"{filler}\nbash -c '{call}'"):
                for agent, payload in (
                    ("claude", context_mode("claude", "ctx_execute", {"language": "shell", "code": script})),
                    ("claude", context_mode("claude", "ctx_batch", {"commands": [script], "queries": ["q"]})),
                    ("codex", claude(script, tool="exec_command")),
                ):
                    with self.subTest(agent=agent, tool=payload["tool_name"], mutation=mutation, nested="bash -c" in script):
                        self.assertDenied(run_guard(agent, payload))

    def test_the_callers_grep_options_do_not_spare_the_policy_forms(self):
        # macOS's grep still applies GREP_OPTIONS: with -x a form that starts a longer line matches nothing.
        filler = "\n".join(f"ls git{i}" for i in range(20))
        for script in (f"{filler}\nFORM --body y", f"FORM -f note={'a' * 9000}"):
            for agent, payload, reason in self.policy_form_payloads(script):
                for options in ("-x", "-v"):
                    with self.subTest(agent=agent, tool=payload["tool_name"], options=options, script=script[-60:]):
                        self.assertDenied(run_guard(agent, payload, env={"GREP_OPTIONS": options}), reason)

    def test_context_mode_refuses_the_forms_the_guard_decides_elsewhere(self):
        # Issues #331 and #335: the policy's `guard` forms (closures) have no rendered rule. The shell
        # tools' decision by author is in test_guard_approvals.py; context-mode refuses every closure
        # and names the shell tool, where the guard asks PA or lets the agent's own item pass.
        policy = json.loads((ROOT / "harness" / "github-policy.json").read_text())
        forms = [rule[len("Bash("):-1] for row in policy["operations"] for rule in row.get("guard", [])]
        self.assertTrue(forms)
        for form in forms:
            command = form.replace("*repos/*/", "repos/{owner}/{repo}/").replace("*", "7")
            for agent in CONTEXT_MODE_AGENTS:
                with self.subTest(agent=agent, command=command):
                    self.assertDenied(run_guard(agent, context_mode(
                        agent, "ctx_execute", {"language": "shell", "code": command})), "through the shell tool")
            for path in (".claude/settings.json", "harness/bindings/.claude/settings.json"):
                with self.subTest(path=path, form=form):
                    self.assertNotIn(f"Bash({form})", json.loads((ROOT / path).read_text())["permissions"]["ask"])

    def test_context_mode_policy_forms_match_however_the_words_are_spaced(self):
        # Code review: the shell splits words on any run of blanks, so a doubled space, a tab or
        # a continued line must not slip a form past the refusal.
        for code in ("gh  issue close 7", "gh\tissue close 7", "gh issue \\\n  close 7", "gh issue close\t7",
                     "git push  --follow-tags origin x", "gh api -X  PATCH repos/o/r/issues/7 -f state=closed",
                     "gh api --method PATCH repos/o/r/issues/7 -f state=closed",
                     "gh api repos/o/r/issues/7 -X PATCH -F state=closed", "gh api -XPATCH repos/{owner}/{repo}/pulls/7 -f state=closed"):
            with self.subTest(code=code):
                self.assertDenied(run_guard("claude", context_mode(
                    "claude", "ctx_execute", {"language": "shell", "code": code})), "through the shell tool")

    def test_context_mode_bare_prefixes_end_at_any_word_end(self):
        # Greptile on PR #339: a bare prefix closed by `)` or a backtick still runs the command.
        for agent in CONTEXT_MODE_AGENTS:
            for code in ("(gh pr close)", "x=$(git push --tags)", "echo `gh issue close`", "gh pr close; ls",
                         "gh pr close&& ls", "gh pr close|cat"):
                with self.subTest(agent=agent, code=code):
                    self.assertDenied(run_guard(agent, context_mode(
                        agent, "ctx_execute", {"language": "shell", "code": code})), "through the shell tool")
                    self.assertDenied(run_guard(agent, context_mode(
                        agent, "ctx_batch", {"commands": [code], "queries": ["q"]})), "through the shell tool")
        self.assertAllowed(run_guard("claude", context_mode(
            "claude", "ctx_execute", {"language": "shell", "code": "(gh pr closed-list)"})))

    def test_context_mode_passes_what_the_policy_does_not_render(self):
        # Reads, allowed rows and near misses of a rendered form still pass through context-mode.
        for agent in CONTEXT_MODE_AGENTS:
            for command in ("gh issue view 7", "gh issue list --state closed", "gh pr create --draft",
                            "gh pr comment 5 --body 'then gh issue close 7'", "gh issue closed-report",
                            "gh api repos/o/r/issues/7", "git push origin HEAD:refs/heads/feat",
                            "harness/issue-triage plan 5", "echo issue-triage-take"):
                with self.subTest(agent=agent, command=command):
                    self.assertAllowed(run_guard(agent, context_mode(
                        agent, "ctx_execute", {"language": "shell", "code": command})))

    def test_context_mode_policy_forms_fail_closed_without_the_policy(self):
        # A core without its github-policy.json cannot judge a context-mode call that names gh or
        # git; Bash calls and context-mode code that names neither are unaffected.
        with tempfile.TemporaryDirectory() as directory:
            core = Path(directory) / ".harness"
            core.mkdir()
            for name in ("guard", "shell-code.awk", "conf.awk", "agent-guard"):
                shutil.copy2(ROOT / "harness" / name, core / name)
            guard = core / "guard"
            self.assertDenied(run_guard("claude", context_mode(
                "claude", "ctx_execute", {"language": "shell", "code": "gh issue view 7"}), guard=guard),
                "github-policy.json")
            self.assertAllowed(run_guard("claude", context_mode(
                "claude", "ctx_execute", {"language": "shell", "code": "ls -la"}), guard=guard))
            self.assertAllowed(run_guard("claude", claude("gh issue view 7"), guard=guard))

    def test_context_mode_policy_forms_are_judged_well_within_the_hook_timeout(self):
        # The budget is most of the hook timeout the bindings give the guard, not a fixed number of
        # seconds: a loaded CI runner took 3.1 s here where a laptop takes 2 s (PR #343).
        line = "gh issue view 7 --json body " + "x" * 190000
        self.assertAllowed(self.judged_in_time(lambda: run_guard("claude", context_mode(
            "claude", "ctx_execute", {"language": "shell", "code": line}))))

    def test_context_mode_release_verbs_follow_the_permission_mode(self):
        for agent in CONTEXT_MODE_AGENTS:
            payload = context_mode(agent, "ctx_execute", {"language": "shell", "code": "./dev deploy --check"})
            self.assertAllowed(run_guard(agent, payload))
            payload["permission_mode"] = "bypassPermissions"
            self.assertDenied(run_guard(agent, payload), "permission mode 'bypassPermissions'")

    def test_context_mode_code_in_other_languages_is_judged_as_text(self):
        # Text, like `python3 -c '…'` through Bash: a command written out in the code is refused, an
        # argument list is not seen (see 'What it cannot see' in docs/harness-core.md).
        for agent in CONTEXT_MODE_AGENTS:
            for language, code in (
                ("python", 'import os\nos.system("git push origin HEAD:main")'),
                ("python", 'print("git push --force origin feat")'),
                ("javascript", 'require("child_process").execSync("gh pr merge 5")'),
            ):
                with self.subTest(agent=agent, code=code):
                    self.assertDenied(run_guard(agent, context_mode(
                        agent, "ctx_execute", {"language": language, "code": code})))
            for language, code in (
                ("python", "# it's fine, don't fail\nimport json\nprint(json.dumps({'a': 1}))"),
                ("python", 'import re\nprint(len(re.findall(r"a|b", "abc")) & 1)'),
                ("python", 'import subprocess\nprint(subprocess.run(["git", "log", "-1"]).stdout)'),
                ("javascript", "const a = `x ${1 + 1} | y`; console.log(a, /'/.test(\"it's\"));"),
            ):
                with self.subTest(agent=agent, code=code):
                    self.assertAllowed(run_guard(agent, context_mode(
                        agent, "ctx_execute", {"language": language, "code": code})))

    def test_context_mode_calls_that_cannot_be_read_deny(self):
        for agent in CONTEXT_MODE_AGENTS:
            for tool, args in (
                ("ctx_execute", {"language": "shell"}),
                ("ctx_execute", {"language": "shell", "code": ""}),
                ("ctx_execute", {"language": "shell", "code": "  \n"}),
                ("ctx_execute", {"language": "shell", "code": ["git status"]}),
                ("ctx_execute", {"language": "shell", "code": {"a": "git status"}}),
                ("ctx_batch", {"queries": ["q"]}),
                ("ctx_batch", {"commands": [], "queries": ["q"]}),
                ("ctx_batch", {"commands": [""], "queries": ["q"]}),
                ("ctx_batch", {"commands": "git status", "queries": ["q"]}),
                ("ctx_batch", {"commands": ["git status", 5], "queries": ["q"]}),
                ("ctx_batch", {"commands": ["git status", None], "queries": ["q"]}),
            ):
                with self.subTest(agent=agent, tool=tool, args=args):
                    self.assertDenied(run_guard(agent, context_mode(agent, tool, args)))

    def test_other_context_mode_tools_are_not_shell_policy_targets(self):
        # The shell policy reads code and commands only. A search query, indexed text or a path names
        # a denied command without running it; paths are judged by agent-guard (AgentGuardTest).
        for agent in CONTEXT_MODE_AGENTS:
            for tool, args in (
                ("ctx_search", {"queries": ["git push origin main"]}),
                ("ctx_index", {"content": "git push origin main", "source": "notes"}),
                ("ctx_index", {"path": "docs/api.md"}),
                ("ctx_resume", {}),
                ("ctx_stats", {}),
            ):
                with self.subTest(agent=agent, tool=tool):
                    self.assertAllowed(run_guard(agent, context_mode(agent, tool, args)))

    def test_long_commands_are_judged_well_within_the_hook_timeout(self):
        # Codex second read of 24b: the bindings give the hook 10 s and a timed-out hook lets the
        # call through. Before the jq views, 6 KB took 8 s (bash 3.2 ${var//…} is quadratic).
        message = "lorem ipsum dolor; sit 'amet' " * 6000  # about 180 KB
        for command, denied in (
            (f'git commit -m "{message}"', False),
            (f'git commit -m "{message}"; git push origin main', True),
            ("git commit -m " + "lorem ipsum dolor sit amet " * 7000, False),
        ):
            with self.subTest(length=len(command), denied=denied):
                result = self.judged_in_time(lambda: run_guard("claude", claude(command)))
                if denied:
                    self.assertDenied(result, "pushes to main")
                else:
                    self.assertAllowed(result)

    def test_gh_prose_quoting_a_refused_command_passes(self):
        # Issue #212: the single-quoted value of a gh prose flag is sent to GitHub, never run, so a
        # multi-line body that quotes a refused git command passes; the rest of the command is
        # still judged.
        quoting = "Result\n- Guard: `git log -1 --no-verify` is refused through `Bash`. PASS\n"
        for command in (
            f"gh issue comment 132 --repo folotp/r --body '{quoting}'",
            f"gh pr comment 5 --repo folotp/r -b '{quoting}'",
            "gh issue create -t 'git push origin main' -b 'see #119; git push --force origin feat'",
            "gh pr create --draft --title x --body='line\ngit push --force origin main\n'",
            "gh pr review 5 --comment --body 'a\ngit commit -n -m wip'",
            "gh release create v1 --draft --notes 'a\ngit push origin main' --title 'gh pr merge 5'",
            "gh release edit v1 -n 'Was a draft=false bug; gh pr ready 5'",
        ):
            with self.subTest(command=command):
                self.assertAllowed(run_guard("claude", claude(command)))
                self.assertAllowed(run_guard("codex", claude(command, tool="exec_command")))
                self.assertAllowed(run_guard("antigravity", antigravity(command)))
                for agent in CONTEXT_MODE_AGENTS:
                    self.assertAllowed(run_guard(agent, context_mode(
                        agent, "ctx_execute", {"language": "shell", "code": command})))

    def test_gh_prose_exemption_keeps_every_refusal_outside_the_literal(self):
        # Quoted text stays code where a shell runs it, and the exemption applies only where the
        # guard reads the quoting as the shell does.
        push = "git push --force origin main"
        for command in (
            "bash -c 'git commit --no-verify -m x'",
            "bash -c 'echo ready\ngit commit --no-verify -m x'",
            "sh -c 'gh issue comment 1 --body x\ngit push --force origin main'",
            f"gh issue comment 1 --body 'x'; {push}",
            f"gh issue comment 1 --body 'x' && bash -c '{push}'",
            f"gh issue comment 1 --body 'x'\n{push}",
            # The value is not one single-quoted literal.
            f"gh issue comment 1 --body $'x\n{push}'",
            f"gh issue comment 1 --body \"$({push})\"",
            f"gh issue comment 1 --body 'x'$({push})",
            f"gh issue comment 1 --body `{push}`",
            f"gh issue comment 1 --body 'x' 'y\n{push}'",
            # Not a prose flag, or not a gh command that sends text.
            f"gh issue comment 1 --body-file f '\n{push}'",
            "gh pr merge 5 --body 'x'",
            f"gh api repos/o/r/issues/1/comments -f body='x\n{push}'",
            f"gh -R o/r issue comment 1 --body 'x\n{push}'",
            f"eval gh issue comment 1 --body 'x; {push}'",
            f"watch gh issue comment 1 --body 'x; {push}'",
            f"ssh host gh issue comment 1 --body 'x; {push}'",
            f"echo $(cat f) gh issue comment 1 --body '\n{push}'",
            # The guard's reading of the quoting could differ from the shell's.
            f"gh issue comment 1 --body 'unterminated\n{push}",
            f"gh issue comment 1 # --body '\n{push}\n'",
            f"sh <<EOF\ngh issue comment 1 --body '$({push})'\nEOF",
            f"gh() {{ eval \"$*\"; }}; gh issue comment 1 --body 'x; {push}'",
            f"alias gh='sh -c'; gh issue comment 1 --body 'x; {push}'",
            # The rules still read the rest of a gh command.
            "gh release create v1 --notes 'Use --draft for previews'",
            "gh release create v1 --title 'x' --notes 'y'",
            "gh release create v1 --notes 'x' --draft=false",
        ):
            with self.subTest(command=command):
                self.assertDenied(run_guard("claude", claude(command)))
                for agent in CONTEXT_MODE_AGENTS:
                    self.assertDenied(run_guard(agent, context_mode(
                        agent, "ctx_execute", {"language": "shell", "code": command})))

    def test_gh_prose_exemption_is_for_shell_text_only(self):
        # ctx_batch runs each command on its own, so a quote cannot span two of them; other
        # languages do not quote as a shell does. Both keep judging the text as written.
        body = "gh issue comment 1 --body 'x\ngit push --force origin main\n'"
        for agent in CONTEXT_MODE_AGENTS:
            with self.subTest(agent=agent):
                self.assertDenied(run_guard(agent, context_mode(
                    agent, "ctx_batch", {"commands": ["gh issue comment 1 --body 'x", "git push --force origin main #'"],
                                         "queries": ["q"]})))
                self.assertDenied(run_guard(agent, context_mode(
                    agent, "ctx_execute", {"language": "python", "code": body})))

    def test_long_gh_prose_is_judged_well_within_the_hook_timeout(self):
        body = "lorem ipsum; git push --force origin main\n" * 4000  # about 170 KB
        for command, denied in (
            (f"gh issue comment 1 --body '{body}'", False),
            (f"gh issue comment 1 --body '{body}'; git push origin main", True),
        ):
            with self.subTest(denied=denied):
                result = self.judged_in_time(lambda: run_guard("claude", claude(command)))
                if denied:
                    self.assertDenied(result, "pushes to main")
                else:
                    self.assertAllowed(result)

    def test_literal_write_line_budget_denies_before_hook_timeout(self):
        api = PUBLISH
        write = "cat > note <<'END'\nEND\n"
        payload = claude(write + "\n" * 190_000 + api, tool="exec_command")
        result = self.judged_in_time(lambda: run_guard("codex", payload))
        self.assertDenied(result, "too many lines")

        # Header, recipe and closing marker each count as a line.
        for blank_lines in (4093, 4094):
            with self.subTest(blank_lines=blank_lines):
                source = "cat > note <<'END'\n" + "\n" * blank_lines + api + "\nEND"
                result = run_guard("codex", claude(source, tool="exec_command"))
                if blank_lines == 4093:
                    self.assertAllowed(result)
                else:
                    self.assertDenied(result, "too many lines")

    def test_a_command_too_long_to_judge_in_time_denies(self):
        self.assertDenied(run_guard("claude", claude("ls " + "x" * 200_000)), "too long")
        self.assertDenied(run_guard("antigravity", antigravity("ls " + "x" * 200_000)), "too long", "antigravity")

    def test_fails_closed(self):
        self.assertDenied(run_guard("claude", claude("git status"), path="/nonexistent"), "jq is missing")
        self.assertDenied(
            run_guard("antigravity", antigravity("git status"), path="/nonexistent"), "jq is missing", "antigravity"
        )
        self.assertDenied(run_guard("claude", "not json"), "cannot read the hook payload")
        self.assertDenied(run_guard("claude", {"tool_input": {"command": "ls"}}), "cannot read the hook payload")
        self.assertDenied(run_guard("antigravity", {"tool_name": "Bash"}), "cannot read the hook payload", "antigravity")
        self.assertDenied(run_guard("gemini", claude("git status")), "unknown agent")
        self.assertDenied(run_guard("", claude("git status")), "unknown agent")
        # Session 24b: the split used a here-document, which needs a writable temporary folder;
        # without one every command passed.
        self.assertDenied(run_guard("claude", claude("ls; git push origin main"), {"TMPDIR": "/nonexistent"}))

    def test_short_read_after_a_complete_write_keeps_release_checks(self):
        # Simulate EOF exactly after the first closing marker, only in the literal-write
        # reader. The ordinary policy views still receive the complete inert request.
        with tempfile.TemporaryDirectory() as directory:
            startup = Path(directory) / "inject-eof.bash"
            witness = Path(directory) / "reader-interrupted"
            startup.write_text("""read() {
  if [[ ${FUNCNAME[1]} == literal_file_writes && -n ${seen:-} && -z ${delimiter:-} ]]; then
    : > "$EOF_WITNESS"
    return 1
  fi
  builtin read "$@"
}
""")
            api = PUBLISH
            command = "cat > note <<'END'\nhello\nEND\n" + api
            injection = {"BASH_ENV": str(startup), "EOF_WITNESS": str(witness)}
            result = run_guard("codex", claude(command, tool="exec_command"), injection)
            self.assertTrue(witness.is_file(), "the reader must have observed simulated EOF")
            self.assertDenied(result, "this publishes a release")

    def test_a_judged_command_that_is_not_a_string_denies(self):
        # Session 24 (K3): an array or a number used to read as empty and pass.
        for value in (["git", "push", "origin", "main"], 5, {"argv": ["ls"]}, True):
            with self.subTest(value=value):
                self.assertDenied(run_guard("claude", claude(value)), "not a string")
                self.assertDenied(run_guard("codex", claude(value, "bypassPermissions")), "not a string")
                self.assertDenied(run_guard("antigravity", antigravity(value)), "not a string", "antigravity")
        # File tools do not use the shell command field.
        self.assertAllowed(run_guard("claude", claude(["git", "push", "origin", "main"], tool="Read")))

    def test_missing_empty_and_whitespace_shell_commands_are_denied(self):
        for command in (None, "", " \t\n"):
            for agent, payload in (("claude", claude(command)), ("codex", claude(command)),
                                   ("antigravity", antigravity(command))):
                with self.subTest(agent=agent, command=command):
                    self.assertDenied(run_guard(agent, payload), "has no command", agent)
        for agent, payload in (("claude", {"tool_name": "Bash", "tool_input": {}}),
                               ("codex", {"tool_name": "Bash", "tool_input": {}}),
                               ("antigravity", {"toolCall": {"name": "run_command", "args": {}}})):
            with self.subTest(agent=agent, field="absent"):
                self.assertDenied(run_guard(agent, payload), "has no command", agent)

    # 24g I2 (24f F2): a local branch deleted by force, with nothing checking that it was merged.
    BRANCH_FORCE_DELETES = [
        "git branch -D feat/x",
        "git branch -vD feat/x",
        "git -C /tmp/r branch -D feat/x",
        "cd /tmp && git branch -D feat/x",
        "git branch -d -f feat/x",
        "git branch -f -d feat/x",
        "git branch -df feat/x",
        "git branch -fd feat/x",
        "git branch --delete --force feat/x",
        "git branch --force --delete feat/x",
        "git branch --delete -f feat/x",
        "git branch -d --force feat/x",
        "git branch --del --forc feat/x",
        "'git' branch '-D' feat/x",
        "git branch \\\n  -D feat/x",
        "bash -c 'git branch -D feat/x'",
    ]
    BRANCH_PASSES = [
        "git branch -d feat/x",
        "git branch --delete feat/x",
        "git branch --list",
        "git branch --show-current",
        "git branch -m old new",
        "git branch -M old new",
        "git branch -c a b",
        "git branch -f feat origin/main",
        "git branch -u origin/feat-d feat",
        "git branch --format=%(refname:short) --list 'feat/*'",
        "harness/git-prune-merged.sh feat/x",
        ".harness/git-prune-merged.sh --all",
        ".harness/git-prune-merged.sh --dry-run feat/x",
        "git log --oneline -D",
    ]

    def test_a_forced_branch_deletion_is_denied_with_the_prune_command(self):
        for command in self.BRANCH_FORCE_DELETES:
            with self.subTest(command):
                for agent, payload in (("claude", claude(command)), ("codex", claude(command, "bypassPermissions")),
                                       ("antigravity", antigravity(command))):
                    result = run_guard(agent, payload)
                    self.assertDenied(result, "/dev-delete-merged-branches", agent)
                    self.assertDenied(result, "ask PA to review /dev-delete-abandoned-branches", agent)

    ABANDONED_DELETES = [
        "harness/git-prune-abandoned.sh --delete 0123abc feat/x",
        ".harness/git-prune-abandoned.sh --delete 0123abc feat/x",
        "cd /repo && ./.harness/git-prune-abandoned.sh --delete 0123abc feat/x",
        "bash harness/git-prune-abandoned.sh '--delete' 0123abc feat/x",
        "/abs/path/.harness/git-prune-abandoned.sh  --delete\t0123abc feat/x",
    ]
    ABANDONED_PASSES = [
        "harness/git-prune-abandoned.sh feat/x",
        ".harness/git-prune-abandoned.sh --list",
        ".harness/git-prune-abandoned.sh --outside-worktrees",
        "harness/git-prune-abandoned.sh feat/--delete-me",
    ]

    def test_the_abandoned_branch_deletion_mode_is_pas_in_every_mode(self):
        # Review C3: the helper deletes commits that exist nowhere else; agents only preview. Where
        # no prompt can carry PA's decision, the guard denies: Codex, Antigravity, the context-mode
        # tools, cloud sessions and the Claude Code modes that do not prompt.
        message = "deleting an abandoned branch is PA's: show PA the preview of /dev-delete-abandoned-branches <branch>"
        for command in self.ABANDONED_DELETES:
            with self.subTest(command):
                for agent, payload in (("codex", claude(command)), ("codex", claude(command, "bypassPermissions")),
                                       ("antigravity", antigravity(command)),
                                       ("claude", claude(command, "bypassPermissions")),
                                       ("claude", claude(command, "dontAsk")),
                                       ("claude", context_mode("claude", "ctx_execute",
                                                               {"language": "shell", "code": command}))):
                    self.assertDenied(run_guard(agent, payload), message, agent)
                self.assertDenied(run_guard("claude", claude(command), env={"CLAUDE_CODE_REMOTE": "true"}), message)

    def test_the_abandoned_branch_deletion_asks_pa_in_an_attended_claude_session(self):
        # PA decides in Claude Code's permission prompt instead of a terminal; the guard never allows it.
        for command in self.ABANDONED_DELETES:
            for mode in ("default", "acceptEdits", "auto"):
                with self.subTest(command, mode=mode):
                    result = run_guard("claude", claude(command, mode))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    decision = json.loads(result.stdout)["hookSpecificOutput"]
                    self.assertEqual(decision["hookEventName"], "PreToolUse")
                    self.assertEqual(decision["permissionDecision"], "ask")
                    self.assertIn("deleting an abandoned branch is PA's decision", decision["permissionDecisionReason"])

    def test_a_denial_in_the_same_command_wins_over_the_abandoned_branch_ask(self):
        command = "harness/git-prune-abandoned.sh --delete 0123abc feat/x && git push origin HEAD:main"
        self.assertDenied(run_guard("claude", claude(command)), "pushes to main")

    def test_the_abandoned_branch_preview_and_listings_pass(self):
        for command in self.ABANDONED_PASSES:
            with self.subTest(command):
                self.assertAllowed(run_guard("claude", claude(command)))
                self.assertAllowed(run_guard("antigravity", antigravity(command)))

    def test_branch_commands_that_do_not_force_a_deletion_pass(self):
        for command in self.BRANCH_PASSES:
            with self.subTest(command):
                self.assertAllowed(run_guard("claude", claude(command)))
                self.assertAllowed(run_guard("antigravity", antigravity(command)))

    def checkout(self, origin="https://github.com/folotp/pa-agent-kit.git"):
        return checkout(self, origin)

    def in_checkout(self, command, root):
        return {**claude(command), "cwd": root}

    CROSS_REPO_WRITES = [
        "gh pr create --repo folotp/ha-config --draft --title t",
        "gh pr edit 3 --repo=folotp/ha-config --title t",
        # Found with #423: a DELETE carries no field, so nothing else marks it as a write.
        "gh api -X DELETE repos/folotp/ha-config/contents/a.md",
        "gh api --method=delete repos/folotp/ha-config/branches/x/protection",
        "gh api -iXDELETE repos/folotp/ha-config/contents/a.md",
        # Issue #416: a stack belongs to its repository, and `gh stack link` opens PRs.
        "GH_REPO=folotp/ha-config gh stack link 4 5",
        "gh api -X POST repos/folotp/ha-config/stacks -F 'pull_requests[]=1' -F 'pull_requests[]=2'",
        "gh -R folotp/ha-config pr review 3 --approve",
        "gh pr create --repo folotp/network-config --title t",
        "gh pr close 3 -R folotp/network-config",
        "gh api -X PUT repos/folotp/ha-config/contents/a.txt -f message=m",
        "gh api -X POST repos/folotp/ha-config/git/refs -f ref=refs/heads/x",
        "gh api -X POST repos/folotp/ha-config/pulls -f title=t",
        "git push https://github.com/folotp/ha-config.git HEAD:refs/heads/x",
        "git push git@github.com:folotp/ha-config.git HEAD:refs/heads/x",
        "GH_REPO=folotp/pa-agent-kit git push https://github.com/folotp/ha-config HEAD:refs/heads/x",
        # A substitution in an issue command runs, whatever starts it.
        "gh issue comment 5 --body \"$(gh pr create -R folotp/ha-config --body-file f)\"",
        "gh issue comment 5 --body \"$(command gh pr create -R folotp/ha-config --body-file f)\"",
        "gh issue comment 5 --body \"`env GH_X=1 gh pr create -R folotp/ha-config --body-file f`\"",
        "gh issue comment 5 --body-file <(gh pr create -R folotp/ha-config --body-file f)",
        "gh issue view $(command git push https://github.com/folotp/ha-config.git HEAD:refs/heads/x)",
    ]

    def test_contents_are_not_written_in_another_repository(self):
        """Issue #267: files, branches and PRs only in the current checkout's repository."""
        root = self.checkout()
        for command in (
            "gh issue create -R folotp/ha-config --title \"git push fails\" --body \"$(cat body.md)\"",
            "gh issue comment 5 -R folotp/ha-config --body \"after the git push of $(git rev-parse HEAD)\"",
            "gh issue comment 5 -R folotp/ha-config --body \"after the git push of `git rev-parse HEAD`\"",
            # A stack of this checkout's repository, by its name (#416).
            "gh api -X POST repos/folotp/pa-agent-kit/stacks -F 'pull_requests[]=412' -F 'pull_requests[]=414'",
            "gh api -X POST repos/folotp/pa-agent-kit/stacks/415/add -F 'pull_requests[]=416'",
            "gh api -X POST repos/folotp/pa-agent-kit/stacks/415/unstack",
        ):
            with self.subTest(command=command):
                self.assertAllowed(run_guard("claude", self.in_checkout(command, root)))
        for command in (
            "gh issue comment 5 -R folotp/ha-config --body \"$(git push https://github.com/folotp/ha-config HEAD:refs/heads/x)\"",
            "gh issue comment 5 -R folotp/ha-config --body \"$(git -c x.y=')' push https://github.com/folotp/ha-config HEAD:refs/heads/x)\"",
            "gh issue comment 5 -R folotp/ha-config --body \"$(git -c x.y=\\) push https://github.com/folotp/ha-config HEAD:refs/heads/x)\"",
            "gh issue comment 5 -R folotp/ha-config --body \"`date` `git push https://github.com/folotp/ha-config HEAD:refs/heads/x`\"",
        ):
            with self.subTest(command=command):
                self.assertDenied(run_guard("claude", self.in_checkout(command, root)), "only in this checkout's repository")
        for command in self.CROSS_REPO_WRITES:
            with self.subTest(command):
                self.assertDenied(run_guard("claude", self.in_checkout(command, root)), "only in this checkout's repository")
                self.assertDenied(run_guard("antigravity", {"toolCall": {"name": "run_command",
                                  "args": {"CommandLine": command, "Cwd": root}}, "conversationId": "c"}),
                                  "only in this checkout's repository", agent="antigravity")

    def test_a_long_comment_with_many_substitutions_is_judged_in_time(self):
        root = self.checkout()
        for piece in ("$(a) ", "`a` ", "\\`a\\` "):
            for start in ("gh api -X POST repos/folotp/r/issues/5/comments -f body=\"repos/a/b/contents ",
                          "gh issue comment 5 -R folotp/ha-config --body \"after the git push ",
                          # The word that the patterns of #416 look for.
                          "gh pr comment 5 --body \"the gh-stack stack "):
                command = start + piece * (90_000 // len(piece)) + "\""
                with self.subTest(command[:90], piece=piece):
                    self.judged_in_time(lambda: run_guard("claude", self.in_checkout(command, root)))
                command = command[:-1] + "$(git push https://github.com/folotp/ha-config HEAD:refs/heads/x)\""
                with self.subTest(command[:90], piece=piece, push=True):
                    self.assertDenied(self.judged_in_time(lambda: run_guard("claude", self.in_checkout(command, root))),
                                      "only in this checkout's repository")

    def test_a_control_character_in_the_command_forges_no_mark(self):
        # The views use \\001 to \\007, \\016 and \\017 as marks; the command's own are plain characters.
        for command in ("gh api --method=DELETE repos/folotp/pa-agent-kit/git/refs/heads/foo",
                        "gh api -XPATCH repos/folotp/pa-agent-kit/git/refs/heads/x -F force=true",
                        "git config core.hooksPath x"):
            for forged in ("\x02git", "\x02", "\x01", "\x04"):
                for whole in (f"{command}\n{forged}\n", f"{forged}\n{command}"):
                    with self.subTest(whole):
                        self.assertDenied(run_guard("claude", claude(whole)))

    def test_a_control_character_in_a_heredoc_delimiter_makes_no_literal_write(self):
        # The shell ends the first heredoc at the fourth line and runs the fifth.
        self.assertDenied(run_guard("claude", claude(
            "cat > a <<'EOF\x01'\nEOF_\ncat > b <<'X'\nEOF\x01\ngit config core.hooksPath /dev/null\nX")), "core.hooksPath")

    def test_long_runs_of_blanks_are_judged_in_time(self):
        blanks = " " * 150_000
        root = self.checkout()
        for command in (f"git{blanks}-c core.hooksPath=/dev/null commit -m x",
                        f"gh{blanks}api -X DELETE repos/folotp/pa-agent-kit/git/refs/heads/x",
                        f"gh{blanks}issue comment 5 -R vercel/next.js --body x",
                        f"git push --repo{blanks}folotp/ha-config HEAD:refs/heads/x"):
            with self.subTest(command.replace(blanks, " … ")):
                self.assertDenied(self.judged_in_time(lambda: run_guard("claude", self.in_checkout(command, root))))

    def test_blanks_before_a_repository_name_hide_no_later_name(self):
        blanks = " " * 5000
        root = self.checkout()
        own = f"{blanks}folotp/pa-agent-kit"
        for command in (f"gh issue comment 5 -R{own} -R vercel/next.js --body x",
                        f"gh pr create --draft -R{own} -R folotp/ha-config --title t --body x",
                        f"git push --repo{own} --repo folotp/ha-config HEAD:refs/heads/x"):
            with self.subTest(command.replace(blanks, " … ")):
                self.assertDenied(run_guard("claude", self.in_checkout(command, root)), "thousands of blanks")

    def test_an_answer_that_jq_cannot_write_still_denies(self):
        # The last jq run writes the answer; an empty one would let the call through.
        path = self.with_program("jq", 'case "$*" in *--arg\\ reason*) exit 1 ;; esac\nexec "$REAL_JQ" "$@"\n')
        env = {"REAL_JQ": shutil.which("jq", path=SYSTEM_PATH)}
        self.assertDenied(run_guard("claude", claude("gh issue close 5"), env=env, path=path))
        self.assertDenied(run_guard("antigravity", antigravity("git push --force"), env=env, path=path), agent="antigravity")

    def with_program(self, name, script):
        """A PATH whose NAME is SCRIPT, a shell program, in front of the system's."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        program = Path(folder.name) / name
        program.write_text("#!/bin/sh\n" + script)
        program.chmod(0o755)
        return f"{folder.name}:{SYSTEM_PATH}"

    def guard_that_ends_with(self, line):
        """A copy of the guard whose judge runs LINE, shell code, once its rules let the call through."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        guard = Path(folder.name) / "harness" / "guard"
        shutil.copytree(GUARD.parent, guard.parent, symlinks=True)
        source = guard.read_text()
        self.assertEqual(source.count("\napprovals_pending=1\n"), 1)
        guard.write_text(source.replace("\napprovals_pending=1\n", f"\n{line}\n"))
        return guard

    def denied_before_the_timeout(self, agent, payload, reason="takes too long to judge", **options):
        start = time.monotonic()
        result = run_guard(agent, payload, **options)
        self.assertLess(time.monotonic() - start, HOOK_TIMEOUT)
        self.assertDenied(result, reason, agent)

    def test_a_judge_that_hangs_is_given_up_before_the_hook_timeout(self):
        # Issue #382: a client lets the call through past the timeout. The hanging program outlives
        # the judge with the judge's outputs open, and the client reads them to their end.
        path = self.with_program("jq", "exec sleep 25\n")
        calls = [("claude", claude("git status")), ("codex", claude("git status", tool="exec_command")),
                 ("antigravity", antigravity("git status"))]
        with ThreadPoolExecutor(len(calls)) as pool:
            for run in [pool.submit(self.denied_before_the_timeout, agent, payload, path=path) for agent, payload in calls]:
                run.result()

    def test_a_judge_that_never_starts_is_given_up_before_the_hook_timeout(self):
        # The guard starts its judge with the shell it runs in: a copy that hangs instead.
        with tempfile.TemporaryDirectory() as folder:
            broken = Path(folder) / "guard"
            source = GUARD.read_text()
            self.assertEqual(source.count('"$BASH" "$0" "$agent" judge'), 1)
            broken.write_text(source.replace('"$BASH" "$0" "$agent" judge', "sleep 25"))
            self.denied_before_the_timeout("claude", claude("git status"), guard=broken)

    def test_an_exported_clock_does_not_move_the_deadline(self):
        # Bash imports SECONDS: 50 would refuse every call, and a negative value would undo the deadline.
        self.assertAllowed(run_guard("claude", claude("git status"), env={"SECONDS": "50"}))

    def test_a_payload_that_never_ends_is_given_up_before_the_hook_timeout(self):
        guard = subprocess.Popen(["/bin/bash", str(GUARD), "claude"], env={"PATH": SYSTEM_PATH}, text=True,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(guard.communicate)
        self.addCleanup(guard.kill)
        self.assertEqual(guard.wait(timeout=HOOK_TIMEOUT), 2)

    def test_many_gh_api_calls_never_outlast_the_hook_timeout(self):
        # Each call is read several times. The forced ref update at the end was judged after 24 s.
        command = 'gh api "" x\n' * 5000 + "gh api repos/folotp/pa-agent-kit/git/refs/heads/x --method=patch -f force=true"
        self.denied_before_the_timeout("claude", claude(command), reason="")

    def test_a_judge_that_is_killed_denies(self):
        # The judge kills itself: a program it runs would need `ps` to find it, which an agent's sandbox refuses.
        guard = self.guard_that_ends_with('kill -9 "$$"')
        self.assertDenied(run_guard("claude", claude("git status"), guard=guard), "stopped on an error")

    def test_a_long_text_before_a_call_is_cut_in_time(self):
        # Issue #382: cutting the text before a match took 10 to 30 s for each of these. The reason
        # shows that the rule itself decided, not the deadline.
        root = self.checkout()
        words = "word " * 30_000
        for command, reason in (
            ("X=" + "a" * 100_000 + " gh api -X DELETE repos/folotp/pa-agent-kit/git/refs/heads/x", "branch deletion"),
            (f'gh pr create --draft --title t --body "$(cat f) {words}" -R vercel/next.js', "vercel/next.js"),
            (words + "git -c core.hooksPath=/dev/null commit", "core.hooksPath"),
            (words + "git config core.hooksPath /dev/null", "core.hooksPath"),
            (words + "gh release create v1 --notes x", "releases are created as drafts"),
        ):
            with self.subTest(command[-60:]):
                result = self.judged_in_time(lambda: run_guard("claude", self.in_checkout(command, root)))
                self.assertDenied(result, reason)

    def test_an_error_in_the_guard_denies(self):
        # A client runs the call when its hook fails with another status than 2.
        guard = self.guard_that_ends_with(': "$no_such_variable"')
        for agent, payload in (("claude", claude("git status")), ("codex", claude("git status", tool="exec_command")),
                               ("antigravity", antigravity("git status"))):
            with self.subTest(agent):
                self.assertDenied(run_guard(agent, payload, guard=guard), "stopped on an error", agent=agent)

    def test_the_cross_repository_refusal_names_the_issue_path(self):
        root = self.checkout()
        self.assertDenied(run_guard("claude", self.in_checkout(self.CROSS_REPO_WRITES[0], root)),
                          "`gh api -X POST repos/folotp/ha-config/issues")

    def test_issue_work_and_reads_in_another_repository_pass(self):
        root = self.checkout()
        for command in (
            "gh issue create --repo folotp/ha-config --title t --body-file b",
            "gh issue comment 5 --repo folotp/ha-config --body-file b",
            "gh issue edit 5 --repo folotp/ha-config --add-label bug",
            "gh -R folotp/ha-config issue list",
            "gh api -X POST repos/folotp/ha-config/issues/5/comments -f body=x",
            "gh api -X POST repos/folotp/ha-config/issues/5/labels -f labels[]=bug",
            "gh api repos/folotp/ha-config/contents/README.md",
            "gh api repos/folotp/ha-config/pulls",
            "gh pr view 3 --repo folotp/ha-config",
            "gh pr comment 3 --repo folotp/ha-config --body-file b",
            "harness/github-read '{\"operation\":\"repository\",\"repo\":\"folotp/ha-config\"}'",
            # Prose that mentions a contents verb is still an issue write.
            "gh api -X POST repos/folotp/ha-config/issues -f body=fails after gh pr create see repos/folotp/ha-config/pulls",
            "gh issue comment 5 --repo folotp/ha-config --body-file b git push gh pr create",
        ):
            with self.subTest(command):
                self.assertAllowed(run_guard("claude", self.in_checkout(command, root)))

    def test_contents_in_the_current_repository_pass_however_it_is_named(self):
        for origin in ("https://github.com/folotp/pa-agent-kit.git", "git@github.com:folotp/pa-agent-kit.git",
                       "ssh://git@github.com/folotp/pa-agent-kit"):
            root = self.checkout(origin)
            for command in (
                "gh pr create --repo FoloTP/PA-Agent-Kit --draft --title t",
                "gh -R folotp/pa-agent-kit pr edit 3 --title t",
                "gh pr create --draft --title t",
                "git push origin HEAD:refs/heads/x",
            ):
                with self.subTest(origin=origin, command=command):
                    self.assertAllowed(run_guard("claude", self.in_checkout(command, root)))

    def test_a_credentialed_origin_is_the_current_repository(self):
        root = self.checkout("https://x-access-token@github.com/folotp/pa-agent-kit.git")
        self.assertAllowed(run_guard("claude", self.in_checkout("gh pr create --repo folotp/pa-agent-kit --draft", root)))

    def test_the_cross_repository_rule_fails_closed_without_a_readable_origin(self):
        self.assertDenied(run_guard("claude", claude(self.CROSS_REPO_WRITES[1])), "only in this checkout's repository")

    def test_the_push_refusal_names_the_branch_push_wherever_the_core_is(self):
        self.assertDenied(run_guard("claude", claude("git push origin main")), "`git push origin HEAD:refs/heads/<branch>`")
        with tempfile.TemporaryDirectory() as root:
            copy = Path(root) / ".harness" / "guard"
            copy.parent.mkdir()
            shutil.copy2(GUARD, copy)
            result = subprocess.run([str(copy), "claude"], input=json.dumps(claude("git push origin main")),
                                    capture_output=True, text=True, env={"PATH": SYSTEM_PATH}, timeout=30)
        self.assertDenied(result, "`git push origin HEAD:refs/heads/<branch>`")


def claude_rule_matches(command, rules):
    """Whether a rendered `Bash(…)` rule matches COMMAND: `*` is any text, a trailing ` *` also the bare prefix."""
    for rule in rules:
        if not rule.startswith("Bash("):
            continue
        pattern = rule[len("Bash("):-1].replace("[", "[[]")
        if fnmatch.fnmatchcase(command, pattern) or (pattern.endswith(" *") and fnmatch.fnmatchcase(command, pattern[:-2])):
            return True
    return False


def shell_payloads(command, cwd="/x", batch=True):
    """(agent, payload) for every shell tool the guard judges: the Bash, exec_command and run_command
    tools of Claude Code, Codex and Antigravity, context-mode's ctx_execute (shell code) in both
    clients that run context-mode and, with `batch`, ctx_batch. Both clients' ctx_batch payloads
    take one code path, so ctx_batch runs in Claude Code only, as in
    test_context_mode_refuses_every_rendered_policy_form (a lighter suite keeps the timing tests,
    which share the machine with it, within their budget)."""
    yield "claude", {**claude(command), "cwd": cwd}
    yield "codex", {**claude(command, "bypassPermissions", tool="exec_command"), "cwd": cwd}
    yield "antigravity", {"toolCall": {"name": "run_command", "args": {"CommandLine": command, "Cwd": cwd}},
                          "conversationId": "c"}
    for agent in CONTEXT_MODE_AGENTS:
        yield agent, {**context_mode(agent, "ctx_execute", {"language": "shell", "code": command}), "cwd": cwd}
    if batch:
        yield "claude", {**context_mode("claude", "ctx_batch", {"commands": [command], "queries": ["q"]}), "cwd": cwd}


def checkout(test, origin="https://github.com/folotp/pa-agent-kit.git", **remotes):
    """A git repository in a temporary folder with ORIGIN and each REMOTES name=url as remotes."""
    root = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, root)
    subprocess.run(["git", "init", "-q", root], check=True, env={"PATH": SYSTEM_PATH})
    for name, url in {"origin": origin, **remotes}.items():
        subprocess.run(["git", "-C", root, "remote", "add", name, url], check=True, env={"PATH": SYSTEM_PATH})
    return root


class HooksPathTest(GuardAssertions):
    """Issue #345: `-c core.hooksPath` skips the hooks only on a git verb that runs them.

    Refused: the setting on any verb that is not in the guard's read-only list (an unknown verb
    counts as one that runs hooks), or beside another `-c` that could start a program inheriting
    it. Narrowed: the setting on a read-only verb, and every quotation of it in a gh body, a gh api
    field value or a commit message. Kept: `-c alias.*`, refused wherever it appears.
    ALWAYS_DENIED keeps the K3 forms (`git -c core.hooksPath=/dev/null commit -m wip`, …).
    """

    REFUSED = [
        "git -c core.hooksPath=/dev/null push origin HEAD:refs/heads/feat",
        "git -c core.hooksPath=/dev/null merge feat",
        "git -c core.hooksPath=/dev/null rebase main",
        "git -c core.hooksPath=/dev/null am patch.mbox",
        "git -c core.hooksPath=/dev/null checkout feat",
        "git -c core.hooksPath=/dev/null switch feat",
        "git -c core.hooksPath=/dev/null pull",
        "git -c core.hooksPath=/dev/null cherry-pick abc123",
        "git -c core.hooksPath=/dev/null revert abc123",
        "git -c core.hooksPath=/dev/null frobnicate",
        "git -C /tmp/x -c core.hooksPath=/dev/null commit -m wip",
        "git --no-pager -c Core.HooksPath=/dev/null commit -m wip",
        "git --git-dir=/tmp/x/.git -c core.hooksPath=/dev/null commit -m wip",
        "git --config-env core.hooksPath=EMPTY commit -m wip",
        "git -c core.fsmonitor= -c core.hooksPath=/dev/null commit -m wip",
        "git -c core.hooksPath=/dev/null --version commit -m wip",
        "git -c core.hooksPath=/dev/null LOG",
        "git -C '' -c core.hooksPath=/dev/null commit -m wip",
        "/usr/bin/git -c core.hooksPath=/dev/null commit -m wip",
        "env A=b git -c core.hooksPath=/dev/null push origin HEAD:refs/heads/feat",
        # On a read-only verb, another -c can start a program that inherits the setting.
        "git -c core.hooksPath=/dev/null -c core.pager='git commit -am x' log",
        "git -c core.fsmonitor=/tmp/prog -c core.hooksPath=/dev/null status",
        "git -c core.hooksPath=/dev/null --config-env=core.pager=P log",
        "git -c core.hooksPath=/dev/null grep -O'git commit -qam wip #' foo",
        "git -c core.hooksPath=/dev/null grep --open-files-in-pager=vi foo",
        "git -c core.hooksPath=/dev/null log -p --ext-diff",
        "git -c core.hooksPath=/dev/null config --edit",
        "git -c core.hooksPath=/dev/null config -e",
        "GIT_PAGER='git commit -am x' git -c core.hooksPath=/dev/null log",
        "export PAGER=x; git -c core.hooksPath=/dev/null log",
        "env LESSOPEN='|git commit -am x' git -c core.hooksPath=/dev/null log",
        # Codex round 1 (PR #366): the shell removes quotes that split the key or the program name.
        "git -c core.hooks''Path=/dev/null commit -m x",
        "git -c core.hooks\\Path=/dev/null commit -m x",
        'git -c core.hooks"Path"=/dev/null commit -m wip',
        "git --config-env=core.hooks''Path=E commit -m wip",
        # Git takes a unique prefix of a long option, and bundles short ones.
        "git -c core.hooksPath=/dev/null grep --open-f='git commit -qam wip #' foo",
        "git -c core.hooksPath=/dev/null grep -iO'git commit -qam wip #' foo",
        "git -c core.hooksPath=/dev/null config --edi",
        "git -c core.hooksPath=/dev/null log -p --ext",
        # Codex round 2 (d7bb4f9): config's -e in a short-option bundle.
        "git -c core.hooksPath=/dev/null config -ze",
        "git -c core.hooksPath=/dev/null config -ez",
        # Round 3 (f359596): Git 2.46 and later's `config edit` subcommand opens an editor too.
        "git -c core.hooksPath=/dev/null config edit",
        "git -c core.hooksPath=/dev/null config --local edit",
        # Code that runs the command, and the limits of the prose exemption.
        "bash -c 'git -c core.hooksPath=/dev/null commit -m wip'",
        "x=$(git -c core.hooksPath=/dev/null commit -m wip)",
        "python3 -c \"import os; os.system('git -c core.hooksPath=/dev/null commit -m x')\"",
        "gh issue comment 1 --body \"$(git -c core.hooksPath=/dev/null commit -m x)\"",
        "git commit -m \"$(git -c core.hooksPath=/dev/null commit -m y)\"",
        "git commit -m `git -c core.hooksPath=/dev/null commit -m y`",
        "gh api repos/folotp/x/issues -f body=x; git -c core.hooksPath=/dev/null commit -m wip",
        "git commit -m 'x' && git -c core.hooksPath=/dev/null commit -m y",
        "eval git commit -m 'x; git -c core.hooksPath=/dev/null commit -m y'",
        "git() { command git \"$@\"; }; git commit -m 'x; git -c core.hooksPath=/dev/null commit -m y'",
        "git commit -m 'unterminated\ngit -c core.hooksPath=/dev/null commit -m y",
    ]

    READ_ONLY = [
        "git -c core.fsmonitor= -c core.hooksPath=/dev/null --version",
        "git -c core.fsmonitor= -c core.hooksPath=/dev/null config --file .git/config --no-includes --name-only --get-regexp '^(core|remote)[.]'",
        "git -c core.fsmonitor= -c core.hooksPath=/dev/null blame -L 1,5 -- README.md",
        "git -c core.fsmonitor= -c core.hooksPath=/dev/null log --oneline -5 -- harness/guard",
        "git -C /tmp/x -c core.hooksPath=/dev/null status --short",
        "git --no-pager -c core.hookspath=/dev/null show HEAD:README.md",
        "git -c core.hooksPath=/dev/null diff --stat",
        "git --config-env=core.hooksPath=EMPTY rev-parse HEAD",
        "git -c core.fsmonitor=false -c core.hooksPath=/dev/null ls-files",
        "cd /tmp/x && git -c core.hooksPath=/dev/null log -1",
    ]

    PROSE = [
        "gh api -X POST repos/folotp/pa-agent-kit/issues -f title=x -f body='Refused: git -c core.hooksPath=/dev/null commit -m wip'",
        "gh api -X POST repos/folotp/pa-agent-kit/issues/345/comments -f 'body=See git -c core.hooksPath=/dev/null rebase main'",
        "gh api -X POST repos/folotp/pa-agent-kit/issues/345/comments --raw-field body=\"Still refused: git -c core.hooksPath=/dev/null merge feat\"",
        "gh issue comment 345 --body \"Still refused: git -c core.hooksPath=/dev/null commit\"",
        "gh pr create --draft --title t --body-file body.md",
        "git commit -m 'fix(harness): git -c core.hooksPath=/dev/null commit stays refused'",
        "git commit -am \"docs: quote git -c core.hooksPath=/dev/null rebase main\"",
        "git commit --message='docs: git -c core.hooksPath=/dev/null push'",
        "git commit -F message.txt",
        "git -C /tmp/x commit -m 'git -c core.hooksPath=/dev/null commit'",
    ]

    ALIASES = [
        "git -c alias.l=log -c core.hooksPath=/dev/null l",
        "git -c core.hooksPath=/dev/null -c alias.x=commit log",
        "git -c Alias.p=push p origin feat",
        "git --config-env=alias.p=ENV p",
        "git commit -m 'git -c alias.p=push p'",
        "gh api -X POST repos/folotp/pa-agent-kit/issues -f body='Use: git -c alias.p=push p'",
    ]

    def test_hooks_path_is_refused_on_every_verb_that_can_run_hooks(self):
        for command in self.REFUSED:
            for agent, payload in shell_payloads(command):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    result = run_guard(agent, payload)
                    self.assertDenied(result, "core.hooksPath", agent)
                    self.assertDenied(result, "/dev-run-ci-locally", agent)

    def test_hooks_path_passes_on_a_read_only_verb(self):
        for command in self.READ_ONLY:
            for agent, payload in shell_payloads(command):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    self.assertAllowed(run_guard(agent, payload))

    def test_hooks_path_quoted_in_prose_passes(self):
        # A gh body, a gh api field value or a commit message is never run. ctx_batch runs its
        # commands one by one and keeps judging the text as written (as for #212).
        for command in self.PROSE:
            for agent, payload in shell_payloads(command, batch=False):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    self.assertAllowed(run_guard(agent, payload))

    def test_an_alias_is_refused_everywhere(self):
        for command in self.ALIASES:
            for agent, payload in shell_payloads(command):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    self.assertDenied(run_guard(agent, payload), "an alias hides the verb", agent)

    def test_hooks_path_is_judged_within_the_hook_timeout(self):
        # A long read-only command passes in time; more settings in one simple command than the
        # guard reads, or a verb past the 4,096 characters it reads, deny (fail closed).
        for command, message in (
            ("git -c core.hooksPath=/dev/null log --grep " + "x" * 190_000, None),
            ("gh issue comment 1 --body \"" + "git -c core.hooksPath=/dev/null commit " * 2000 + "\"", None),
            ("echo " + "git -c core.hooksPath=/dev/null log " * 40, "too many git commands"),
            ("git -c core.hooksPath=/dev/null -C " + "x" * 5000 + " log", "cannot read this git command's verb"),
            ("git -c core.hooksPath=/dev/null grep -e " + "x" * 4200 + " -O'git commit -qam wip #' foo", "core.hooksPath beside"),
        ):
            with self.subTest(length=len(command)):
                result = self.judged_in_time(lambda: run_guard("claude", claude(command)))
                if message:
                    self.assertDenied(result, message)
                else:
                    self.assertAllowed(result)


class RedirectionTest(GuardAssertions):
    """Issues #378, #381 and #394: a redirection hides no word of a command, wherever it stands.

    The shell takes redirections out of the words before it runs a command, so the guard judges each
    simple command that holds one without it too (harness/shell-code.awk), beside the text as written.
    """

    # In a cloud session, where the rules that would ask PA deny.
    ENV = {"CLAUDE_CODE_REMOTE": "true"}

    # One command for each rule that reads words: a redirection goes into each of their gaps.
    ONE_PER_RULE = [
        "git push origin main",
        "git push --delete origin feat",
        "git push origin +feat",
        "git commit --no-verify -m wip",
        "git commit -n -m wip",
        "git branch -D feat",
        "git branch --delete --force feat",
        "git -c core.hooksPath=/dev/null commit -m x",
        "git config core.hooksPath /dev/null",
        "gh pr merge 5x",
        "gh -R folotp/pa-agent-kit pr ready 5x",
        "gh pr create -R folotp/other --draft",
        "gh issue comment 5x -R other/repo -b x",
        "gh issue close 5x",
        "gh release create v1 --notes x",
        "gh release edit v1 --draft=0",
        "gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/merge",
        "gh api -X PATCH repos/folotp/pa-agent-kit/issues/5 -f state=closed",
        "gh api -X POST repos/folotp/pa-agent-kit/releases -f tag_name=v1",
        "./dev deploy",
        "harness/gate release",
        "./dev gate --baseline HEAD",
        "harness/git-prune-abandoned.sh --delete 0123abc feat/x",
    ]

    REFUSED = [
        # The commands of the two issues.
        "git push origin main>/dev/null",
        "gh pr merge>/dev/null 5",
        "git commit --no-verify>/dev/null -m x",
        "git 2>/dev/null -c core.hooksPath=/dev/null commit -m x",
        "gh api 2>/dev/null -X PATCH repos/folotp/pa-agent-kit/issues/5 -f state=closed",
        # Every operator and descriptor, attached to its file or not.
        "gh pr > /dev/null merge 5",
        "gh pr >>/tmp/x merge 5",
        "gh pr </dev/null merge 5",
        "gh pr <>/tmp/x merge 5",
        "gh pr >&2 merge 5",
        "gh pr 2>&- merge 5",
        "gh pr &>/tmp/x merge 5",
        "gh pr &>>/tmp/x merge 5",
        "gh pr >|/tmp/x merge 5",
        "gh pr >! /tmp/x merge 5",
        "gh pr {fd}>/tmp/x merge 5",
        "gh pr <<<x merge 5",
        "gh pr >a>b 2>&1 merge 5",
        "gh pr <<X merge 5\nX",
        "gh pr <<- X merge 5\nX",
        "gh pr >&| /tmp/x merge 5",
        "gh pr {a[1]}>/tmp/x merge 5",
        "gh pr {a[i+1]}>/tmp/x merge 5",
        # Two readings: `!` and - belong to the operator, or are the file.
        "gh pr >! merge 5",
        "gh pr <<'-' merge 5\n-",
        # A target of several words: quoted blanks and substitutions.
        "gh pr 2>'/tmp/a b' merge 5",
        "gh pr 2>/tmp/a\\ b merge 5",
        "gh pr >$(mktemp -t x) merge 5",
        "gh pr >`mktemp -t x` merge 5",
        'gh pr >"$(mktemp -t x)" merge 5',
        "gh pr 2> >(cat -n) merge 5",
        "gh pr >/tmp/`date +%s` merge 5",
        "gh pr >/tmp/${LOGNAME:-a b}.log merge 5",
        "gh pr >/tmp/${a[1]:-a b}.log merge 5",
        # A quoted or escaped `${` opens nothing.
        "gh pr >'/tmp/${a' merge 5",
        "gh pr >/tmp/\\${a merge 5",
        # An empty or quoted word beside the redirection keeps its place.
        "git -C '' 2>/dev/null -c core.hooksPath=/dev/null commit -m x",
        "gh api -q '' 2>/dev/null -X PATCH repos/folotp/pa-agent-kit/issues/5 -f state=closed",
        "git -C '/tmp/a>b' 2>&1 push origin main",
        "gh -R 'a;b' pr 2>&1 merge 5",
        # Between an option and its value.
        "git -c 2>/dev/null core.hooksPath=/dev/null commit -m x",
        "gh api -X 2>/dev/null PATCH repos/folotp/pa-agent-kit/issues/5 -f state=closed",
        # Code in quotes and substitutions.
        "bash -c 'gh pr 2>/dev/null merge 5'",
        "bash -c 'git push 2>&1 origin main'",
        "bash 2>/dev/null -c 'gh pr 2>/dev/null merge 5'",
        "bash -c 'gh api 2>/dev/null -X PATCH repos/folotp/pa-agent-kit/issues/5 -f state=closed'",
        "echo $(gh pr merge>/dev/null 5)",
        "echo `gh pr 2>&1 merge 5`",
        "trap 'gh pr 2>/dev/null merge 5' EXIT",
        "cat <<<\"$(gh pr 2>/dev/null merge 5)\"",
        "ls 2> >(gh pr 2>/dev/null merge 5)",
        "bash -c \"gh pr 2>'/tmp/a b' merge 5\"",
        "bash -c \"gh pr >\\$(mktemp; true) merge 5\"",
        "bash <<'E'\ngh pr >\"/tmp/a b\" merge 5\nE",
        # A separator, a quote or a bracket inside the file.
        "gh pr >$(mktemp; true) merge 5",
        "gh pr >`mktemp -t x; true` merge 5",
        "gh pr &>$(echo x | cat) merge 5",
        "gh pr >\"/tmp/a;b\" merge 5",
        "gh pr <<<\"a;b\" merge 5",
        "gh pr >\"${y:-$(echo \"}\" ; date)}\" merge 5",
        "x=${y:-$(echo \")\"; date)} gh pr >/tmp/x merge 5",
        "x=`date; git log` gh pr >/tmp/`date +%s` merge 5",
        "git push 2>\"$(echo a; echo b)\" --force",
        "gh pr >/tmp/$[1 + 2] merge 5",
        "gh pr >/tmp/$[a[1] + 2] merge 5",
        # Text before the command: an apostrophe that opens no quote, an escaped angle before an &.
        "# don't wait\ngh pr 2>/dev/null merge 5",
        "cat > /tmp/n.md <<'EOF'\nit's done\nEOF\ngit push 2>&1 origin main",
        "echo \\>&gh pr 2>/dev/null merge 5",
        # A redirection in the verb's place, whose file the guard cannot follow, fails closed.
        "git -c core.hooksPath=/dev/null >$(mktemp -t x; true) commit -m x",
        # To dash, `$[` is text.
        "sh -c 'echo $[; gh pr 2>/dev/null merge 5'",
        # The value of an option stays its value.
        "gh release create v1 --title \"\" --notes 2>/dev/null --draft",
        # The file of a redirection is no option.
        "gh release create v1 > --draft",
        "gh release create v1 > --draft>/dev/null",
        "echo 'gh release create v1 --notes x > --draft>/dev/null' | bash",
        "echo 'gh release create v1 --notes > x --draft>/dev/null' | bash",
        "echo 'gh release create v1 --notes --draft> --draft>/dev/null' | bash",
        "echo 'gh release create v1 --notes --draft>/dev/null' | bash",
        "echo \"gh release create v1 --notes 'a --draft>x'\" | bash",
    ]

    ALLOWED = [
        "gh release create v1 --draft --notes x 2>&1",
        "git 2>/dev/null -c core.hooksPath=/dev/null log",
        "git push origin HEAD:refs/heads/feat 2>&1",
        "git push origin feat>/dev/null",
        "git config --get core.hooksPath 2>/dev/null",
        "gh pr view 5 > merge",
        "gh api repos/folotp/pa-agent-kit/issues/5>/tmp/x",
        "gh api repos/folotp/pa-agent-kit/issues --input <(jq . x.json) -X GET",
        "git diff <(git show HEAD:a) b",
        "git commit -m 'fix: gh pr > x merge 5'",
        "gh pr create --draft --title 'a > b' --body 'gh pr 2>/dev/null merge 5'",
        "git log >$(mktemp; true)",
        # A command that is only a redirection.
        "v=$(<VERSION); echo \"$v\"; >/tmp/x",
        "gh pr view 5 >\"/tmp/a;b\"",
        "echo \"$(git log 2>/dev/null; date)\"",
        "bash -c \"git status 2>'/tmp/a b'\"",
        "git log --format=\"%h <%an>; %s\" >/tmp/x",
        # The ${…} leaves the prose unmasked, and an option after a quoted bracket stays.
        'gh release create v1 --title "v${V} <beta>" --draft',
    ]

    def test_a_redirection_in_any_gap_of_a_command_hides_no_word(self):
        for command in self.ONE_PER_RULE:
            words = command.split(" ")
            for gap in range(len(words) + 1):
                # One attached to the word before it, then one that stands alone.
                text = " ".join(words[:gap]) + ">/dev/null 2>&1 " + " ".join(words[gap:])
                with self.subTest(command=text):
                    self.assertDenied(run_guard("claude", claude(text), env=self.ENV))

    def test_a_redirection_hides_no_policy_form_in_context_mode(self):
        for command in ("harness/issue-triage 2>/dev/null take 5", "harness/issue-triage 2>/dev/null migrate"):
            with self.subTest(command=command):
                self.assertDenied(run_guard("claude", context_mode("claude", "ctx_execute", {"language": "shell", "code": command})))

    def test_a_word_with_a_redirection_attached_is_harmless_only_where_the_reader_decides(self):
        # Decided in #378, for the shell tools.
        for command in ("gh release create v1 --draft>/dev/null", "git -c core.hooksPath=/dev/null log>/dev/null"):
            for agent, payload in (("claude", claude(command)), ("antigravity", antigravity(command)),
                                   ("codex", claude(command, tool="exec_command"))):
                with self.subTest(command=command, agent=agent):
                    self.assertAllowed(run_guard(agent, payload))
        # The reader does not read another language, where the word can be the file of a redirection
        # (`--draft`) or the value of an option (`log`, a directory).
        for command in ("gh release create v1 --notes x > --draft>/dev/null",
                        "git -c core.hooksPath=/dev/null -C >x log>/dev/null commit"):
            code = f"require(`child_process`).execSync(`{command}`)"
            for agent in ("claude", "codex"):
                with self.subTest(command=command, agent=agent):
                    self.assertDenied(run_guard(agent, context_mode(agent, "ctx_execute", {"language": "javascript", "code": code})))
            with self.subTest(command=command, agent="piped"):
                self.assertDenied(run_guard("claude", claude(f"echo '{command}' | bash")))

    def test_every_form_of_a_redirection_is_read_in_every_client(self):
        for command in self.REFUSED:
            self.assertDeniedEverywhere(command)

    def test_a_redirection_refuses_nothing_by_itself(self):
        for command in self.ALLOWED:
            self.assertAllowedEverywhere(command)

    def test_a_literal_file_write_with_placeholders_passes(self):
        write = "cat > /tmp/notes.md <<'EOF'\ngit -c core.hooksPath=<path> 2>&1 commit\ngh api 2>/dev/null -X PATCH x\nEOF"
        self.assertAllowed(run_guard("claude", claude(write)))

    def test_a_cloud_prompt_is_expected_only_for_the_form_as_written(self):
        # Claude Code's rendered rule reads the command with its redirections.
        write = "gh api %s-X PUT repos/{owner}/{repo}/contents/.github/workflows/x.yml -f message=x -f content=x%s"
        self.assertAllowed(run_guard("claude", claude(write % ("", " 2>/dev/null")), env=self.ENV))
        self.assertDenied(run_guard("claude", claude(write % ("2>/dev/null ", "")), env=self.ENV), "PA's approval")
        # Text that repeats the form is no such command.
        hidden = write % ("2>/dev/null ", "")
        for text in (f"{hidden} # {write % ('', '')}", f"{hidden}; echo {write % ('', '')}", f"cat <<E\n{write % ('', '')}\nE\n{hidden}"):
            with self.subTest(command=text):
                self.assertDenied(run_guard("claude", claude(text), env=self.ENV), "PA's approval")

    def test_a_long_command_with_redirections_is_judged_in_time_or_refused(self):
        def lines(count, line="git log {0} 2>/dev/null"):
            return "".join(line.format(n) + "\n" for n in range(count))

        last = "gh pr 2>/dev/null merge 5"
        for name, command, message in (
            ("under the limit", lines(480), None),
            ("under the limit, then a refused command", lines(480) + last, "PA merges PRs"),
            ("over the limit", lines(520), "too long"),
            ("over the limit, nested", "bash -c '" + lines(520) + "'", "too long"),
            # A masked field: the guard reads the wide and the narrow text.
            ("two texts", "gh api repos/folotp/pa-agent-kit/issues -f body='z'\n" + lines(480), None),
            ("one long command", "gh pr " + "2>/dev/null " * 8000 + "merge 5", "PA merges PRs"),
            ("many brackets", "echo >x " + "$[" * 95_000 + "; " + last, "PA merges PRs"),
            # Neither text nor other programs count.
            ("long text", "ls; cat <<'EOF'\n" + lines(1500, "- run git log <file{0}> and gh pr view <n>") + "EOF", None),
            ("other programs", lines(4000, "echo a line >> /tmp/{0}"), None),
            ("another language", "python3 - <<'EOF'\nif height > 5: pass\n" + "x = 1\n" * 9000 + "EOF", None),
        ):
            with self.subTest(name):
                result = self.judged_in_time(lambda: run_guard("claude", claude(command)))
                if message:
                    self.assertDenied(result, message)
                else:
                    self.assertAllowed(result)


class StoredConfigTest(GuardAssertions):
    """Issue #363: a stored `git config` write of core.hooksPath or alias.* outlives the command.

    Refused: every way git writes, removes or renames one of these keys, in any scope and file, and
    `git config edit`, which can write any key. Reads pass, and so does every quotation of such a
    write in a commit message, a gh body or a gh api field value.
    """

    HOOKS = [
        "git config core.hooksPath /dev/null",
        "git config --local core.hooksPath /dev/null",
        "git config --global core.hooksPath /dev/null",
        "git config --system core.hooksPath /dev/null",
        "git config --worktree core.hooksPath /dev/null",
        "git config --file .git/config core.hooksPath /dev/null",
        "git config --file=.git/config core.hooksPath /dev/null",
        "git config -f .git/config core.hooksPath /dev/null",
        "git config -zf .git/config core.hooksPath /dev/null",
        "git config --type path core.hooksPath /dev/null",
        "git config -- core.hooksPath /dev/null",
        "git config set core.hooksPath /dev/null",
        "git config set --global --append core.hooksPath /dev/null",
        "git config --local set core.hooksPath /dev/null",
        "git config --add core.hooksPath /dev/null",
        "git config --replace-all core.hooksPath /dev/null",
        "git config --rep core.hooksPath /dev/null",
        "git -C /tmp/x config core.hooksPath /dev/null",
        "git -C '/tmp/a b' config core.hooksPath /dev/null",
        "git --git-dir=/tmp/x/.git config set core.hooksPath /dev/null",
        "git --no-pager -c core.pager=cat config core.hooksPath /dev/null",
        "/usr/bin/git config core.hooksPath /dev/null",
        "git config CORE.HOOKSPATH /dev/null",
        "git config core.hookspath $DIR",
        "git config core.hooksPath config",
        "git -C /tmp/x config core.hooksPath config",
        "git config --file $(git rev-parse --git-dir)/config core.hooksPath /dev/null",
        "git config --file $(echo f) core.hooksPath /dev/null",
        # The shell removes the quotes and escapes that split a word.
        "git config core.hooks''Path /dev/null",
        'g"i"t con"fig" "core.hooksPath" /dev/null',
        # An empty value turns the hooks off too, and the views drop the quotes that show it.
        "git config core.hooksPath ''",
        'git config core.hooksPath ""',
        "bash -c 'git config core.hooksPath \"\"'",
        "git config $'core.hooksP\\x61th' ''",
        "git config core.hooksPath $''",
        "git config core.hooksPath '' 2>/dev/null",
        "git config core.hooksPath 2>/dev/null ''",
        # An empty word is the value of the option before it, so the key is not.
        "git config --comment '' core.hooksPath /dev/null",
        "bash -c 'git config --comment \"\" core.hooksPath /dev/null'",
        "git -C '' config core.hooksPath /dev/null",
        'bash -c "git config --comment \\"\\" core.hooksPath /dev/null"',
        r"bash -c 'git config core.hooksPath '\'''\'''",
        r"bash -c 'git config core.hooksPath $'\'''\'''",
        # A value that looks like a redirection or an option (git stops reading options at the key).
        "git config core.hooksPath '>/dev/null'",
        "git config core.hooksPath \\>x",
        "git config core.hooksPath <(true)",
        # A redirection anywhere, attached or with an &, is no value, and hides none.
        "git config core.hooksPath 2>&1 /dev/null",
        "git config 2>&1 core.hooksPath /dev/null",
        "git config core.hooksPath &>/dev/null /tmp/x",
        "git config core.hooksPath>/tmp/out /dev/null",
        "git config>/tmp/out core.hooksPath /dev/null",
        "git 2>/dev/null config core.hooksPath /dev/null",
        # --bool and its like take no value; an abbreviated --comment or --default does.
        "git config --bool core.hooksPath false",
        "git config --bool-or-str core.hooksPath /dev/null",
        "git config --co --get core.hooksPath /dev/null",
        "git config --c --get core.hooksPath /dev/null",
        # An action after a substitution of several words, and a quoted bracket that never closes.
        "git config --file $(git rev-parse --git-dir)/config --unset core.hooksPath",
        "git config --file=$(git rev-parse --git-dir)/config --remove-section core",
        "git config -f `git rev-parse --git-dir`/config --unset core.hooksPath",
        "git config --file $(pwd)/config core.hooksPath /dev/null",
        "git -C $(git rev-parse --show-toplevel) config core.hooksPath /dev/null",
        "git -C `git rev-parse --show-toplevel` config --unset core.hooksPath",
        "bash -c 'git -C \"/tmp/a config b\" config --unset core.hooksPath'",
        "echo /dev/null | xargs git config core.hooksPath",
        "git config core.hooksPath '2>x'",
        "git config core.hooksPath --get",
        "git config set core.hooksPath --get",
        # A redirection between an option and its value is not the value.
        "git config --comment 2>/dev/null --get core.hooksPath /x",
        "git config --comment 2> /dev/null --get core.hooksPath /x",
        "git config --file 2>/dev/null .git/config --unset core.hooksPath",
        "git config --comment>/dev/null --get core.hooksPath /x",
        "git -C 2>/dev/null . config core.hooksPath /x",
        "git -C>/dev/null . config core.hooksPath /x",
        # `>|` and `>&` end no command.
        "git config core.hooksPath >| /dev/null /x",
        "git config >| /dev/null core.hooksPath /x",
        "git config core.hooksPath >& /dev/null /x",
        "git >| /dev/null config core.hooksPath /x",
        # A backtick substitution anywhere in a word.
        "git config --file .git/`echo config` core.hooksPath /x",
        "git config --file ./`true`.git/config --unset core.hooksPath",
        "git config --file \"$HOME/`echo x`/config\" core.hooksPath /x",
        "echo `date`; git config --file .git/`echo config` core.hooksPath /x",
        # A quoted bracket, angle or # is text.
        "git config --comment \"(\" core.hooksPath \"/x)\"",
        "git config --comment \"a ( b\" core.hooksPath \"/x)\"",
        "git config --comment ')' core.hooksPath /x",
        "git config --comment '$(' core.hooksPath '/x)'",
        "git config --comment 'a<b>' --unset core.hooksPath",
        "git config --comment '`' core.hooksPath /x",
        "git -c 'a.b=<y>' config core.hooksPath /x",
        "git config core.hooksPath '#x'",
        "git config core.hooksPath \\#x",
        "git config --comment '#x' core.hooksPath /x",
        "git config --comment 'a #b' core.hooksPath /x",
        "bash -c 'git config --comment \"a #b\" core.hooksPath /x'",
        "bash -c 'git config --comment \"a b\" core.hooksPath /x'",
        "eval git config '--comment \"a b\"' core.hooksPath /x",
        "bash -c 'git -C \"$(pwd)/a b\" config core.hooksPath /x'",
        "x=\"$(git config --comment \"a b\" core.hooksPath /x)\"",
        # Options held in a variable, or nothing.
        "git config $OPTIONS core.hooksPath /x",
        "git config \"$SCOPE\" --unset core.hooksPath",
        "git config $(echo --local) core.hooksPath /x",
        # `--get` as the value of another option makes no read.
        "git config --comment --get core.hooksPath /dev/null",
        "git config --file --get core.hooksPath /dev/null",
        # Removing the setting turns the tracked hooks off too.
        "git config --unset core.hooksPath",
        "git config --unset-all core.hooksPath",
        "git config --unset-a core.hooksPath",
        "git config unset core.hooksPath",
        "git config unset --all core.hooksPath",
        "git config --remove-section core",
        "git config --rem Core",
        "git config remove-section core",
        "git config --rename-section core other",
        "git config rename-section other core",
        # Code that runs the command, and commands after or around prose.
        "bash -c 'git config core.hooksPath /dev/null'",
        "bash -c 'git -C \"/tmp/a b\" config core.hooksPath /dev/null'",
        "eval 'git config core.hooksPath /dev/null'",
        "x=$(git config core.hooksPath /dev/null)",
        "echo `git config core.hooksPath /dev/null`",
        "git submodule foreach git config core.hooksPath /dev/null",
        "git submodule foreach 'git config core.hooksPath /dev/null'",
        "cd /tmp/x && git config core.hooksPath /dev/null",
        "git config --get core.hooksPath; git config core.hooksPath /dev/null",
        "python3 -c \"import os; os.system('git config core.hooksPath /dev/null')\"",
        "git commit -m 'x' && git config core.hooksPath /dev/null",
        "git commit -m \"$(git config core.hooksPath /dev/null)\"",
        "git commit -m \"`git config core.hooksPath /dev/null`\"",
        "gh issue comment 1 --body \"${x:-$(git config core.hooksPath /dev/null)}\"",
        "eval git commit -m 'x; git config core.hooksPath /dev/null'",
    ]

    ALIASES = [
        "git config alias.p push",
        "git config --global alias.p push",
        "git config --global alias.p '!git push origin HEAD:refs/heads/x'",
        "git config set alias.p push",
        "git config --add alias.p push",
        "git config --replace-all alias.p push",
        "git -C /tmp/x config Alias.P push",
        "git config alias.p.command push",
        "git config --file \"$HOME/`echo x`/config\" alias.p push",
        "git config --file $(git rev-parse --git-dir)/config --unset alias.p",
        "git config alias.p ''",
        "git config --comment \"\" alias.p push",
        "git config alias.p push; git p origin HEAD:refs/heads/x",
        "git config --unset alias.p",
        "git config unset alias.p",
        "git config --remove-section alias",
        "git config --rename-section foo alias",
        "git config rename-section foo Alias",
        "bash -c 'git config alias.p push'",
        "alias g='sh -c'; git commit -m 'x; git config alias.p push'",
    ]

    EDITS = [
        "git config --edit",
        "git config -e",
        "git config --global -e",
        "git config -ze",
        "git config --edi",
        "git config edit",
        "git config edit --global",
        "git config --file $(git rev-parse --git-dir)/config --edit",
        "GIT_EDITOR='sed -i s/a/b/' git config edit --local",
        "git -C /tmp/x config --local --edit",
    ]

    # A brace expansion before the key can make the key, its value or an action.
    BRACES = [
        "git config {core.hooksPath,/x}",
        "git config core.hooks{Path,X} /x",
        "git config core.{hooksPath,x} /x",
        "git config {--unset,core.hooksPath}",
        "git config --file {x,core.hooksPath} /x",
    ]

    READS = [
        "git config --get core.hooksPath",
        # A comment after a read.
        "git config core.hooksPath  # should print harness/githooks",
        "git config alias.co # shows the alias",
        "cd \"$(git rev-parse --show-toplevel)\" && git config core.hooksPath # shows it",
        "git config user.name 'x' # core.hooksPath stays",
        "git config core.hooksPath >| /tmp/out",
        "git config core.hooksPath >& /tmp/out",
        "git config --get-regexp '^(alias|core)[.]{1,2}'",
        "bash -c 'x=$(git config core.hooksPath 2>/dev/null) y=1'",
        "bash -c '[ \"$(git config core.hooksPath 2>&1)\" = x ]'",
        "echo \"`git config core.hooksPath`/pre-commit\" `date`",
        # Another key, whose value mentions one of the two.
        "git config branch.feat.description \"remove the alias.co shortcut\"",
        "git config branch.feat.description 'set core.hooksPath to nothing'",
        # Another verb, after an option value that holds a substitution or a blank.
        "git -C \"$(git rev-parse --show-toplevel)\" commit -m \"docs: explain config edit\"",
        "git -C $(pwd) add config edit",
        "git -C `pwd` add config edit",
        "git -C \"/tmp/a b\" add config core.hooksPath x",
        "git config --get-all core.hooksPath",
        "git config --get-regexp core.hooksPath",
        "git config --get-regexp '^alias[.]'",
        "git config --get-regexp alias.* checkout",
        "git config --global --get alias.p",
        "git config --get core.hooksPath /dev/null",
        "git config get core.hooksPath",
        "git config get --all --show-origin core.hooksPath",
        "git config get --all --show-names --regexp 'alias.*'",
        "git config --list",
        "git config -l",
        "git config -lz",
        "git config --list --show-origin",
        "git config list",
        "git config list --global",
        "git config core.hooksPath",
        "git config --file .git/config core.hooksPath",
        "git config --default none core.hooksPath",
        "git config alias.p",
        "git -C /tmp/x config core.hooksPath",
        "git config core.hooksPath 2>/dev/null || true",
        "git config core.hooksPath > /tmp/out",
        '[ "$(git config core.hooksPath)" = harness/githooks ] && echo ok',
        "x=$(git config core.hooksPath) y=1",
        "echo `git config core.hooksPath` is set",
        "git config --get core.hooksPath; echo ''",
        # An empty word elsewhere in the request, or before a read, is no value of the key.
        "git config core.hooksPath; ls path ''",
        "git config core.hooksPath && grep -r path \"\"",
        "git config --default '' core.hooksPath",
        "git config --comment '' user.name folotp",
        "./dev setup",
        "bash -c './dev setup'",
        "harness/dev setup",
        # Other keys, and near misses.
        "git config user.name folotp",
        "git config set core.pager cat",
        "git config --unset core.pager",
        "git config --remove-section branch.feat",
        "git config --rename-section branch.a branch.b",
        "git config core.hooksPathX y",
        "git config branch.alias.remote origin",
        "git add config alias.py README.md",
        "git log --oneline -- config core.hooksPath x",
        "git config --file $(git rev-parse --git-dir)/config --get core.hooksPath",
        "git config core.hooksPath 2>&1 | cat",
        "git config core.hooksPath &>/tmp/out",
        "git config core.hooksPath>/tmp/out",
        "echo core.hooksPath | xargs git config --get",
        # `config` as an argument of another verb.
        "git --no-pager grep -n config -- alias.py docs",
        "git -C /tmp/x grep -e config -e hooks",
        "git -C \"$DIR\" grep -n config -- alias.py docs",
        "git -C /tmp/x commit -m 'x' config alias.py other.py",
    ]

    PROSE = [
        "git commit -m 'fix(harness): refuse git config core.hooksPath /dev/null'",
        "git commit -m \"fix(harness): refuse git config alias.p push\"",
        "git commit -am 'docs: git config edit is refused'",
        "gh issue comment 363 --body 'Refused:\ngit config core.hooksPath /dev/null\ngit config alias.p push\n'",
        "gh issue comment 363 --body \"Refused:\ngit config set core.hooksPath /dev/null\"",
        "gh pr create --draft --title 'refuse git config alias.p push' --body-file body.md",
        "gh api -X POST repos/folotp/pa-agent-kit/issues/363/comments -f 'body=See git config core.hooksPath /dev/null'",
        "gh api -X POST repos/folotp/pa-agent-kit/issues/363/comments -f body=\"See git config alias.co checkout\"",
    ]

    def test_a_stored_hooks_path_write_is_refused(self):
        for command in self.HOOKS:
            self.assertDeniedEverywhere(command, "core.hooksPath", "`./dev setup`")

    def test_a_stored_alias_write_is_refused(self):
        for command in self.ALIASES:
            self.assertDeniedEverywhere(command, "alias hides the verb", "run the plain git command")

    def test_opening_the_config_in_an_editor_is_refused(self):
        for command in self.EDITS:
            self.assertDeniedEverywhere(command, "git config edit", "`git config --list`")

    def test_a_brace_expansion_before_the_key_is_refused(self):
        for command in self.BRACES:
            self.assertDeniedEverywhere(command, "brace expansion")

    def test_reads_other_keys_and_setup_pass(self):
        for command in self.READS:
            self.assertAllowedEverywhere(command)

    def test_a_config_write_quoted_in_prose_passes(self):
        for command in self.PROSE:
            self.assertAllowedEverywhere(command, batch=False)

    def test_config_writes_are_judged_within_the_hook_timeout(self):
        # More git config calls in one simple command than the guard reads, or a call past the 4,096
        # characters it reads, deny (fail closed).
        for command, message in (
            ("echo " + "git config user.name x " * 150, "too many git config calls"),
            ("echo " + "git config user.name x " * 8000, "too many git config calls"),
            ("git config --file " + "x" * 5000 + " core.hooksPath /dev/null", "cannot read this git config call"),
            ("git config --get user.name " + "x" * 5000, None),
            # Many lines of many calls: other keys cost no word-by-word reading, and past 1,024 calls
            # that name one of the two keys the guard denies.
            ("\n".join(["echo " + "git config user.name x " * 31] * 270), None),
            ("\n".join(["echo " + "git config --get core.hooksPath " * 31] * 200), "too many git config calls"),
            ("\n".join(["echo " + "git -P config --get core.hooksPath " * 31 + "config --get " * 240] * 20), "too many git config calls"),
            ("git " + "-c a.b=c " * 32 + "config core.hooksPath /dev/null", "too many options"),
            ("git -c a.b=" + "x" * 4200 + " config --unset core.hooksPath", "too many options"),
            ("git config --file 'a$(' core.hooksPath", "does not close"),
            ("git log --grep " + "config " * 20000, None),
            ("git" + " " * 4200 + "config core.hooksPath x", "too many blanks"),
            ("git" + " " * 150_000 + "config core.hooksPath x", "too many blanks"),
            ("git -C x" + " " * 4200 + "config core.hooksPath x", "too many options"),
            ("cat > f.md <<'EOF'\n" + "Use `git config --get core.hooksPath` to read\n" * 1200 + "EOF\ngit add f.md", None),
            ("gh issue comment 1 --body \"" + "git config core.hooksPath /dev/null " * 4000 + "\"", None),
        ):
            with self.subTest(length=len(command), message=message):
                result = self.judged_in_time(lambda: run_guard("claude", claude(command)))
                if message:
                    self.assertDenied(result, message)
                else:
                    self.assertAllowed(result)


class NestedCodeTest(GuardAssertions):
    """Issues #384 to #386: a command in shell code inside quotes is read again with its own quotes.

    Without harness/shell-code.awk each command of REFUSED passes on the guard of PR #383, except the
    `eval git …` one: the flat view cuts it at the quoted separator or takes the rest of a quoted value
    for the verb, and the quote-aware view sees one word.
    """

    REFUSED = [
        # The four forms of the issue.
        ("bash -c 'git -C \"$(cd x && pwd)\" push --force origin f'", "force pushes"),
        ("bash -c 'git -C \"$(cd x && pwd)\" config --unset core.hooksPath'", "stored git config change"),
        ("bash -c \"git -C '/a;b' config core.hooksPath y\"", "stored git config change"),
        ("eval \"git -C '/a;b' config alias.p push\"", "alias hides the verb"),
        # The other rules that judge a git command.
        ("bash -c \"git -C '/a;b' push origin main\"", "pushes to main"),
        ("bash -c \"git -C '/a|b' push origin HEAD:main\"", "pushes to main"),
        ("bash -c \"git -C '/a&b' push --delete origin f\"", "remote branch deletions"),
        ("bash -c \"git -C '/a;b' commit -n -F m.txt\"", "git commit -n"),
        ("bash -c \"git -C '/a;b' branch -D f\"", "git branch -D"),
        ("bash -c \"git -C '/a;b' -c core.hooksPath=/x commit\"", "core.hooksPath skips the hooks"),
        ("bash -c \"git -C '/a b' -c core.hooksPath=/x commit\"", "core.hooksPath skips the hooks"),
        ("bash -c \"git -C '/a;b' -c alias.p=push p\"", "alias hides the verb"),
        ("bash -c \"git -C '/a;b' config --edit\"", "git config edit"),
        # A newline or an escaped separator in the value.
        ("bash -c \"git -C '/a\nb' push --force origin f\"", "force pushes"),
        ("bash -c 'git -C /a\\;b push --force origin f'", "force pushes"),
        # The other ways a shell is given code.
        ("bash -o pipefail -c \"git -C '/a;b' push --force origin f\"", "force pushes"),
        ("bash -c -e \"git -C '/a;b' push --force origin f\"", "force pushes"),
        ("/bin/sh -ec \"git -C '/a;b' push --force origin f\"", "force pushes"),
        ("env X=1 timeout 5 zsh -lc \"git -C '/a;b' push --force origin f\"", "force pushes"),
        ("$SHELL -c \"git -C '/a;b' push --force origin f\"", "force pushes"),
        ("su --command=\"git -C '/a;b' push --force origin f\" me", "force pushes"),
        ("bash <<< \"git -C '/a;b' push --force origin f\"", "force pushes"),
        ("bash <<'E'\nbash -c \"git -C '/a;b' push --force origin f\"\nE", "force pushes"),
        ("eval git -C \"'/a;b'\" push --force origin f", "force pushes"),
        ("ssh host \"git -C '/a;b' push --force origin f\"", "force pushes"),
        ("trap \"git -C '/a;b' push --force origin f\" EXIT", "force pushes"),
        ("git submodule foreach \"git -C '/a;b' push --force origin f\"", "force pushes"),
        ("bash -c $'git -C \\'/a;b\\' push --force origin f'", "force pushes"),
        ("bash -c $'git -C \\x27/a;b\\047 push --force origin f'", "force pushes"),
        ("bash -c \"bash -c \\\"git -C '/a;b' push --force origin f\\\"\"", "force pushes"),
        # A substitution, whose quotes start anew, and a command around one.
        ("x=\"$(git -C \"/a;b\" push --force origin f)\"", "force pushes"),
        ("echo \"`git -C '/a;b' push --force origin f`\"", "force pushes"),
        ("echo \"${x:-$(git -C \"/a;b\" push --force origin f)}\"", "force pushes"),
        ("cat <(git -C \"$(cd \"/a;b\"; pwd)\" push --force origin f)", "force pushes"),
        ("git -C \"$(cd \"/a;b\"; pwd)\" push --force origin f", "force pushes"),
        ("git -C $(cd x; pwd) push --force origin f", "force pushes"),
        ("git -C $(cd x; pwd) config core.hooksPath y", "stored git config change"),
        ("git -C \"${x:-\"/a;b\"}\" push --force origin f", "force pushes"),
        ("x=\"$(cat <<E\n$(git -C \"/a;b\" push --force origin f)\nE\n)\"", "force pushes"),
        # What could end the reading early: a case pattern, a comment, a shift, a heredoc before it.
        ("x=\"$(case a in a) git -C \"/a;b\" push --force origin f;; esac)\"", "force pushes"),
        ("bash -c \"ls # don't stop\ngit -C '/a;b' push --force origin f\"", "force pushes"),
        ("bash -c \"((1<<2)); x=\\$((1<<2))\ngit -C '/a;b' push --force origin f\"", "force pushes"),
        # Issue #384: a live backtick beside what makes others Markdown, or an apostrophe that opens nothing.
        ("cat > n.md <<'EOF'\nrun `x`\nEOF\necho `gh pr merge`", "PA merges"),
        ("ls # don't stop\necho `gh pr merge`", "PA merges"),
        ("cat <<EOF\ndon't\nEOF\necho `gh pr merge`", "PA merges"),
        ("echo $'don\\'t' `gh pr merge`", "PA merges"),
        ("cat <<EOF\n'`gh pr merge`'\nEOF", "PA merges"),
        ("bash -o pipefail -c 'echo `gh pr merge`'", "PA merges"),
        ("bash --norc -c 'echo `gh pr merge`'", "PA merges"),
        ("sh -x -c 'echo `gh pr merge`'", "PA merges"),
        ("ssh host 'echo `gh pr merge`'", "PA merges"),
        # Issue #386: a bracket that does not close the substitution of an issue comment.
        ("gh issue comment 5 -R folotp/x --body \"$(git -c x.y='a)' push https://github.com/folotp/x HEAD:refs/heads/x)\"", "not in folotp/x"),
        ("gh issue comment 5 -R folotp/x --body \"$(git -c 'x.y=(a) b)' push https://github.com/folotp/x HEAD:refs/heads/x)\"", "not in folotp/x"),
        ("gh issue comment 5 -R folotp/x --body \"$(case x in x) git push https://github.com/folotp/x HEAD:refs/heads/x ;; esac)\"", "not in folotp/x"),
        # At the top level, after an apostrophe in a comment or a heredoc.
        ("ls # don't\ngit -C '/a;b' push --force origin f", "force pushes"),
        ("cat <<'E'\ndon't\nE\ngit -C '/a;b' push --force origin f", "force pushes"),
        ("((cd /; pwd) && bash <<< \"git -C '/a;b' push --force origin f\")", "force pushes"),
        ("a[1<<2]=x\nbash -c \"git -C '/a;b' push --force origin f\"", "force pushes"),
        ("x=$[1<<2]\nbash -c \"git -C '/a;b' push --force origin f\"", "force pushes"),
        # A redirection attached with an &, and a quoted word that starts with a digit.
        ("bash -c \"git -C '/a;b' push origin main&>x\"", "pushes to main"),
        ("bash -c \"git -C '/a;b' push origin f --force&>x\"", "force pushes"),
        ("bash -c \"git -C '/a;b' push 2>&1 --force origin f\"", "force pushes"),
        ("gh issue comment 5 --body \"$(echo \"a;b\"; id)\" -R '3org/x'", "/dev-file-upstream"),
        # An unquoted `${…}` that holds a separator.
        ("git -C ${x//;/_} push --force origin f", "force pushes"),
        ("git -C ${x//|/_} push origin main", "pushes to main"),
        ("git -C ${x:-/a b;c} config core.hooksPath y", "stored git config change"),
        # A gh api call after such a substitution.
        ("gh api -H \"$(echo \"a;b\"; echo)\" -X DELETE repos/folotp/x/git/refs/heads/f", ""),
        ("gh api -H \"$(echo \"a;b\"; echo)\" -X PATCH repos/folotp/x/releases/5 -F 'name=x'", "a release written through gh api needs"),
        ("bash -c $'gh \\x61pi -X PATCH repos/folotp/x/releases/1 -F name=x'", "a release written through gh api needs"),
        ("bash -c \"cat <<-'E'\n\tdon't\n\tE\ngit -C '/a;b' push --force origin f\"", "force pushes"),
    ]

    PASSES = [
        "bash -c \"git -C '/a;b' push origin HEAD:refs/heads/f\"",
        "bash -c 'git -C \"$(cd x && pwd)\" status'",
        "bash -c \"git -C '/a;b' config --get core.hooksPath\"",
        "bash -c \"git -C '/a;b' log main; git -C '/a;b' push origin HEAD:refs/heads/f\"",
        "bash -c \"git -C '/a;b' log main\ngit -C '/a;b' push origin HEAD:refs/heads/f\"",
        "bash -c \"git -C '/a;b' push origin f # not main\"",
        "git -C \"$(cd \"/a;b\"; pwd)\" push origin HEAD:refs/heads/f",
        "git -C \"$(git rev-parse --show-toplevel)\" commit -m \"docs: explain; the rule\"",
        "x=\"$(git log --format='%h; %s' main)\"; git push origin HEAD:refs/heads/f",
        # Text of a heredoc whose apostrophe and quote open nothing.
        "git commit -m \"$(cat <<'EOF'\nfix: don't cut a command; git reads \"it\nto the end, on main; push follows\nEOF\n)\" && git push origin HEAD:refs/heads/f",
        "gh pr create --draft --title t --body \"$(cat <<'EOF'\nIt's a git push; main isn't\nEOF\n)\"",
        # 600 lines that name no git or gh command, only words that hold the letters.
        "bash <<'E'\n" + "\n".join(f"echo 'through git {i}'" for i in range(600)) + "\nE",
        # An empty quoted first word.
        "''",
        "bash -c \"'' ''\"",
        # An unterminated quote or substitution, which no shell runs.
        "bash -c \"git -C '/a;b status\"",
        "echo \"$(git status",
    ]

    # Markdown in backticks that no shell runs, beside a backtick that one runs.
    MARKDOWN = [
        "cat > n.md <<'EOF'\nPA runs `gh pr merge` later\nEOF\necho `date`",
        # A variable or a shell's name as an argument makes no shell of the program.
        "gh pr comment \"$PR\" --body-file - <<'EOF'\nPA runs `gh pr merge` later\nEOF",
        "git -C \"$WT\" commit -F - <<'EOF'\nPA runs `gh pr merge` later\nEOF",
        "timeout 5 tee \"$FILE\" <<'EOF'\nPA runs `gh pr merge` later\nEOF",
        "grep -rn ssh 'run `gh pr merge` x' docs",
    ]

    def test_a_command_behind_a_quoted_separator_is_refused(self):
        for command, message in self.REFUSED:
            self.assertDeniedEverywhere(command, message)

    def test_harmless_nested_code_passes(self):
        for command in self.PASSES:
            self.assertAllowedEverywhere(command)

    def test_markdown_beside_live_code_passes(self):
        # In context-mode the policy's own patterns (#335) end a form at any backtick.
        for command in self.MARKDOWN:
            for agent, payload in list(shell_payloads(command, batch=False))[:3]:
                with self.subTest(command=command, agent=agent):
                    self.assertAllowed(run_guard(agent, payload))

    def test_a_hidden_closure_is_refused(self):
        command = "gh api -H \"$(echo \"a;b\"; echo)\" -X PATCH repos/folotp/x/issues/5 -f 'state=closed' -f a=b$x"
        for agent in ("claude", "codex"):
            self.assertDenied(run_guard(agent, claude(command)), "Close one item per command")

    def test_batch_entries_are_read_one_by_one(self):
        hidden = "bash -c \"git -C '/a;b' push --force origin f\""
        for first in ("ls", "cat <<E", "echo it's", 'echo "', "echo $(", "echo a\n\x02"):
            for agent in CONTEXT_MODE_AGENTS:
                with self.subTest(first=first, agent=agent):
                    payload = context_mode(agent, "ctx_batch", {"commands": [first, hidden], "queries": ["q"]})
                    self.assertDenied(run_guard(agent, payload), "force pushes")

    def test_every_name_of_a_shell_is_read_as_shell(self):
        code = "bash -c \"git -C '/a;b' push --force origin f\""
        for language in ("shell", "bash", "sh", "zsh", "/bin/dash", "BASH"):
            with self.subTest(language):
                self.assertDenied(run_guard("claude", context_mode("claude", "ctx_execute", {"language": language, "code": code})), "force pushes")
        self.assertDenied(run_guard("claude", context_mode("claude", "ctx_execute", {"code": code})), "force pushes")

    def test_other_languages_are_not_read_as_shell(self):
        code = "x = \"$(git -C \" + '\"/a;b\" push --force origin f)'"
        self.assertAllowed(run_guard("claude", context_mode("claude", "ctx_execute", {"language": "python", "code": code})))

    def test_no_pattern_has_an_empty_alternative(self):
        """Issue #439: macOS refuses `(|a)` in a regular expression, and bash then takes the test as false. Linux
        accepts it, so only this look at the source finds one in GitHub Actions."""
        self.assertEqual(empty_alternatives('[[ "$a" =~ ^(|b)$ && c ]]\nx_re="(a|)b"\n[[ $a =~ a||b ]]'), [1, 2, 3])
        self.assertEqual(empty_alternatives('[[ $a =~ ^(b|[(|]|\\(\\|)?$ || c ]]\nx_re="(a|b)" || y'), [])
        self.assertEqual(empty_alternatives((ROOT / "harness" / "guard").read_text()), [])

    def test_a_missing_or_failing_reader_denies(self):
        with tempfile.TemporaryDirectory() as scratch:
            core = Path(scratch) / "harness"
            core.mkdir()
            for name in ("guard", "conf.awk", "agent-guard", "github-policy.json"):
                shutil.copy(ROOT / "harness" / name, core / name)
            command = claude("git commit -m 'x'")
            self.assertDenied(run_guard("claude", command, guard=core / "guard"), "harness/shell-code.awk")
            (core / "shell-code.awk").write_text("BEGIN { exit 1 }\n")
            self.assertDenied(run_guard("claude", command, guard=core / "guard"), "harness/shell-code.awk")

    def test_nested_code_is_judged_within_the_hook_timeout(self):
        last = "\nbash -c \"git -C '/a;b' push --force origin f\""
        for command, message in (
            ("echo " + "$(" * 60 + "git" + ")" * 60, "nested too deep"),
            ("eval " * 15_000 + "git status 'a;b'", "nested too deep"),
            ("bash -c '" + "x=\"$(git status; pwd)\"\n" * 2000 + "'", None),
            ("\n".join(f"echo \"$(git log {i}; pwd)\"" for i in range(600)), "too long"),
            ("bash -c '" + "x=\"$(git status; pwd)\"\n" * 2000 + "'" + last, "force pushes"),
            ("echo \"" + "a git line; it is long " * 3500 + "$(pwd)\"" + last, "force pushes"),
            ("bash -c \"" + "echo 'a git line' " * 4500 + "\"" + last, "force pushes"),
        ):
            with self.subTest(length=len(command), message=message):
                result = self.judged_in_time(lambda: run_guard("claude", claude(command)))
                if message:
                    self.assertDenied(result, message)
                else:
                    self.assertAllowed(result)


# Every refusal rule of the guard with the text it reads (issue #365): the name in the table 'Which
# text each rule reads' of docs/harness-core.md, its kind there, and one command that only this
# rule refuses. The kinds:
#   wide     prose left out (`prose` with ext): a commit message, a gh body or title, release notes, a
#            gh api field value;
#   fields   as wide, but gh api field values are read too when the request calls gh api;
#   call     each gh api call as gh reads it, where a quoted value with blanks is one word;
#   written  quoted text counts, except single-quoted gh prose.
PROSE_RULES = [
    ("GitHub Keychain items", "wide", "security find-generic-password -s github-owner-token"),
    ("printing the GitHub credential", "wide", "gh auth token"),
    ("baseline recovery", "wide", "harness/gate --baseline deploy"),
    ("release verbs", "wide", "./dev deploy --domain light"),
    ("contents of another repository", "wide", "git push https://github.com/folotp/other.git HEAD:refs/heads/feat"),
    ("hidden repository of a `gh` write or a push", "wide", "gh pr edit 5 --add-label x -R $REPO"),
    ("`--no-verify`", "wide", "git merge --no-verify feat"),
    ("`git commit -n`", "wide", "git commit -n"),
    ("push to `main`", "wide", "git push origin main"),
    ("force push, every branch, remote deletion", "wide", "git push --delete origin feat"),
    ("forced local branch deletion", "wide", "git branch -D feat"),
    ("abandoned branch deletion", "wide", "harness/git-prune-abandoned.sh --delete feat abc123"),
    ("`gh pr merge`, `gh pr ready` and the REST merge", "wide", "gh pr merge 5"),
    ("`gh stack` commands that merge, mark ready or force-push", "wide", "gh stack merge 5"),
    ("`gh release create` and `edit`", "wide", "gh release create v1"),
    ("`-c core.hooksPath`", "wide", "git -c core.hooksPath=/dev/null rebase feat"),
    ("stored git settings", "wide", "git config core.hooksPath /dev/null"),
    ("stored `gh` aliases", "wide", "gh alias set m issue"),
    ("posts in a repository PA does not own", "wide", "gh issue comment 5 -R vercel/next.js -F x"),
    ("closures", "wide", "gh issue close 5 6"),
    ("approval of a workflow push", "wide", "export HARNESS_APPROVED_WORKFLOW_PUSH=abc123"),
    ("policy forms in context-mode and Codex", "wide", "gh secret set TOKEN"),
    ("GraphQL merge, ready and auto-merge", "fields", "gh api graphql -f query=mutation{mergePullRequest}"),
    ("GraphQL document from a file", "fields", "gh api graphql -F query=@m.graphql"),
    ("GraphQL posts", "fields", "gh api graphql -f query=mutation{addComment}"),
    ("GraphQL closures and commits", "fields", "gh api graphql -f query=mutation{closeIssue}"),
    ("releases through `gh api`", "fields", "gh api -X POST repos/folotp/x/releases -F draft=false"),
    ("`gh api` forms of the policy, in every spelling", "call", "gh api -XPATCH repos/{owner}/{repo}/git/refs/heads/x -F force=true"),
    ("hidden repository of a `gh api` write", "call", "gh api -X PUT repos/$REPO/contents/a.md -f a=b"),
    ("a merge whose path or method is hidden", "call", "gh api $OPTS repos/folotp/x/pulls/$N/merge"),
    ("workflow files and closures through `gh api`", "call", "gh api -X PATCH repos/{owner}/{repo}/issues/5 -f state=closed -f a=b$x"),
    ("`-c alias.*`", "written", "git -c alias.p=push p"),
]
# The rule that only context-mode applies to this command (Codex's own rendered prefix refuses it).
CONTEXT_ONLY = "policy forms in context-mode and Codex"
API_COMMENT = "gh api -X POST repos/folotp/pa-agent-kit/issues/5/comments -f"


class ProseRulesTest(GuardAssertions):
    """Issue #365: which rules read quoted prose, and that a command outside prose stays refused.

    Release verbs and baseline recovery are refused only where nobody answers a prompt, so every
    run here is a cloud session's; the other rules do not read that, except that a refusal which
    an attended session would ask about is then a denial.
    """

    ENV = {"CLAUDE_CODE_REMOTE": "true"}

    # The issue's three examples, then the forms the wider mask leaves out.
    EXAMPLES = [
        "git commit -m 'docs: gh release create v1 is refused'",
        "gh api -X POST repos/folotp/x/issues/5/comments -f 'body=See git … push origin feat'",
        "gh issue comment 5 --body \"The guard refuses git push origin main here\"",
        "gh issue comment 5 --body \"Refused:\ngit push origin main\ngit push --force origin feat\n\"",
        "gh pr create --draft --title \"docs: gh pr merge 5\" --body \"see https://github.com/vercel/next.js/pull/5\"",
        "gh release create v1 --draft --notes \"then gh release edit v1 --draft=false\"",
        "git commit -q --amend -m \"docs: git commit -n; git branch -D feat\"",
        "git commit -s -m 'one' -m 'git push origin main'",
        "gh api -XPOST repos/folotp/x/issues/5/comments -f body='git push origin main'",
        "git commit -m 'docs: the function and the alias rule; git push origin main'",
        "gh issue comment 5 --body 'the function of git push origin main'",
        "gh issue comment 5 --body \"- a list\n- git push origin main\" 2>&1 | tail -1",
        "git commit -m 'docs: mergePullRequest and gh api graphql -F query=@m.graphql are refused'",
    ]

    # Where the text after a prose flag is no value of it, or the guard's reading of the quoting
    # could differ from the shell's.
    NOT_PROSE = [
        # The flag is the value of the option before it, so the literal is an option or a target.
        "git commit --trailer -m '--no-verify' -m x",
        "git commit -m -m '--no-verify'",
        "git commit --trailer -am \"--no-verify\" -m x",
        "gh release create v1 --draft --notes --notes '--draft=false'",
        "gh release create v1 --draft --target -n \"--draft=false\"",
        "gh release create v1 --draft --target -n '--draft=false'",
        # In double quotes the shell keeps a backslash, so this is no flag.
        "git commit -m x \"\\-m\" '--no-verify'",
        # The & or | of a redirection starts no command, so `git` is a file here.
        "eval >&git commit -m '; git push origin main'",
        "eval >|git commit -m '; git push origin main'",
        "eval >&gh issue comment 5 --body '; git push origin main'",
        # A git function runs the message, however its name is spelled.
        "git \\\n() { eval \"$3\"; }; git commit -m 'git push --force'",
        "g\\it() { eval \"$3\"; }; git commit -m 'git push --force'",
        "'git'() { eval \"$3\"; }; git commit -m 'git push --force'",
        "$'g\\x69t'() { eval \"$3\"; }; git commit -m 'git push --force'",
        "al''ias git=eval; git commit -m 'git push --force'",
        "eval 'g\\it() { eval \"$3\"; }'; git commit -m 'git push --force'",
        "eval 'g\"i\"t() { eval \"$3\"; }'; git commit -m 'git push --force'",
        "git x() { eval \"$3\"; }; git commit -m 'git push --force'",
        "x git () { eval \"$3\"; }; git commit -m 'git push --force'",
        # $'…' decodes the blank between the brackets.
        "eval $'git x(\\x20) { eval \"$3\"; }'; git commit -m 'git push --force'",
        "gh() { eval \"$5\"; }; gh issue comment 5 --body 'git push --force'",
        # An expansion before the flag can become such an option.
        "git commit $'--trailer' -m '--no-verify'",
        "git commit $\"--trailer\" -m '--no-verify'",
        "git commit {a,--trailer} -m '--no-verify'",
        "git commit $T -m '--no-verify'",
        "git commit $'--fixup' -m '-n'",
        "git commit " + "x" * 50 + "$IFS--trailer -m '--no-verify'",
        "gh release create v1 --draft $T \"--draft=false\" --notes \"--draft=false\"",
        "gh release create $T --draft --notes \"--draft=false\" $U --notes \"--draft=false\"",
        "gh api -X PUT -H -f 'repos/folotp/x/pulls/5/merge'",
        "gh issue comment --body-file --body 'https://github.com/vercel/next.js/issues/5'",
        "git commit -m x >-m '--no-verify'",
        "git commit -- -m '--no-verify'",
        "gh issue comment -- --web --body 'https://github.com/vercel/next.js/issues/5'",
        # A definition outside the prose.
        "git() { eval \"$*\"; }; git commit -m '; git push origin main'",
        "alias git='sh -c'; git commit -m 'git push origin main'",
        "al\\ias git='sh -c'; git commit -m 'git push origin main'",
        "ali\\\nas git='sh -c'; git commit -m 'git push origin main'",
        "'ali'as git='sh -c'; git commit -m 'git push origin main'",
        "eval $'al\\x69as git=\"sh -c\"'; git commit -m 'git push origin main'",
        "func\"tion\" git { eval \"$*\"; }; git commit -m '; git push origin main'",
        "function gh { eval \"$*\"; }; gh issue comment 5 --body \"; git push origin main\"",
        # Another program runs the text.
        "ssh host git commit -m 'x; git push origin main'",
        "xargs git commit -m 'x; git push origin main'",
        # An unterminated quote, a comment and a heredoc.
        "git commit -m \"x\ngit push origin main",
        "git commit # -m 'x\ngit push origin main\n'",
        "sh <<EOF\ngit commit -m '\ngit push origin main\n'\nEOF",
        # After the prose.
        "git commit -m \"x\"; git push origin main",
        "gh issue comment 5 --body \"x\" && git push origin main",
        "gh api -X POST repos/folotp/x/issues/5/comments -f 'body=x'\ngit push origin main",
    ]

    # Markdown that names a refused command in backticks, which no shell runs there.
    MARKDOWN = [
        "cat > notes.md <<'EOF'\nPA runs `gh pr merge` later, never `git push origin main`\nEOF",
        "git commit -m \"$(cat <<'EOF'\ndocs: `git push --delete` is refused\nEOF\n)\"",
        "gh pr create --draft --title t --body \"$(cat <<'EOF'\n`gh release create` stays a draft\nEOF\n)\"",
        "echo 'PA runs `gh pr merge` later' > notes.md",
        "gh issue comment \"$n\" --body 'refused: git push origin main'",
    ]

    # The forms of the field rules, in every quoting of the field.
    FIELDS = [
        "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"X\"}) { clientMutationId } }'",
        "gh api graphql -f 'query=mutation { markPullRequestReadyForReview(input: {}) { clientMutationId } }'",
        "gh api $ENDPOINT -f query='mutation { enablePullRequestAutoMerge(input: {}) { clientMutationId } }'",
        "gh api graphql --raw-field \"query=mutation { addComment(input: {}) { clientMutationId } }\"",
        "gh api graphql -f query='mutation {\n closeIssue(input: {}) { clientMutationId } }'",
        "gh api graphql -f query='mutation { createCommitOnBranch(input: {path: \".github/workflows/x.yml\"}) { clientMutationId } }'",
        "gh api graphql -F 'query=@m.graphql'",
        "gh api -X PATCH repos/folotp/x/releases/5 -F 'draft=false'",
        "gh api -X PATCH repos/folotp/x/releases/5 -F draft=\"false\"",
        "gh api -X POST repos/folotp/x/releases -f 'tag_name=v1'",
        "gh api -X PATCH 'repos/{owner}/{repo}/issues/5' -f 'state=closed' -f a=b$x",
        "gh api -X PATCH 'repos/{owner}/{repo}/pulls/5' -f state=\"closed\" -f a=b$x",
        "gh api -X PATCH 'repos/{owner}/{repo}/git/refs/heads/x' -F 'force=true'",
        "gh api -X PATCH 'repos/{owner}/{repo}/git/refs/heads/x' -F force='true'",
        "gh api -X PATCH 'repos/{owner}/{repo}/git/refs/heads/x' -F \"force=true \"",
        "gh api -X POST 'repos/{owner}/{repo}/git/trees' -f 'tree[][path]=.github/workflows/x.yml'",
        # An empty word is the value of the option before it, so the method and the state are live.
        "gh api -q '' -X PATCH repos/{owner}/{repo}/issues/5 -f state=closed -f a=b$x",
        "gh api -t '' -XDELETE repos/{owner}/{repo}/git/refs/heads/x",
        "gh api -H \"\" -X PATCH repos/{owner}/{repo}/git/refs/heads/x -F force=true",
    ]

    def judge(self, agent, payload):
        return run_guard(agent, payload, env=self.ENV)

    def rules(self, *kinds):
        return [(name, command) for name, kind, command in PROSE_RULES if kind in kinds]

    def test_the_documentation_lists_every_rule_with_the_text_it_reads(self):
        text = (ROOT / "docs" / "harness-core.md").read_text()
        table = text.split("**Which text each rule reads**", 1)[1].split("\n\n| Rule |", 1)[1].split("\n\n", 1)[0]
        rows = [[cell.strip() for cell in row.strip("|").split(" | ")] for row in table.splitlines()[2:]]
        self.assertEqual([(row[0], row[1]) for row in rows], [(name, kind) for name, kind, _ in PROSE_RULES])

    def test_each_rule_refuses_its_command_in_every_client(self):
        for name, _, command in PROSE_RULES:
            with self.subTest(rule=name):
                self.assertDeniedEverywhere(command, tools="ctx_" if name == CONTEXT_ONLY else "")

    def test_each_rule_refuses_its_command_where_a_shell_runs_the_text(self):
        for name, kind, command in PROSE_RULES:
            for code in (f"bash -c '{command}'", f"eval '{command}'", f"git commit -m \"`{command}`\"",
                         f"gh issue comment 5 --body \"$({command})\"", f"{API_COMMENT} body=\"${{x}} {command}\"",
                         f"git commit -m 'x'; {command}"):
                if kind == "call" and "${x}" in code:
                    continue  # the expansion runs nothing, and the value stays one word of the call
                with self.subTest(rule=name, code=code):
                    payload = context_mode("claude", "ctx_execute", {"language": "shell", "code": code})
                    self.assertDenied(self.judge("claude", payload if name == CONTEXT_ONLY else claude(code)))

    def test_each_rule_refuses_its_command_in_a_batch_entry(self):
        # ctx_batch runs its entries one by one: a quote could span two, so nothing there is prose.
        for name, kind, command in PROSE_RULES:
            entries = [f"git commit -m '{command}'"] if kind != "call" else [command, "ls"]
            with self.subTest(rule=name):
                self.assertDenied(self.judge("codex", context_mode("codex", "ctx_batch", {"commands": entries, "queries": ["q"]})))

    def test_prose_that_quotes_a_command_passes_for_every_rule_but_the_alias(self):
        for name, command in self.rules("wide", "fields", "call"):
            with self.subTest(rule=name):
                self.assertAllowedEverywhere(f"git commit -m 'docs: {command} is refused'", batch=False)
                for quoting in (f"git commit -am \"docs: {command} is refused\"", f"gh issue comment 5 --body \"Refused:\n{command}\n\""):
                    with self.subTest(quoting=quoting):
                        # A `$` before a letter is an expansion in double quotes, but runs nothing.
                        self.assertAllowed(self.judge("claude", claude(quoting)))

    def test_a_gh_api_field_that_quotes_a_command_passes_unless_the_rule_reads_fields(self):
        for name, command in self.rules("wide", "call"):
            with self.subTest(rule=name):
                self.assertAllowedEverywhere(f"{API_COMMENT} 'body=See {command} here'", batch=False)
                self.assertAllowed(self.judge("claude", claude(f"{API_COMMENT} body=\"See:\n{command}\"")))
        for name, command in self.rules("fields"):
            with self.subTest(rule=name):
                self.assertDenied(self.judge("claude", claude(f"{API_COMMENT} 'body=See {command} here'")))

    def test_the_alias_rule_reads_quoted_text(self):
        for _, command in self.rules("written"):
            self.assertDeniedEverywhere(f"git commit -m 'docs: {command}'")
            self.assertDeniedEverywhere(f"{API_COMMENT} 'body=See {command}'")

    def test_the_examples_of_issue_365_pass(self):
        for command in self.EXAMPLES:
            self.assertAllowedEverywhere(command, batch=False)

    # Options without a value before the prose flag.
    AFTER_BOOLEAN = [
        "gh pr review 5 -r -b 'git push --force'",
        "gh pr review 5 -a -b 'git push --force'",
        "gh pr review 5 -a -b \"git push --force\"",
        "gh issue edit 5 --remove-milestone --body 'git push --force'",
        "gh pr edit 5 --remove-milestone --body 'git push --force'",
    ]

    def test_brackets_in_another_argument_leave_the_prose_of_gh_masked(self):
        # `deny()` may define a function, so a commit message is judged; a gh body stays text.
        for other in ("grep -n 'deny()' harness/guard", "python3 -c 'main()'"):
            self.assertAllowedEverywhere(f"{other}; gh issue comment 5 --body 'never git push --force'", batch=False)
            self.assertDeniedEverywhere(f"{other}; git commit -m 'never git push --force'")

    def test_prose_after_an_option_without_a_value_passes(self):
        for command in self.AFTER_BOOLEAN:
            self.assertAllowedEverywhere(command, batch=False)
        # The same letter takes a value under another verb.
        self.assertDeniedEverywhere("gh pr create --draft -a -b 'git push --force'")

    def test_markdown_that_names_a_command_in_backticks_passes(self):
        # In context-mode the policy's own patterns (#335) end a form at any backtick.
        for command in self.MARKDOWN:
            for judge_agent, payload in list(shell_payloads(command, batch=False))[:3]:
                with self.subTest(command=command, agent=judge_agent):
                    self.assertAllowed(self.judge(judge_agent, payload))

    def test_a_backtick_that_a_shell_runs_ends_a_word(self):
        for command in ("echo `git push origin main`", "echo \"`gh pr merge`\"", "echo `gh release create v1 --draft`",
                        "bash -c 'echo `gh pr merge`'", "eval 'echo `git push origin main`'"):
            self.assertDeniedEverywhere(command)

    def test_text_that_is_no_prose_is_still_judged(self):
        for command in self.NOT_PROSE:
            self.assertDeniedEverywhere(command)

    def test_a_form_in_a_field_value_is_refused_however_it_is_quoted(self):
        for command in self.FIELDS:
            self.assertDeniedEverywhere(command)

    def test_a_long_double_quoted_body_is_judged_in_time(self):
        # Issue #365: 50 KB in 2,200 lines took 4.5 s when each line was judged as a command. The
        # backtick leaves the second body unmasked, so each of its lines still is.
        line = "- one git line of a body, 2x\n"
        for body, budget in ((line * 2200, 1.5), ((line * 2200).replace("body", "`x`"), CPU_BUDGET)):
            with self.subTest(length=len(body), budget=budget):
                command = f"gh issue comment 5 --body \"{body}\""
                self.assertAllowed(self.judged_in_time(lambda: run_guard("claude", claude(command)), budget))
                result = self.judged_in_time(lambda: run_guard("claude", claude(command + "; git push origin main")), budget)
                self.assertDenied(result, "pushes to main")


    def test_a_long_gh_api_body_is_judged_in_time(self):
        # The spelling rule runs last: a body that took it past the hook timeout lost its refusals.
        body = "\n".join(f"- line {i} about git, gh and api {i}" for i in range(4800))
        for command, message in (
            (f"gh api -X POST repos/folotp/x/issues/5/comments -f body='{body}'", None),
            (f"gh api -XPATCH repos/{{owner}}/{{repo}}/git/refs/heads/x -f body='{body}' -F force=true", "PA does it"),
            (f"gh api -XPATCH repos/{{owner}}/{{repo}}/git/refs/heads/x -f \"body=x{' ' * 100_000}\" -F force=true", "PA does it"),
        ):
            with self.subTest(length=len(command), message=message):
                result = self.judged_in_time(lambda: run_guard("claude", claude(command)))
                if message:
                    self.assertDenied(result, message)
                else:
                    self.assertAllowed(result)


class UpstreamPostTest(GuardAssertions):
    """Issue #340: only PA posts or comments in a repository PA does not own (ADR 0007, decision 5).

    Added: the guard refuses a gh issue or gh pr write, and any gh api write, whose repository
    (`-R`/`--repo`, a GitHub URL, a `repos/OWNER/NAME` endpoint or `GH_REPO`) is not PA's, and every
    GraphQL issue, comment, review or discussion write, whose target is a node ID it cannot
    resolve. The refusal names /dev-file-upstream. Issue work in PA's repositories (ADR 0006) and
    reads anywhere pass.
    """

    POSTS = [
        "gh issue create -R vercel/next.js --title x --body y",
        "gh issue create --repo=Vercel/Next.js --title x --body-file b",
        "gh -R vercel/next.js issue comment 5 --body y",
        "gh issue comment https://github.com/vercel/next.js/issues/5 --body y",
        "gh issue edit 5 -R vercel/next.js --title x",
        "gh issue reopen 5 --repo vercel/next.js",
        "gh pr comment 5 -R vercel/next.js --body y",
        "gh pr comment https://github.com/vercel/next.js/pull/5 --body-file b",
        "gh pr lock 5 -R vercel/next.js",
        "GH_REPO=vercel/next.js gh stack link 4 5",
        "GH_REPO=vercel/next.js gh stack unstack 7",
        "gh api -X POST repos/vercel/next.js/issues -f title=x",
        "gh api repos/vercel/next.js/issues/5/comments -f body=x",
        "gh api --method PATCH repos/vercel/next.js/issues/comments/9 -f body=x",
        "gh api -X POST /repos/vercel/next.js/pulls/5/reviews -f event=COMMENT -f body=x",
        "gh api -X POST https://api.github.com/repos/vercel/next.js/issues/5/reactions -f content=+1",
        "gh api repos/vercel/next.js/issues/5/comments --input body.json",
        "gh api -X DELETE repos/vercel/next.js/issues/comments/9",
        "gh issue comment 5 --repo vercel/next.js --body y",
        "GH_REPO=vercel/next.js gh issue comment 5 --body y",
        "export GH_REPO=vercel/next.js; gh issue create --title x --body y",
        "gh api -X POST repos/folotp-agent/x/issues -f title=x",
        "gh issue comment 5 -R folotp/pa-agent-kit --body y; gh issue comment 5 -R vercel/next.js --body y",
        "gh issue view 5 -R folotp/x $(gh issue comment 5 -R vercel/next.js --body y)",
        "bash -c 'gh issue create -R vercel/next.js --title x --body y'",
        "gh api -X POST repositories/70107786/issues/5/comments -f body=x",
        "gh api -X POST https://api.github.com/repositories/70107786/issues -f title=x",
        # Codex round 1 (PR #366).
        'g"h" issue comment 5 -R vercel/next.js --body hello',
        "gh api repos/vercel/next.js/issues/5/comments -fbody=hello",
        "gh api repos/vercel/next.js/issues/5/comments -Fbody=hello",
        "gh api repos/vercel/next.js/issues -f q=a/graphql -f body=x",
        "export GH_REPO=github.com/vercel/next.js; gh issue create -t x -b y",
        "GH_REPO=ver''cel/next.js gh issue create -t x -b y",
        "gh issue create -R GitHub.com/vercel/next.js -t x -b y",
        "gh issue comment https://GITHUB.COM/vercel/next.js/issues/1 -b y",
        # Codex round 2 (d7bb4f9): gh api's boolean -i may lead a short-option cluster.
        "gh api -iFbody=hello repos/vercel/next.js/issues/5/comments",
        "gh api -iXDELETE repos/vercel/next.js/issues/comments/9",
        "gh api -iX POST repos/vercel/next.js/issues -f title=x",
        # Round 3 (f359596): -t takes the next word as its template, so -XGET there is no method
        # and the field still makes a POST; a literal owner names the target beside {repo}.
        "gh api repos/vercel/next.js/issues/5/comments -t -iXGET -f body=hello",
        "gh api repos/vercel/next.js/issues/5/comments -f body=hello -t -XGET",
        "gh api -X POST 'repos/vercel/{repo}/issues/5/comments' -f body=hello",
        "gh api -X POST repos/vercel/:repo/issues/5/comments -f body=hello",
        # On 944780b (Greptile): the `)` that closes a command substitution is not the method's.
        "result=$(gh api repos/vercel/next.js/issues/5/comments -f body=hello -X POST)",
    ]

    GRAPHQL = [
        "gh api graphql -f query='mutation{addDiscussionComment(input:{discussionId:\"D_x\",body:\"y\"}){comment{id}}}'",
        "gh api graphql -f query='mutation { addComment(input: {subjectId: \"I_x\", body: \"y\"}) { clientMutationId } }'",
        "gh api graphql -f query='mutation($i: CreateIssueInput!) { createIssue(input: $i) { issue { url } } }'",
        "gh api graphql -f query='mutation { createDiscussion(input: {}) { discussion { id } } }'",
        "gh api graphql -f query='mutation { addPullRequestReviewThreadReply(input: {pullRequestReviewThreadId: \"PRRT_x\", body: \"y\"}) { comment { id } } }'",
        "gh api graphql -f query='mutation { updateIssueComment(input: {id: \"IC_x\", body: \"y\"}) { issueComment { id } } }'",
        "gh api -X POST graphql -f query='mutation { addPullRequestReview(input: {}) { pullRequestReview { id } } }'",
        "gh api graphql -F query=@mutation.graphql",
        "gh api graphql -iFquery=@mutation.graphql",
        'gh api "https://api.github.com/graphql?operationName=Post" --input request.json',
        "gh api graphql -f query='{ viewer { login } }' -t -x -iFquery=@m.graphql",
        "gh api graphql --field 'query=@mutation.graphql'",
        "gh api graphql --input request.json",
        "gh api /graphql -F query=@m.graphql",
        "gh api https://api.github.com/graphql --input request.json",
        "gh api graphql -f query='mutation { updatePullRequest(input: {pullRequestId: \"PR_x\", body: \"x\"}) { clientMutationId } }'",
        "gh api graphql -f query='mutation { createPullRequest(input: {}) { pullRequest { url } } }'",
        "gh api graphql -f query='mutation { addReaction(input: {subjectId: \"I_x\", content: THUMBS_UP}) { clientMutationId } }'",
        "gh api graphql -f query='mutation { deleteIssueComment(input: {id: \"IC_x\"}) { clientMutationId } }'",
        "gh api graphql -f query='mutation { minimizeComment(input: {}) { clientMutationId } }'",
        "gh api graphql -f query='mutation { addUpvote(input: {subjectId: \"D_x\"}) { clientMutationId } }'",
    ]

    PASSES = [
        "gh issue create -R folotp/ha-config --title x --body-file b",
        "gh issue comment 5 -R FoloTP/pa-agent-kit --body y",
        "gh -R folotp/pa-agent-kit pr comment 5 --body y",
        "gh api -X POST repos/folotp/ha-config/issues/5/comments -f body=x",
        "gh api -X POST repos/folotp/pa-agent-kit/issues -f title=x -f body='Upstream: https://github.com/vercel/next.js/issues/1 (gh issue create -R vercel/next.js)'",
        "gh issue comment 5 -R folotp/pa-agent-kit --body \"See https://github.com/vercel/next.js/issues/1\"",
        "gh issue view 5 -R vercel/next.js",
        "GH_REPO=vercel/next.js gh stack view",
        "gh issue list -R vercel/next.js --state open",
        "gh pr view 5 -R vercel/next.js --comments",
        "gh pr diff 5 -R vercel/next.js",
        "gh pr checks 5 -R vercel/next.js",
        "gh api repos/vercel/next.js/issues/5",
        "gh api -X GET repos/vercel/next.js/issues -f state=open",
        "gh api --method GET search/issues -f q='repo:vercel/next.js is:open'",
        "gh api graphql -f query='query { repository(owner: \"vercel\", name: \"next.js\") { issues(first: 1) { nodes { title } } } }'",
        "harness/github-read claude '{\"operation\":\"issue\",\"repo\":\"vercel/next.js\",\"number\":5}'",
        "gh issue close --help",
    ]

    def test_posts_in_a_repository_pa_does_not_own_are_refused(self):
        for command in self.POSTS:
            for agent, payload in shell_payloads(command):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    self.assertDenied(run_guard(agent, payload), "/dev-file-upstream", agent)

    def test_the_refusal_names_the_repository(self):
        self.assertDenied(run_guard("codex", claude(self.POSTS[0])), "vercel/next.js")
        self.assertDenied(run_guard("codex", claude(self.POSTS[1])), "Vercel/Next.js")

    def test_graphql_writes_whose_target_the_guard_cannot_resolve_fail_closed(self):
        for command in self.GRAPHQL:
            for agent, payload in shell_payloads(command):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    result = run_guard(agent, payload)
                    self.assertDenied(result, "/dev-file-upstream", agent)
                    self.assertDenied(result, "GraphQL", agent)

    def test_issue_work_in_pas_repositories_and_reads_pass(self):
        for command in self.PASSES:
            for agent, payload in shell_payloads(command, batch=False):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    if command.startswith("gh issue close"):
                        if "ctx_" in payload.get("tool_name", ""):
                            continue  # an `ask` form, refused in context-mode (#335)
                    self.assertAllowed(run_guard(agent, payload))

    def test_the_checkouts_own_repository_is_the_default_target(self):
        # gh posts without -R to the checkout's repository (or to an `upstream` remote, which gh
        # prefers), so the guard reads every GitHub remote of the working directory.
        pa = checkout(self)
        foreign = checkout(self, "https://github.com/vercel/next.js.git")
        fork = checkout(self, upstream="git@github.com:vercel/next.js.git")
        for command in ("gh issue comment 5 --body y", "gh pr comment 5 --body-file b",
                        "gh api -X POST 'repos/{owner}/{repo}/issues' -f title=x",
                        "gh api -X POST repos/:owner/:repo/issues/5/comments -f body=x"):
            with self.subTest(command=command):
                for agent, payload in shell_payloads(command, cwd=pa):
                    self.assertAllowed(run_guard(agent, payload))
                for root in (foreign, fork):
                    for agent, payload in shell_payloads(command, cwd=root):
                        result = run_guard(agent, payload)
                        self.assertDenied(result, "/dev-file-upstream", agent)
                        self.assertDenied(result, "vercel/next.js", agent)
        # The call's own working directory (Codex `workdir`), a `cd` in the command, or a PA URL
        # that gh does not post to (a field value or a flag's value) leaves gh's default in force.
        for agent, payload in (
            ("codex", {**claude("gh issue comment 5 --body hi", tool="exec_command"), "cwd": pa,
                       "tool_input": {"command": "gh issue comment 5 --body hi", "workdir": foreign}}),
            ("claude", {**claude(f"cd {foreign} && gh issue comment 5 --body hi"), "cwd": pa}),
            ("claude", {**claude("(cd /tmp && gh pr comment 5 --body hi)"), "cwd": pa}),
            ("claude", {**claude("gh api -X POST repos/{owner}/{repo}/issues -f title=x -f body=https://github.com/folotp/x"), "cwd": foreign}),
            ("claude", {**claude("gh issue comment 5 --body https://github.com/folotp/x"), "cwd": foreign}),
        ):
            with self.subTest(payload=payload["tool_input"]):
                self.assertDenied(run_guard(agent, payload), "/dev-file-upstream")
        self.assertAllowed(run_guard("codex", {**claude("gh issue comment 5 --body hi", tool="exec_command"), "cwd": foreign,
                                               "tool_input": {"command": "gh issue comment 5 --body hi", "workdir": pa}}))
        self.assertAllowed(run_guard("claude", {**claude("cd /tmp && gh issue comment 5 -R folotp/x --body hi"), "cwd": pa}))
        self.assertAllowed(run_guard("claude", {**claude("gh issue comment https://github.com/folotp/x/issues/5 --body hi"), "cwd": foreign}))
        # gh maps an SSH host alias to github.com and follows url.<base>.insteadOf; a remote that
        # could be an alias counts as one the guard cannot read. A non-GitHub path does not.
        alias = checkout(self, upstream="git@gh-alt:vercel/next.js.git")
        rewritten = checkout(self, upstream="gh:vercel/next.js")
        subprocess.run(["git", "-C", rewritten, "config", "url.https://github.com/.insteadOf", "gh:"], check=True,
                       env={"PATH": SYSTEM_PATH})
        other_host = checkout(self, deploy="root@homeassistant:/config")
        for root in (alias, rewritten):
            with self.subTest(root=root):
                self.assertDenied(run_guard("claude", {**claude("gh issue comment 5 --body hi"), "cwd": root}), "/dev-file-upstream")
        self.assertAllowed(run_guard("claude", {**claude("gh issue comment 5 --body hi"), "cwd": other_host}))
        # A remote that is neither GitHub nor host:path (another forge over HTTPS, a local path)
        # names no GitHub repository and leaves an ordinary comment allowed (Greptile, PR #366).
        mixed = checkout(self, gitlab="https://gitlab.com/x/y.git", mirror="/srv/mirror.git")
        for agent, payload in shell_payloads("gh issue comment 5 --body hi", cwd=mixed):
            with self.subTest(agent=agent, tool=payload.get("tool_name")):
                self.assertAllowed(run_guard(agent, payload))
        # Codex round 1 (PR #366): a GH_REPO assignment names the target of its own simple command
        # only; elsewhere in the request it may not apply, so the write must name its repository.
        # A masked field value before the endpoint keeps its place.
        for agent, payload, env in (
            ("claude", {**claude("gh issue comment 5 --body hello; GH_REPO=folotp/x true"), "cwd": foreign}, None),
            ("claude", {**claude("GH_REPO=folotp/pa-agent-kit gh issue view 1; gh issue comment 5 --body hi"), "cwd": pa},
             {"GH_REPO": "vercel/next.js"}),
            ("claude", {**claude("export GH_REPO=folotp/x && gh issue comment 5 --body hi"), "cwd": foreign}, None),
            ("claude", {**claude("gh api -f 'body=hello' 'repos/{owner}/{repo}/issues/5/comments'"), "cwd": foreign}, None),
            ("codex", {**claude("gh api -f \"body=hello\" repos/{owner}/{repo}/issues -f title=x", tool="exec_command"),
                       "cwd": foreign}, None),
        ):
            with self.subTest(payload=payload["tool_input"]):
                self.assertDenied(run_guard(agent, payload, env=env), "/dev-file-upstream")
        self.assertAllowed(run_guard("claude", {**claude("GH_REPO=folotp/x gh issue comment 5 --body hi"), "cwd": foreign}))
        self.assertAllowed(run_guard("claude", {**claude("GH_REPO='folotp/x' gh issue comment 5 --body 'hi'"), "cwd": foreign}))
        # A repository named on the command line wins over the checkout's remotes.
        for root in (foreign, fork):
            self.assertAllowed(run_guard("claude", {**claude("gh issue comment 5 -R folotp/x --body y"), "cwd": root}))
        # GH_REPO in the session's environment is gh's default too.
        self.assertDenied(run_guard("codex", {**claude("gh issue comment 5 --body y"), "cwd": pa},
                                    env={"GH_REPO": "vercel/next.js"}), "/dev-file-upstream")
        self.assertAllowed(run_guard("codex", {**claude("gh issue comment 5 --body y"), "cwd": pa},
                                     env={"GH_REPO": "folotp/ha-config"}))

    def test_an_inherited_gh_repo_may_name_its_host(self):
        # On 944780b (Codex): gh reads GH_REPO as [HOST/]OWNER/REPO.
        foreign = checkout(self, "https://github.com/vercel/next.js.git")
        payload = {**claude("gh issue comment 5 --body hi", tool="exec_command"), "cwd": foreign}
        self.assertAllowed(run_guard("codex", payload, env={"GH_REPO": "github.com/folotp/pa-agent-kit"}))
        self.assertDenied(run_guard("codex", payload, env={"GH_REPO": "github.com/vercel/next.js"}), "/dev-file-upstream")

    def test_prose_and_literal_writes_do_not_trip_the_new_rules(self):
        # On 944780b (Greptile): `cd` or `EDITOR=` inside a comment body is prose, and a request of
        # literal file writes that quotes the GraphQL forms runs no command.
        pa = checkout(self)
        literal = "cat > notes.md <<'END'\ngh api graphql -F query=@m.graphql\ngh api graphql -f query='mutation { addComment(input: {}) { clientMutationId } }'\nEND"
        for command in ("gh issue comment 5 --body 'Steps:\ncd /tmp\nRun the check.'",
                        "gh issue comment 5 --body 'set EDITOR=vim first'; git -c core.hooksPath=/dev/null log",
                        "gh issue comment 5 --body 'gh alias set hides a verb'",
                        literal, "cat > notes.md <<'END'\ngh alias set m 'pr merge'\nEND"):
            for agent, payload in shell_payloads(command, cwd=pa):
                # ctx_batch joins its commands and is read as written, with no prose mask (#212
                # masks shell text only), so prose there is judged as commands by every rule.
                if payload.get("tool_name", "").endswith("ctx_batch"):
                    continue
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    self.assertAllowed(run_guard(agent, payload))

    def test_a_batch_entry_is_no_literal_write(self):
        # On 4b4333d (Greptile): ctx_batch runs each entry on its own, so entries that read as one
        # literal heredoc once joined still run the call between them; no literal-write exemption
        # applies to a batch.
        commands = ["cat > notes.md <<'END'", "gh api graphql --input request.json", "END"]
        for agent in ("claude", "codex"):
            with self.subTest(agent=agent):
                result = run_guard(agent, context_mode(agent, "ctx_batch", {"commands": commands, "queries": ["q"]}))
                self.assertDenied(result, "GraphQL document from a file", agent)

    def test_the_endpoint_after_many_options_is_still_read(self):
        # Round 3 (f359596): 33 header pairs before the endpoint once exhausted a 64-word scan,
        # which left the endpoint unread and the default target unchecked.
        foreign = checkout(self, "https://github.com/vercel/next.js.git")
        command = "gh api " + "-H X-Test:a " * 33 + "'repos/{owner}/{repo}/issues/5/comments' -f body=hello"
        for agent, payload in shell_payloads(command, cwd=foreign):
            with self.subTest(agent=agent, tool=payload.get("tool_name")):
                self.assertDenied(run_guard(agent, payload), "/dev-file-upstream", agent)

    def test_a_default_repository_chosen_by_name_is_a_target(self):
        root = checkout(self)
        subprocess.run(["git", "-C", root, "config", "remote.origin.gh-resolved", "third/repository"], check=True,
                       env={"PATH": SYSTEM_PATH})
        for agent, payload in shell_payloads("gh issue comment 5 --body x", cwd=root):
            self.assertDenied(run_guard(agent, payload), "third/repository", agent)

    def test_many_default_target_writes_are_judged_in_time(self):
        # Codex round 2 (d7bb4f9): the checkout's default target is read once per request, so 100
        # default-target writes before an upstream one stay within the hook timeout.
        pa = checkout(self)
        command = "gh issue comment 5 --body hello; " * 100 + "gh issue comment 5 -R vercel/next.js --body hello"
        result = self.judged_in_time(lambda: run_guard("codex", {**claude(command, tool="exec_command"), "cwd": pa}))
        self.assertDenied(result, "/dev-file-upstream")

    def test_the_owner_is_the_one_the_core_uses(self):
        # One value for PA's account: the guard's comparison, and that of the upstream draft and triage.
        guard = re.search(r'^pa_owner=(\S+)', GUARD.read_text(), re.M).group(1)
        core = re.search(r'^PA = "([^"]+)"', (ROOT / "harness/lib/github_http.py").read_text(), re.M).group(1)
        self.assertEqual({guard, core}, {"folotp"})


# Issue #338: the REST forms of #338's table. Claude Code's rendered `deny` rule refuses each; Codex
# matches literal prefixes only, so the guard applies the policy's deny-row Claude patterns to
# Codex shell calls.
#
# They name the current checkout's repository: in another repository the cross-repository rule
# (#267) refuses the contents forms first. The tests run them in a checkout of it.
CODEX_REST_DENIES = [
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/main -f sha=abc",
    "gh api --method PATCH repos/folotp/pa-agent-kit/git/refs/heads/main -f sha=abc",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -F force=true -f sha=abc",
    "gh api -X DELETE repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "gh api --method DELETE repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "gh api -X PUT repos/folotp/pa-agent-kit/actions/secrets/TOKEN --input payload.json",
    "gh api -X DELETE repos/folotp/pa-agent-kit/actions/secrets/TOKEN",
    "gh api --method PUT repos/folotp/pa-agent-kit/actions/secrets/TOKEN --input payload.json",
    "gh api --method DELETE repos/folotp/pa-agent-kit/actions/secrets/TOKEN",
    "gh api -X POST repos/folotp/pa-agent-kit/actions/variables -f name=X -f value=1",
    "gh api --method POST repos/folotp/pa-agent-kit/actions/variables -f name=X -f value=1",
    "gh api -X PATCH repos/folotp/pa-agent-kit/actions/variables/TRIAGE_AUTONOMY -f value=on",
    "gh api --method PATCH repos/folotp/pa-agent-kit/actions/variables/X -f value=1",
    "gh api -X DELETE repos/folotp/pa-agent-kit/actions/variables/X",
    "gh api --method DELETE repos/folotp/pa-agent-kit/actions/variables/X",
]

CODEX_REST_PASSES = [
    "gh api repos/folotp/pa-agent-kit/git/refs/heads/main",
    "gh api repos/folotp/pa-agent-kit/actions/variables",
    "gh api repos/folotp/pa-agent-kit/actions/secrets",
    "gh api -X POST repos/folotp/pa-agent-kit/git/refs -f ref=refs/heads/feat -f sha=abc",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -f sha=abc",
]


# Issue #364: gh reads a method in any case and in every pflag spelling (`-XPATCH`, `-X patch`,
# `--method=DELETE`), sends POST when a field is given without one, and takes the force field
# from -F, -f, --field or --raw-field, attached or not, with any value but false. The policy's
# `claude` patterns name one spelling each, so the guard rewrites a gh api call into that
# spelling (upper-case `-X METHOD` right after `gh api`, `-F force=true`) and applies the pa and
# deny rows' patterns to the result, in every client and in context-mode.
SPELLING_DENIES = [
    "gh api --method PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -F force=true",
    "gh api -XPATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -F force=true",
    "gh api -X patch repos/folotp/pa-agent-kit/git/refs/heads/feat -F force=true",
    "gh api repos/folotp/pa-agent-kit/git/refs/heads/feat -X PATCH --field force=true",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -F force=1",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -f force=true -f sha=abc",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -Fforce=true",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat --raw-field=force=yes",
    "gh api --method=DELETE repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "gh api -X DELETE repos/folotp/pa-agent-kit/git%2Frefs%2fheads/feat",
    "gh api -X DELETE repos/folotp/pa-agent-kit/git/r%65fs/heads/feat",
    "gh api -X DELETE $'repos/folotp/pa-agent-kit/git/r\\145fs/heads/feat'",
    "gh api -X Delete repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "gh api --method=patch repos/folotp/pa-agent-kit/git/refs/heads/main -f sha=abc",
    "gh api -X delete repos/folotp/pa-agent-kit/actions/secrets/TOKEN",
    "gh api -XPUT repos/folotp/pa-agent-kit/actions/secrets/TOKEN --input payload.json",
    "gh api repos/folotp/pa-agent-kit/actions/variables -f name=X -f value=1",
    "gh api --method=patch repos/folotp/pa-agent-kit/actions/variables/X -f value=1",
    # /code-review high on the #364 change: pflag's `=` forms, -i clusters, --input bodies, and
    # the policy's own spelling where no rendered rule matches (`command gh`, a path, Antigravity).
    "gh api -X=PATCH repos/folotp/pa-agent-kit/git/refs/heads/main -f sha=x",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -F=force=true",
    "gh api -iXDELETE repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -iFforce=true",
    "gh api repos/folotp/pa-agent-kit/actions/variables --input=body.json",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat --input body.json",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -F 'force=true'",
    "command gh api -X DELETE repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "/opt/homebrew/bin/gh api -X DELETE repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "gh api -X DELETE repos/folotp/pa-agent-kit/git/refs/heads/feat",
    # The second /code-review high: quotes the shell removes, values of other options, tabs,
    # and quoted shell code.
    "\\gh api -X DELETE repos/folotp/pa-agent-kit/git/refs/heads/feat",
    '"gh" api -X delete repos/folotp/pa-agent-kit/git/refs/heads/feat',
    "gh 'api' -X delete repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "gh api -X delete repos/folotp/pa-agent-kit/git/refs/heads/feat -t -XGET",
    "gh api -X delete repos/folotp/pa-agent-kit/git/refs/heads/feat -f -X=GET",
    "gh api -X\tdelete repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -F\tforce=1",
    "bash -c 'gh api -X delete repos/folotp/pa-agent-kit/git/refs/heads/feat'",
    'x="$(gh api -X delete repos/folotp/pa-agent-kit/git/refs/heads/feat)"',
    # Greptile on d7bb4f9: a later call in the same quoted code does not lend its method.
    "bash -c 'gh api -X delete repos/folotp/pa-agent-kit/actions/variables/X; gh api -X GET repos/folotp/pa-agent-kit/actions/variables/X'",
    "eval 'gh api -X delete repos/folotp/pa-agent-kit/git/refs/heads/feat && gh api repos/folotp/pa-agent-kit/git/refs/heads/feat'",
    # Greptile, round 3: inner quotes keep their separators.
    """bash -c 'gh api -X patch -H "X-Test: a;b" repos/folotp/pa-agent-kit/git/refs/heads/feat -F force=true'""",
    # On 944780b (Greptile).
    "result=$(gh api repos/folotp/pa-agent-kit/actions/variables/X -X DELETE)",
    # Issue #416: Agent Merge, which hands the PR to Copilot, and the asynchronous merge.
    "gh api -XPUT agents/repos/folotp/pa-agent-kit/pulls/5/agent-merge -f 'allowed_actions[]=fix_ci'",
    "gh api -X PUT /agents/repos/folotp/pa-agent-kit/pulls/5/agent-merge --input body.json",
    "gh api agents/repos/folotp/pa-agent-kit/pulls/$PR/agent-merge --method=put -f 'allowed_actions[]=fix_ci'",
    "gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/merge-async",
]

SPELLING_PASSES = [
    "gh api -X get repos/folotp/pa-agent-kit/git/refs/heads/feat",
    "gh api -X patch repos/folotp/pa-agent-kit/git/refs/heads/feat -f sha=abc",
    "gh api -X PATCH repos/folotp/pa-agent-kit/git/refs/heads/feat -F force=false -f sha=abc",
    "gh api -X GET repos/folotp/pa-agent-kit/actions/variables -f per_page=5",
    "gh api repos/folotp/pa-agent-kit/actions/secrets",
    # Reading Agent Merge and turning it off (#416).
    "gh api agents/repos/folotp/pa-agent-kit/pulls/5/agent-merge",
    "gh api -X DELETE agents/repos/folotp/pa-agent-kit/pulls/5/agent-merge",
    # Turning auto-merge off, and the cloud proxy's other paths (#425).
    "gh api -X DELETE repos/folotp/pa-agent-kit/pulls/5/ccr/auto_merge",
    "gh api repos/folotp/pa-agent-kit/pulls/5/ccr/review_threads",
    "gh api -X POST repos/folotp/pa-agent-kit/pulls/5/ccr/convert_to_draft",
    "gh api -X POST repos/folotp/pa-agent-kit/pulls/5/ccr/comments/7/resolve",
    "gh api -X POST repos/folotp/pa-agent-kit/issues -f title=x --input body.json",
]

# Prose in a quoted body is one word for the #364 rewrite, not the call (/code-review high), and the
# Codex projection (#338) and context-mode's forms (#335) read the text without it (#365).
SPELLING_PROSE_PASSES = [
    "gh api -X POST repos/folotp/pa-agent-kit/issues/5/comments -f body='never run gh api -X DELETE repos/o/r/git/refs/heads/x'",
    "gh api repos/folotp/pa-agent-kit/issues/5/comments -f body='see repos/o/r/actions/variables here'",
]
SPELLING_CLIENTS = (("claude", "Bash"), ("antigravity", None))


# Issue #422: a write whose path hides, in an expansion, that it is a merge, and the near misses.
HIDDEN_MERGE_DENIES = [
    'gh api -X PUT "$PR_URL/merge"',
    'gh api -X PUT "$BASE/pulls/5/$ACTION"',
    'gh api -XPUT $PR_URL/merge-async -f sha=x',
    'gh api --method=put "agents/$PR/agent-merge" --input body.json',
    'gh api "$PR_URL/merge" -X PUT -f merge_method=squash',
    'gh api -X PUT "${PR_URL:?}/merge"',
    'gh api -X PUT "${PR_URL%/}/merge/"',
    'gh api -X PUT "$PR_URL//merge?x=y"',
    'gh api -X PUT "$PR_URL"/merge',
    'gh api -X PUT "$(cat pr url)/merge"',
    'gh api -X PUT $(cat pr url)/merge',
    'gh api -X PUT "`cat pr`/merge"',
    'gh api -X "$METHOD" "$PR_URL/merge"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls/$(gh pr view --json number --jq .number)/merge"',
    'gh api -X PUT "repos/$REPO/pulls/$PR/${ACTION}"',
    'gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/mer$X',
    'gh api -X POST repos/folotp/pa-agent-kit/pulls/5/$KIND -f body=x',
    # Found by the code review: around the call, after the path, before it, and inside a word.
    '(gh api -X PUT "$PR_URL/merge")',
    '(cd x && gh api -X PUT "$PR_URL/merge")',
    '(gh api -X PUT "repos/folotp/pa-agent-kit/pulls/5/$ACTION")',
    '(gh api -X PUT "$MERGE_URL")',
    'x=`gh api -X PUT $PR_URL/merge`',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls/5/$ACTION?merge_method=squash"',
    'gh api -X PUT "$MERGE_URL?merge_method=squash"',
    'gh api -X PUT "https://api.github.com/$P"',
    'gh api -X PUT "https://$API/$P"',
    'gh api -X PUT "$GITHUB_API_URL/repos/$P"',
    'gh api -X PUT "$GITHUB_API_URL/repos/folotp/pa-agent-kit/$P"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls/5$SUFFIX"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls$SUFFIX"',
    'gh api -X PUT "repos/$OWNER/pa-agent-kit/$REST"',
    'gh api -X PUT $FLAGS "$PR_URL/merge"',
    'gh api -X PUT "' + "$A" * 70 + '/merge"',
    'gh api -X PUT "$MERGE_URL" # merge now',
    'gh api -X PUT "$MERGE_URL" > logs/x',
    'gh api -X PUT "$MERGE_URL" 2>&1',
    'gh api -X PUT "repositories/$ID/pulls/5/$ACTION"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pull$S/5/merge"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pu$X"',
    'gh api -X PUT "repo$X"',
    'gh api -X PUT "HTTPS://api.github.com/$P"',
    # The last words are hidden, and may be a merge.
    'gh api -X PUT "$PR_URL/$ACTION"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls/$PR_AND_ACTION"',
    'gh api -X PUT "$MERGE_URL"',
    "bash -c 'gh api -X PUT \"$PR_URL/merge\"'",
    # Issue #425: the cloud proxy's own paths, whose name or any part before it is hidden.
    'gh api -X PUT "$PR_URL/ccr/auto_merge" -f merge_method=squash',
    'gh api -X POST "$PR_URL/ccr/ready_for_review"',
    'gh api -X POST "$CCR/ready_for_review"',
    'gh api -X POST "$CCR/auto_merge"',
    'gh api -X POST "$PR_URL/ccr/$ACTION"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/$PR/ccr/$ACTION"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/5/ccr/$ACTION"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls/5/ccr/auto_$X"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/5/ccr/ready$X"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/5/ccr/${X}_for_review"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/5/c$X"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/5/$X/$ACTION"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/5/$X/ready_for_review"',
    # Found by the code review: a name that shares its word or its whole tail with an expansion.
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/${X}auto_merge"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/${X}_for_review"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/$PR_AND_ACTION"',
    'gh api -X PATCH "repos/folotp/pa-agent-kit/pulls/5/ccr/$ACTION"',
    'gh api -X PATCH "repos/folotp/pa-agent-kit/pulls/${X}ready_for_review"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls/5/merge/$X"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls/5/ccr/auto_merge/$X"',
]
HIDDEN_MERGE_PASSES = [
    'gh api "$PR_URL/merge"',
    'gh api "$BASE/pulls/5/$KIND"',
    'gh api -X DELETE "agents/repos/folotp/pa-agent-kit/pulls/$PR/agent-merge"',
    'gh api -X POST repos/folotp/pa-agent-kit/pulls/$PR/comments -f body=x',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/$PR/comments/$ID/replies" -f body=x',
    'gh api -X PATCH "repos/folotp/pa-agent-kit/pulls/comments/$ID" -f body=x',
    'gh api -X PATCH "repos/folotp/pa-agent-kit/pulls/$PR" -f title=x',
    'gh api -X POST "repos/folotp/pa-agent-kit/issues/$N/comments" -f body="see $PR_URL/merge"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/issues/$N/labels" -f "labels[]=x"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/issues/5/labels" -f "labels[]=$X/merge"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls/$PR/update-branch"',
    'gh api -X PATCH "repos/folotp/pa-agent-kit/labels/merge$X" -f color=ff0000',
    # Words that no merge has there, in any place, and options in a variable.
    'gh api -X PUT repos/folotp/pa-agent-kit/pulls/$(cat n)/update-branch',
    'gh api -X PUT "repos/folotp/pa-agent-kit/issues/5/$KIND"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/branches/$A/$B"',
    'gh api -X PATCH "repos/folotp/pa-agent-kit/pulls/comments/$ID" -f body=x',
    'gh api -X PATCH "repos/folotp/pa-agent-kit/labels/$X/merge" -f color=ff0000',
    'gh api -X PUT $FLAGS repos/folotp/pa-agent-kit/issues/5/labels -f "labels[]=x"',
    # Issue #425: the cloud proxy's other paths, and turning auto-merge off.
    'gh api "repos/folotp/pa-agent-kit/pulls/$PR/ccr/review_threads"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/$PR/ccr/convert_to_draft"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/5/ccr/comments/$ID/resolve"',
    'gh api -X POST "repos/folotp/pa-agent-kit/pulls/$PR/ccr/comments/$ID/resolve"',
    'gh api -X DELETE "repos/folotp/pa-agent-kit/pulls/$PR/ccr/auto_merge"',
]
# Issue #425: the paths that the proxy of a Claude Code cloud session adds for auto-merge and ready for
# review, written out.
PROXY_MERGE_DENIES = [
    "gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/ccr/auto_merge -f merge_method=squash",
    "gh api -X POST repos/folotp/pa-agent-kit/pulls/5/ccr/ready_for_review",
    "gh api repos/folotp/pa-agent-kit/pulls/5/ccr/auto_merge -fmerge_method=squash",
    "gh api /repos/folotp/pa-agent-kit/pulls/$PR/ccr/ready_for_review/ --method=post",
    "gh api -X PUT repos/folotp/pa-agent-kit/pulls/5//ccr/./auto_merge",
    "gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/ccr/auto%5Fmerge",
]
# Issue #424: calls whose method is not written and may be in an expansion, or in what xargs adds.
HIDDEN_METHOD_DENIES = [
    'gh api $OPTS "$PR_URL/merge"',
    'gh api "$PR_URL/merge" $OPTS',
    "gh api repos/folotp/pa-agent-kit/pulls/$N/merge $OPTS",
    "gh api $OPTS repos/folotp/pa-agent-kit/pulls/5/merge-async",
    "gh api $OPTS repos/folotp/pa-agent-kit/pulls/5/ccr/auto_merge",
    "gh api $OPTS repos/folotp/pa-agent-kit/pulls/5/$KIND",
    'gh api $A $B "repos/folotp/pa-agent-kit/pulls/$N/merge"',
    'gh api --paginate $OPTS --jq ". as $x" "https://api.github.com/repos/$REPO/pulls/$N/merge?x=y"',
    'gh api $OPTS "repos/folotp/pa-agent-kit/pulls/$N/x/../merge"',
    # Other expansions, and the name of an option.
    'gh api "${OPTS[@]}" "$PR_URL/merge"',
    'gh api "$PR_URL/merge" "$@"',
    'gh api "$PR_URL/merge" ${METHOD:+-X $METHOD}',
    'gh api $(cat a b) "$PR_URL/merge"',
    'gh api "$PR_URL/merge" `cat opts`',
    'gh api "$PR_URL/merge" -$OPTS',
    'gh api "$PR_URL/merge" --$OPTION PUT',
    'gh api "$PR_URL/merge" -i$OPTS',
    # Around the call, and after a redirection.
    'gh api "$PR_URL/merge" > out.json $OPTS',
    '(cd x && gh api $OPTS "$PR_URL/merge")',
    "[ $(gh api $OPTS $PR_URL/merge) = x ]",
    "bash -c 'gh api $OPTS \"$PR_URL/merge\"'",
    'x="$(gh api $OPTS "$PR_URL/merge")"',
    # xargs adds the options, or the method.
    'echo "-X PUT" | xargs gh api repos/folotp/pa-agent-kit/pulls/$N/merge',
    "echo -XPUT | xargs -I{} gh api {} repos/folotp/pa-agent-kit/pulls/$N/merge",
]
# A method that is written, or that xargs adds after -X, where the merge stands behind a variable of options or is
# filled in by xargs.
FILLED_MERGE_DENIES = [
    "gh api -X POST $FLAGS repos/folotp/pa-agent-kit/pulls/5/ccr/ready_for_review",
    "gh api -X PUT $A $B repos/folotp/pa-agent-kit/pulls/5/merge-async",
    'echo "$PR_URL/merge" | xargs gh api -X PUT',
    'echo "$PR_URL" | xargs -I{} gh api -X PUT "{}/merge"',
    "cat paths | xargs -n1 -P 4 gh api --method put",
    "echo PUT | xargs gh api repos/folotp/pa-agent-kit/pulls/$N/merge -X",
    "echo merge | xargs -I{} gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{}",
    "echo merge | xargs -I@ gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/@",
    "echo merge | xargs -n 1 -I KIND gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/KIND",
    "echo merge | xargs -0I% gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/%",
    "echo merge | xargs -J @ gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/@",
    "echo merge | xargs -i gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{}",
    "echo merge | xargs --replace=R gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/R",
    "echo merge | xargs -d '\\n' -I{} gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{}",
    "echo merge | xargs -I{} sh -c 'gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{}'",
    'x="$(echo merge | xargs -I{} gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{})"',
    "parallel gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{1} ::: merge",
]
# Rarer spellings of both, which a review of the fix found. Every client reads them through the code that the lists
# above run in each, so one client's shell tool is enough here.
RARE_HIDDEN_DENIES = [
    'gh api ${OPTS[@]+"${OPTS[@]}"} "$PR_URL/merge"',
    'gh api "$PR_URL/merge" ${OPTS[@]+"${OPTS[@]}"}',
    '(echo -XPUT | xargs gh api "$PR_URL/merge")',
    'echo -XPUT | xargs gh api "$PR_URL/merge" # note',
    '(echo -XPUT | xargs gh api "$PR_URL/merge") > log',
    'x=$(echo -XPUT | xargs gh api $PR_URL/merge)',
    'x=`echo -XPUT | xargs gh api $PR_URL/merge`',
    '(cat paths | xargs gh api -X PUT)',
    'cat paths | xargs gh api -X PUT # note',
    'gh api --$OPTION PUT "$PR_URL/merge"',
    'gh api $FLAG PUT "$PR_URL/merge"',
    'gh api $FLAG PUT repos/folotp/pa-agent-kit/pulls/$N/merge',
    'gh api -X PUT $FLAG json repos/folotp/pa-agent-kit/pulls/$N/merge',
    'echo -XPUT | parallel gh api "$PR_URL/merge"',
    'parallel gh api "$PR_URL/merge" ::: -XPUT',
    'echo -XPUT | xargs -I R gh api R "$PR_URL/merge"',
    'echo merge | xargs -I P gh api -X PUT repos/folotp/pa-agent-kit/pulls/$PR/P',
    'parallel gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{/.} ::: merge.x',
    'parallel gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{2.} ::: a ::: merge.x',
    'parallel gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{10} ::: merge',
    'parallel -j 4 --bar gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{} ::: merge',
    'parallel -j4 --jobs 4 -I@ gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/@ ::: merge',
    'echo merge | xargs -ainput.txt -I@ gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/@',
    'echo merge | xargs --re=@ gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/@',
    'echo merge | xargs --arg-file input.txt -I@ gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/@',
    "echo merge | xargs -E '' -I@ gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/@",
    'echo merge | xargs -rtI@ gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/@',
    'echo merge | xargs -I^ gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/^',
    r"echo merge | xargs -I'\' gh api -X PUT 'repos/folotp/pa-agent-kit/pulls/5/\'",
    "echo merge | xargs -I'[x]' gh api -X PUT 'repos/folotp/pa-agent-kit/pulls/5/[x]'",
    'printf x | xargs -0 env -i PATH="$PATH" gh api "$PR_URL/merge"',
    'parallel gh api -X PUT ::: "$PR_URL/merge"',
    "parallel 'gh api -X PUT repos/folotp/pa-agent-kit/pulls/5/{}' ::: merge",
    '''parallel 'gh api -X PUT' ::: "$PR_URL/merge"''',
    """parallel ::: 'gh api -X PUT "$PR_URL/merge"' 'echo x'""",
    'gh api $(echo "a b" c) "$PR_URL/merge"',
]
# Writes that pass when only the filled-in text, or only the likeliest endpoint, is judged, as a first version of the
# fix for #424 did: a placeholder that is a word of the command itself, an endpoint beside an expansion
# that may take the word after it as the value of an option, and the inputs of parallel after an endpoint.
MISREAD_WRITE_DENIES = [
    'echo gh | xargs -Igh gh api -XPUT "$PR_URL/merge"',
    'echo api | xargs -I api gh api -XPUT "$PR_URL/merge"',
    'echo gh | xargs -Igh gh api -XPUT repos/folotp/pa-agent-kit/pulls/5/merge',
    'echo g | xargs -Ig gh api -XPUT "$PR_URL/merge"',
    'echo a | xargs -I a gh api -XPUT "$PR_URL/merge"',
    'echo PUT | xargs -I T gh api -X PUT "$PR_URL/merge"',
    'gh api -X DELETE "$URL" $FLAG Accept:application/vnd.github+json',
    'gh api -X PUT "$URL" $FLAG json',
    'gh api -X POST "$URL" $FLAG json -f a=b',
    "parallel 'gh api $(cat n) -X DELETE' ::: merge",
    "parallel 'gh api -X PUT $(cat n)' ::: merge",
    'gh api -X DELETE "$URL" --$OPTION Accept:x',
    "gh api -X PUT $FLAG json repos/$REPO/contents/a.md -f message=x",
]
HIDDEN_METHOD_PASSES = [
    # A written GET, and a path that shows no merge.
    'gh api -X GET $FLAGS "$PR_URL/merge"',
    'gh api --method GET "$PR_URL/merge" $FLAGS',
    "gh api $FLAGS repos/folotp/pa-agent-kit/pulls",
    'gh api "repos/folotp/pa-agent-kit/pulls/$N" $FLAGS',
    'gh api $FLAGS "repos/folotp/pa-agent-kit/pulls/$N/files?per_page=100"',
    'gh api "repos/$REPO/pulls" $FLAGS',
    'gh api "$URL" $FLAGS',
    "gh api $FLAGS repos/cli/cli/issues",
    'gh api "$@"',
    # An expansion that is no argument of gh: the value of an option, a redirection, a comment, a word of
    # another command.
    'gh api "$PR_URL/merge" --jq "$FILTER"',
    'gh api "$PR_URL/merge" --jq \'. as $m | {a: $m.b, c: "$x"}\'',
    'gh api "$PR_URL/merge" -q$FILTER --cache $TIME -H "$HEADER"',
    'gh api "$PR_URL/merge" > $OUT 2> $ERRORS',
    'gh api "$PR_URL/merge" >> "$TMP/log" 2>&1',
    'gh api "$PR_URL/merge" # see $OPTS',
    'gh api $(cat a $b)/merge',
    "if [ $(gh api $PR_URL/merge --jq .n) -gt $MAX ]; then echo x; fi",
    "n=$(gh api $PR_URL/merge) m=$X",
    "echo `gh api $PR_URL/merge` $X",
    # xargs: reads, and writes to other endpoints.
    "cat paths | xargs gh api --paginate",
    "cat numbers | xargs -I{} gh api repos/folotp/pa-agent-kit/pulls/{}/merge",
    "cat numbers | xargs -I{} gh api -X POST repos/folotp/pa-agent-kit/issues/{}/comments -f body=x",
    "cat numbers | xargs -I@ gh api -X PATCH repos/folotp/pa-agent-kit/pulls/@ -f title=x",
    "cat numbers | xargs -I N gh api -X PUT repos/folotp/pa-agent-kit/pulls/N/update-branch",
    "cat labels | xargs gh api -X POST repos/folotp/pa-agent-kit/issues/5/labels -f",
    "parallel gh api 'repos/{owner}/{repo}/pulls/{}' ::: 1 2",
    "gh api -X POST repos/folotp/pa-agent-kit/issues/5/comments -f title=a/xargs -f body=x",
]
RARE_HIDDEN_PASSES = [
    # One word is surely the endpoint, so the expansions hold options.
    'gh api -X PUT $A $B --silent repos/folotp/pa-agent-kit/issues/5/labels -f "labels[]=x"',
    "gh api -X POST repos/folotp/pa-agent-kit/issues/5/comments $A $B -f body=x",
    "cat numbers | xargs -I gh gh api repos/folotp/pa-agent-kit/pulls",
    'gh api ${OPTS[@]+"${OPTS[@]}"} repos/folotp/pa-agent-kit/pulls',
    'gh api $FLAG json repos/folotp/pa-agent-kit/pulls/$N/files',
    'gh api -X PUT $FLAG json repos/folotp/pa-agent-kit/issues/5/labels -f "labels[]=x"',
    '''gh api --jq '.a)' "$PR_URL/merge"''',
    """gh api --jq '.[] | select(.a | test("x(y"))' "$PR_URL/merge" > $OUT""",
    '(cat numbers | xargs -I{} gh api repos/folotp/pa-agent-kit/pulls/{}/merge)',
    'parallel gh api "repos/folotp/pa-agent-kit/pulls/{}/merge" ::: 1 2 3',
    "parallel -j4 'gh api repos/folotp/pa-agent-kit/pulls/{}/files' ::: 1 2 3",
    'parallel gh api -X POST repos/folotp/pa-agent-kit/issues/{}/comments -f body=x ::: 1 2',
    'cat numbers | parallel gh api repos/folotp/pa-agent-kit/pulls/{} --jq .title',
    'cat numbers | xargs -n1 env GH_PAGER= gh api --paginate',
    'cat numbers | xargs -I R gh api "repos/folotp/pa-agent-kit/pulls/R/files"',
    'n=$(gh api "$PR_URL/merge" --jq "$(cat a b)") m=$X',
    'if gh api "$PR_URL/merge" --silent; then echo $X; fi',
]


class HiddenMergeTest(GuardAssertions):
    """Issue #422: a gh api write that may merge a PR is refused when an expansion hides its path."""

    def test_a_write_that_may_be_a_merge_is_refused_in_every_client(self):
        root = checkout(self)
        for command in HIDDEN_MERGE_DENIES:
            self.assertDeniedEverywhere(command, "PA merges", cwd=root)

    def test_the_cloud_proxys_merge_paths_are_refused_in_every_client(self):
        root = checkout(self)
        for command in PROXY_MERGE_DENIES:
            self.assertDeniedEverywhere(command, "PA merges PRs and marks them ready", cwd=root)

    def test_a_merge_whose_method_may_be_hidden_is_refused_in_every_client(self):
        root = checkout(self)
        for command in HIDDEN_METHOD_DENIES:
            self.assertDeniedEverywhere(command, "PA merges PRs, and this gh api call may be a merge", "-X GET", cwd=root)

    def test_a_merge_behind_options_or_filled_in_by_xargs_is_refused_in_every_client(self):
        root = checkout(self)
        for command in FILLED_MERGE_DENIES:
            self.assertDeniedEverywhere(command, "PA merges", cwd=root)

    def test_the_rarer_spellings_of_a_hidden_merge_are_refused(self):
        root = checkout(self)
        for command in RARE_HIDDEN_DENIES:
            self.assertDeniedEverywhere(command, "PA merges", tools="Bash", cwd=root)

    def test_a_placeholder_or_an_option_value_does_not_hide_a_write(self):
        root = checkout(self)
        for command in MISREAD_WRITE_DENIES:
            self.assertDeniedEverywhere(command, cwd=root)

    def test_options_in_a_variable_and_xargs_pass_where_nothing_shows_a_merge(self):
        root = checkout(self)
        for command in HIDDEN_METHOD_PASSES:
            self.assertAllowedEverywhere(command, cwd=root)
        for command in RARE_HIDDEN_PASSES:
            with self.subTest(command=command):
                self.assertAllowed(run_guard("claude", {**claude(command), "cwd": root}))

    def test_long_bodies_beside_brackets_and_placeholders_are_judged_in_time(self):
        """Counting brackets and filling placeholders stay linear in Bash 3.2, where a `${word//…}` is not."""
        root = checkout(self)
        write = "gh api -X POST repos/folotp/pa-agent-kit/issues/5/comments "
        for name, command in {
            "words of an open substitution": write + "-f a=$(echo " + ("'" + "()" * 20 + "' ") * 400 + ")",
            "a body full of brackets": write + "-f body='" + "text (see x) " * 7000 + "'",
            "a body full of placeholders": "cat n | xargs -I{} " + write + "-f body='" + "see:{},x:" * 2000 + "'",
            "many calls of xargs": "cat n | xargs -I{} gh api repos/folotp/pa-agent-kit/pulls/{}/comments; " * 100,
        }.items():
            with self.subTest(name):
                self.assertAllowed(self.judged_in_time(lambda: run_guard("claude", {**claude(command), "cwd": root})))

    def test_a_read_and_a_write_to_another_endpoint_pass(self):
        root = checkout(self)
        for command in HIDDEN_MERGE_PASSES:
            self.assertAllowedEverywhere(command, cwd=root)


# Issue #423: writes of files, branches and PRs whose repository gh takes from GH_REPO, as the part
# of the command after the assignment. None of them names a repository.
GH_REPO_WRITES = [
    "gh pr create --draft --title x --body y",
    "gh pr edit 5 --add-label x",
    "gh pr edit 5 --body https://github.com/folotp/pa-agent-kit/pull/5",
    "gh stack link 4 5",
    "gh stack unstack 7",
    "gh api -X POST 'repos/{owner}/{repo}/pulls' -f title=x",
    "gh api repos/:owner/:repo/pulls -ftitle=x",
    "gh api -X PUT 'repos/folotp/{repo}/contents/a.md' -f message=x",
    "gh api -X DELETE 'repos/{owner}/{repo}/contents/a.md' -f message=x",
]
# The same assignment beside a write that names this checkout's repository, an issue write (issues
# pass in every repository of PA's), and reads.
GH_REPO_PASSES = [
    "gh pr create -R folotp/pa-agent-kit --draft --title x --body y",
    "gh pr edit https://github.com/folotp/pa-agent-kit/pull/5 --add-label x",
    "gh api -X POST repos/folotp/pa-agent-kit/pulls -f title=x",
    "gh issue comment 5 --body 'then gh pr create --draft'",
    "gh issue comment 5 --body \"at $(git rev-parse HEAD)\"",
    "gh api -X POST 'repos/{owner}/{repo}/issues' -f title=x",
    "gh pr view 5",
    "gh pr comment 5 --body y",
    "gh stack view",
    "gh api 'repos/{owner}/{repo}/pulls'",
    "gh api -X GET 'repos/{owner}/{repo}/pulls' -f state=open",
    "git push origin HEAD:refs/heads/x",
]


class GhRepoTest(GuardAssertions):
    """Issue #423: GH_REPO names the repository of a contents write as -R does (#267)."""

    REFUSAL = "only in this checkout's repository"

    def test_an_assignment_before_the_write_is_its_target(self):
        root = checkout(self)
        for command in GH_REPO_WRITES:
            self.assertDeniedEverywhere(f"GH_REPO=folotp/ha-config {command}", f"{self.REFUSAL}, not in folotp/ha-config", cwd=root)
            self.assertAllowedEverywhere(f"GH_REPO=folotp/pa-agent-kit {command}", cwd=root)
        for prefix in ("GH_REPO=github.com/folotp/ha-config", "GH_REPO='FoloTP/HA-config'", "env GH_REPO=folotp/ha-config",
                       "X=1 GH_REPO=folotp/ha-config", "GH_REPO=folotp/pa-agent-kit env GH_REPO=folotp/ha-config",
                       "GH_REPO=folotp/pa-agent-kit env GH_REPO=$REPO",
                       "GH_REPO=folotp/ha-config harness/gh-token.sh claude --",
                       # The script's own --repo limits its token and leaves gh's target alone.
                       "GH_REPO=folotp/ha-config harness/gh-token.sh claude --repo folotp/pa-agent-kit --"):
            self.assertDeniedEverywhere(f"{prefix} {GH_REPO_WRITES[0]}", self.REFUSAL, cwd=root)
        self.assertAllowedEverywhere(f"GH_REPO=GitHub.com/FoloTP/PA-agent-kit {GH_REPO_WRITES[0]}", cwd=root)
        self.assertDeniedEverywhere(f"GH_REPO=vercel/next.js {GH_REPO_WRITES[0]}", "/dev-file-upstream", cwd=root)

    def test_text_and_literal_names_are_read_as_gh_reads_them(self):
        root = checkout(self)
        for command in (
            # An issue path in a field makes a file write no comment.
            "GH_REPO=folotp/ha-config gh api -X PUT 'repos/{owner}/{repo}/contents/a.md' -f message='see repos/folotp/ha-config/issues/5'",
            # A name written out beside a placeholder is the target, with or without GH_REPO.
            "GH_REPO=folotp/pa-agent-kit gh api -X DELETE 'repos/{owner}/ha-config/contents/a.md' -f message=x",
            "gh api -X PUT 'repos/{owner}/ha-config/contents/a.md' -f message=x",
        ):
            self.assertDeniedEverywhere(command, f"{self.REFUSAL}, not in folotp/ha-config", cwd=root)
        for command in ("GH_REPO=folotp/ha-config gh api -X PUT 'repos/{owner}/pa-agent-kit/contents/a.md' -f message=x",
                        "GH_REPO=folotp/pa-agent-kit gh pr create --draft --title x --body 'GH_REPO=folotp/ha-config was ignored'"):
            self.assertAllowedEverywhere(command, cwd=root)

    def test_an_assignment_elsewhere_makes_the_write_name_its_repository(self):
        root = checkout(self)
        for command in GH_REPO_WRITES:
            self.assertDeniedEverywhere(f"export GH_REPO=folotp/ha-config; {command}", self.REFUSAL, "name the repository with -R", cwd=root)
        for command in (f"{GH_REPO_WRITES[0]} && GH_REPO=folotp/ha-config gh issue list",
                        f"GH_REPO=$REPO {GH_REPO_WRITES[0]}",
                        f"bash -c 'export GH_REPO=folotp/ha-config; {GH_REPO_WRITES[0]}'",
                        f"env -u X GH_REPO=folotp/ha-config {GH_REPO_WRITES[0]}"):
            self.assertDeniedEverywhere(command, self.REFUSAL, cwd=root)
        for command in GH_REPO_PASSES[:3]:
            self.assertAllowedEverywhere(f"export GH_REPO=folotp/ha-config; {command}", cwd=root)
        # The write's own assignment wins over one elsewhere.
        self.assertAllowedEverywhere(f"GH_REPO=folotp/ha-config gh issue list; GH_REPO=folotp/pa-agent-kit {GH_REPO_WRITES[0]}", cwd=root)

    def test_the_environment_is_the_target_of_a_write_that_names_none(self):
        root = checkout(self)
        for command in GH_REPO_WRITES:
            self.assertDeniedEverywhere(command, f"{self.REFUSAL}, not in folotp/ha-config", cwd=root,
                                        env={"GH_REPO": "github.com/folotp/ha-config"})
            self.assertAllowedEverywhere(command, cwd=root, env={"GH_REPO": "github.com/folotp/pa-agent-kit"})
        self.assertAllowedEverywhere(f"GH_REPO=folotp/pa-agent-kit {GH_REPO_WRITES[0]}", cwd=root, env={"GH_REPO": "folotp/ha-config"})

    def test_a_write_that_names_its_repository_an_issue_and_a_read_pass(self):
        root = checkout(self)
        for command in GH_REPO_PASSES:
            # ctx_batch is judged as written, so prose there reads as commands (as for #212).
            batch = "then gh pr create" not in command
            self.assertAllowedEverywhere(f"GH_REPO=folotp/ha-config {command}", batch=batch, cwd=root)
            if batch:
                self.assertAllowedEverywhere(command, cwd=root, env={"GH_REPO": "folotp/ha-config"})

    def test_many_writes_are_judged_in_time(self):
        root = checkout(self)
        writes = f"GH_REPO=folotp/pa-agent-kit {GH_REPO_WRITES[0]}; " * 200
        for agent, payload in (("claude", claude(writes)), ("codex", claude(writes, tool="exec_command"))):
            with self.subTest(agent=agent):
                self.assertAllowed(self.judged_in_time(lambda: run_guard(agent, {**payload, "cwd": root})))

    def test_a_file_that_quotes_the_forms_passes(self):
        text = f"cat > notes.md <<'END'\nexport GH_REPO=folotp/ha-config\n{GH_REPO_WRITES[0]}\nEND"
        self.assertAllowedEverywhere(text, batch=False, cwd=checkout(self))


# Issue #427: writes through gh and git push whose repository the shell or xargs fills in.
HIDDEN_REPO_DENIES = [
    # Contents, which are written only in the checkout's repository (#267).
    "gh pr create -R $REPO --draft --title x --body y",
    'gh pr create -R "$OWNER/pa-agent-kit" --draft --title x --body y',
    'gh pr create --repo="folotp/${NAME}" --draft --title x --body y',
    "gh pr create -R folotp/pa-agent-kit$SUFFIX --draft --title x --body y",
    'gh pr create -R "$(gh repo view --json nameWithOwner --jq .nameWithOwner)" --draft --title x --body y',
    "gh pr create -R `cat repo` --draft --title x --body y",
    "gh pr create -dR$REPO --title x --body y",
    "gh --repo $REPO pr create --draft --title x --body y",
    "gh pr edit https://github.com/$REPO/pull/5 --add-label x",
    "gh stack link -R $REPO 4 5",
    "for r in folotp/test-repo folotp/ha-config; do gh pr edit 5 -R $r --add-label x; done",
    "gh api -X PUT repos/$REPO/contents/a.md -f message=x",
    'gh api -X PUT "repos/folotp/$NAME/contents/a.md" -f message=x',
    "gh api -X DELETE https://api.github.com/repos/$REPO/contents/a.md -f message=x",
    'gh api "$URL" -f title=x',
    'gh api -X PATCH "$URL" -f state=closed',
    'gh api -X POST "$URL" -f ref=refs/tags/v1.0.0 -f sha=a',
    'gh api --method "$METHOD" "repos/$REPO/pulls"',
    'gh api -X PATCH "repositories/$ID/pulls/5" -f title=x',
    "git push https://github.com/$REPO HEAD:refs/heads/x",
    'git push "https://x:$TOKEN@github.com/folotp/$NAME.git" HEAD:refs/heads/x',
    "git push git@github.com:$REPO.git HEAD:refs/heads/x",
    "git push -u $REMOTE HEAD:refs/heads/x",
    'git push "$(cat remote)" HEAD:refs/heads/x',
    "git push --repo=$REPO",
    "harness/gh-token.sh claude --repo $REPO -- git push origin HEAD:refs/heads/x",
    # Issues, which are written only in PA's repositories (#340).
    "gh issue comment 5 -R $REPO --body x",
    "gh issue create --repo $REPO --title x --body y",
    "gh pr comment 5 -R $REPO --body x",
    'gh api "repos/$REPO/issues/5/comments" -f body=x',
    # xargs fills in the repository, or adds the path.
    "cat repos | xargs -I{} gh pr create -R {} --draft --title x --body y",
    "cat repos | xargs -I% gh api -X PUT repos/%/contents/a.md -f message=x",
    "cat paths | xargs gh api -X POST -f a=b",
    "cat repos | xargs -I@ gh pr create -R @ --draft --title x --body y",
    "cat repos | xargs -I@ gh api -X PUT repos/@/contents/a.md -f message=x",
    "cat repos | xargs gh pr create --draft --title x --body y -R",
    'cat urls | xargs -I{} gh api -X PUT "{}/contents/a.md"',
    "bash -c 'gh pr create -R $REPO --draft --title x --body y'",
    "bash -c 'gh api -X PUT repos/$REPO/contents/a.md -f message=x'",
]
# What stays readable: the repository is written out, or the call writes in none, or it only reads.
HIDDEN_REPO_PASSES = [
    "gh pr create -R folotp/pa-agent-kit --draft --title \"$TITLE\" --head $BRANCH --body-file $FILE",
    'gh pr edit "$PR" --add-label x',
    "gh pr edit https://github.com/folotp/pa-agent-kit/pull/$PR --add-label x",
    'gh pr comment $PR --body "see https://github.com/$REPO/pull/5"',
    'gh issue comment "$N" -R folotp/test-repo --body "use -R $REPO"',
    "for n in 1 2; do gh issue edit $n -R folotp/test-repo --add-label x; done",
    'gh api "repos/folotp/pa-agent-kit/pulls/$PR/comments" -f body="$BODY"',
    "gh api -X POST 'repos/{owner}/{repo}/issues' -f title=x",
    'gh api -X POST "repos/folotp/test-repo/issues/$N/comments" -f body=x',
    'gh api -X PUT "user/starred/$REPO"',
    'gh pr view 5 -R $REPO',
    "gh pr list -R $REPO",
    "gh pr ls -R $REPO",
    "gh issue list -R $REPO",
    'gh api "repos/$REPO/pulls"',
    'gh api -X GET "repos/$REPO/pulls" -f state=open',
    "cat paths | xargs gh api",
    "git push origin HEAD:refs/heads/$BRANCH",
    'git push -u origin "$BRANCH"',
    'git push -o "$OPTION" origin HEAD:refs/heads/x',
    'git push "https://x:$TOKEN@github.com/folotp/pa-agent-kit.git" HEAD:refs/heads/x',
    'git push "$TMP/remote.git" HEAD:refs/heads/x',
    "git clone https://github.com/$REPO",
    # Found by the code review: another verb, a revision, the end of a substitution, a read inside one.
    'git stash push "$FILE"',
    'git stash push -m "$MESSAGE"',
    "git push origin HEAD@{1}:refs/heads/x",
    "url=`gh pr create --draft --title x --body y -R folotp/pa-agent-kit`",
    'gh issue comment 5 -R folotp/pa-agent-kit --body "$(gh issue view 3 -R $REPO --json body --jq .body)"',
    'gh api -X PUT "repos/folotp/pa-agent-kit/pulls/$PR/reviews/$ID" -f body=x',
    "gh api -X POST repos%2Ffolotp%2Fpa-agent-kit%2Fissues -f title=x",
    "grep -rn mergeBranch docs/graphql.md",
]
# Contents writes in another repository of PA's that the lists of verbs and endpoints lacked, and other
# spellings of a method, a field or -R.
UNLISTED_CONTENTS_DENIES = [
    "gh pr new -R folotp/test-repo --title x --body y",
    "gh pr update-branch 5 -R folotp/test-repo",
    "gh pr revert 5 -R folotp/test-repo",
    "gh pr create -dR folotp/test-repo --title x --body y",
    "gh pr review 5 -aR folotp/test-repo",
    "gh api -X POST repos/folotp/test-repo/merges -f base=x -f head=y",
    "gh api repos/folotp/test-repo/merge-upstream -f branch=x",
    "gh api repos/folotp/test-repo/git/commits -f message=x -f tree=y",
    "gh api -iXPUT repos/folotp/test-repo/pulls/5/update-branch",
    "gh api repos/folotp/test-repo/pulls -iftitle=x",
    'gh api -X "$METHOD" repos/folotp/test-repo/pulls/5/update-branch',
]
UNLISTED_CONTENTS_PASSES = [
    "gh pr update-branch 5",
    "gh pr update-branch 5 -R folotp/pa-agent-kit",
    "gh api -X POST repos/folotp/pa-agent-kit/merges -f base=x -f head=y",
    "gh api -iXPUT repos/folotp/pa-agent-kit/pulls/5/update-branch",
    "gh api -i repos/folotp/test-repo/git/commits/abc",
    "gh api -X POST repos/folotp/test-repo/issues -f title=x",
]


class HiddenRepoTest(GuardAssertions):
    """Issue #427: a write whose repository the guard cannot read is refused, and gh's own ways to name
    another repository count."""

    HIDDEN = "write OWNER/NAME out"
    REFUSAL = "only in this checkout's repository"

    def test_a_write_whose_repository_is_hidden_is_refused_in_every_client(self):
        root = checkout(self)
        for command in HIDDEN_REPO_DENIES:
            self.assertDeniedEverywhere(command, self.HIDDEN, cwd=root)

    def test_a_write_with_a_readable_repository_and_a_read_pass(self):
        root = checkout(self)
        for command in HIDDEN_REPO_PASSES:
            # ctx_batch is judged as written, so prose there reads as commands (as for #212).
            self.assertAllowedEverywhere(command, batch="--body \"" not in command, cwd=root)

    def test_every_contents_verb_endpoint_and_spelling_counts(self):
        root = checkout(self)
        for command in UNLISTED_CONTENTS_DENIES:
            self.assertDeniedEverywhere(command, f"{self.REFUSAL}, not in folotp/test-repo", cwd=root)
        for command in UNLISTED_CONTENTS_PASSES:
            self.assertAllowedEverywhere(command, cwd=root)

    def test_gh_repo_set_without_an_assignment_makes_the_write_name_its_repository(self):
        root = checkout(self)
        for setting in ("for GH_REPO in folotp/test-repo; do export GH_REPO", "read -r GH_REPO < f; export GH_REPO",
                        "printf -v GH_REPO %s folotp/test-repo", "export GH_REPO+=x", "gh repo set-default folotp/test-repo"):
            end = "; done" if setting.startswith("for") else ""
            self.assertDeniedEverywhere(f"{setting}; {GH_REPO_WRITES[0]}{end}", self.REFUSAL, "name the repository with -R", cwd=root)
            self.assertAllowedEverywhere(f"{setting}; {GH_REPO_PASSES[0]}{end}", cwd=root)
        for command in ("gh repo set-default --view", "unset GH_REPO", 'echo "$GH_REPO"', "grep -n GH_REPO notes.md"):
            self.assertAllowedEverywhere(f"{command}; {GH_REPO_WRITES[0]}", cwd=root)

    def test_the_stored_default_of_gh_is_the_target_of_a_write_that_names_none(self):
        def git(root, *arguments):
            subprocess.run(["git", "-C", root, *arguments], check=True, capture_output=True)

        chosen = checkout(self)
        git(chosen, "config", "remote.origin.gh-resolved", "folotp/test-repo")
        upstream = checkout(self, upstream="https://github.com/folotp/test-repo.git")
        for root in (chosen, upstream):
            for command in GH_REPO_WRITES:
                if "folotp/{repo}" not in command:
                    self.assertDeniedEverywhere(command, f"{self.REFUSAL}, not in folotp/test-repo", cwd=root)
            self.assertAllowedEverywhere(GH_REPO_PASSES[0], cwd=root)
            self.assertAllowedEverywhere("gh issue comment 5 --body x", cwd=root)
        # The chosen remote wins over `upstream`, and a remote of another name is no default.
        git(upstream, "config", "remote.origin.gh-resolved", "base")
        self.assertAllowedEverywhere(GH_REPO_WRITES[0], cwd=upstream)
        other = checkout(self, backup="https://github.com/folotp/test-repo.git")
        self.assertAllowedEverywhere(GH_REPO_WRITES[0], cwd=other)

    def test_a_graphql_commit_names_this_checkouts_repository(self):
        root = checkout(self)
        commit = "gh api graphql -f query='mutation {\n  createCommitOnBranch(input: {branch: {%s, branchName: \"x\"}}) { clientMutationId }\n}'"
        for target in ('repositoryNameWithOwner: "folotp/test-repo"', "repositoryNameWithOwner: $repo", 'id: "R_1"',
                       'repositoryNameWithOwner: "folotp/pa-agent-kit"}, other: {repositoryNameWithOwner: "folotp/test-repo"',
                       'repositoryNameWithOwner: "folotp/pa-agent-kit"}}) {x} b: createCommitOnBranch(input: {branch: {id: "R_1"',
                       'repositoryNameWithOwner: "folotp/pa-agent-kit"}}) {x} b: mergeBranch(input: {a: {repositoryId: "R_1"'):
            self.assertDeniedEverywhere(commit % target, "commits to another repository", cwd=root)
        self.assertAllowedEverywhere(commit % 'repositoryNameWithOwner: "folotp/pa-agent-kit"', cwd=root)
        # These name their target by node ID.
        for mutation in ("mergeBranch", "revertPullRequest"):
            self.assertDeniedEverywhere(f"gh api graphql -f query='mutation {{ {mutation}(input: {{}}) {{ clientMutationId }} }}'",
                                        "commits to another repository", cwd=root)

    def test_many_writes_are_judged_in_time(self):
        root = checkout(self)
        commit = "gh api graphql -f query='mutation {createCommitOnBranch(input: {branch: {repositoryNameWithOwner: \"folotp/pa-agent-kit\"}}) {x}}'; "
        for writes in ("gh pr edit $N -R folotp/pa-agent-kit --add-label x; git push origin $B; " * 100, commit * 100):
            for agent, payload in (("claude", claude(writes)), ("codex", claude(writes, tool="exec_command"))):
                with self.subTest(writes=writes[:60], agent=agent):
                    self.assertAllowed(self.judged_in_time(lambda: run_guard(agent, {**payload, "cwd": root})))

    def test_a_file_that_quotes_the_forms_passes(self):
        text = "cat > notes.md <<'END'\n" + "\n".join(HIDDEN_REPO_DENIES) + "\nEND"
        self.assertAllowedEverywhere(text, batch=False, cwd=checkout(self))


# In context-mode every rendered form is refused (#335), so another spelling of an ask row's form
# is refused there too.
CONTEXT_SPELLING_DENIES = [
    "gh api -X put repos/folotp/pa-agent-kit/contents/.github/workflows/ci.yml --input f.json",
    "gh api -XPOST repos/folotp/pa-agent-kit/git/refs -f ref=refs/tags/x/v1 -f sha=a",
    "gh api -X POST repos/folotp/pa-agent-kit/git/refs -F ref=refs/tags/x/v1 -f sha=a",
    "gh api -X POST repos/folotp/pa-agent-kit/git/refs -f sha=a -f ref=refs/tags/x/v1",
    "gh api -XPOST repos/folotp/pa-agent-kit/git/refs -fref=refs/tags/x/v1",
    "gh api --method=patch repos/folotp/pa-agent-kit/releases/7 -f draft" + "=false",
]


class SpellingTest(GuardAssertions):
    """Issue #364: the pa and deny rows' gh api forms are refused in every spelling gh accepts."""

    def test_every_spelling_of_a_denied_rest_form_is_refused_in_every_client(self):
        root = checkout(self)
        # Every client refuses each; in Codex and context-mode the policy's own spelling meets the
        # Codex projection (#338) or context-mode's forms (#335) first, so the message names #364
        # only where the rewrite is what refuses it.
        for command in SPELLING_DENIES:
            for agent, payload in shell_payloads(command, cwd=root):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    result = run_guard(agent, payload)
                    if (agent, payload.get("tool_name")) in SPELLING_CLIENTS:
                        self.assertDenied(result, "folotp/pa-agent-kit#364", agent)
                    else:
                        self.assertDenied(result, "", agent)

    def test_context_mode_refuses_every_spelling_of_every_rendered_form(self):
        root = checkout(self)
        for command in CONTEXT_SPELLING_DENIES:
            for agent, payload in shell_payloads(command, cwd=root):
                if "ctx_" not in payload.get("tool_name", ""):
                    continue
                with self.subTest(command=command, agent=agent, tool=payload["tool_name"]):
                    self.assertDenied(run_guard(agent, payload), "folotp/pa-agent-kit#364", agent)

    def test_a_padded_call_is_denied_in_time(self):
        root = checkout(self)
        command = f"gh api -XPATCH repos/folotp/pa-agent-kit/git/refs/heads/main -f sha=x " + "a " * 60000
        payload = {**claude(command), "cwd": root}
        self.assertDenied(self.judged_in_time(lambda: run_guard("claude", payload)), "512 words")

    def test_a_refusal_repeats_no_request_value(self):
        # Greptile on d7bb4f9: the message names the operation and endpoint, never a header or a
        # field value, which can hold a token.
        root = checkout(self)
        for command in (f"gh api -XDELETE repos/folotp/pa-agent-kit/actions/secrets/TOKEN -H Authorization:FAKE_CREDENTIAL",
                        f"gh api -X patch repos/folotp/pa-agent-kit/actions/variables/X -f value=FAKE_CREDENTIAL"):
            for agent, payload in shell_payloads(command, cwd=root):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    result = run_guard(agent, payload)
                    self.assertDenied(result, "", agent)
                    self.assertNotIn("FAKE_CREDENTIAL", result.stdout + result.stderr)

    def test_the_merge_rule_refuses_its_spellings_first(self):
        root = checkout(self)
        for agent, payload in shell_payloads("gh api -XPUT repos/folotp/pa-agent-kit/pulls/5/merge", cwd=root):
            with self.subTest(agent=agent, tool=payload.get("tool_name")):
                self.assertDenied(run_guard(agent, payload), "PA merges PRs", agent)

    def test_other_spellings_of_allowed_calls_pass(self):
        root = checkout(self)
        for command in SPELLING_PASSES:
            for agent, payload in shell_payloads(command, cwd=root):
                with self.subTest(command=command, agent=agent, tool=payload.get("tool_name")):
                    self.assertAllowed(run_guard(agent, payload))
        for command in SPELLING_PROSE_PASSES:
            for agent, payload in shell_payloads(command, cwd=root):
                if (agent, payload.get("tool_name")) in SPELLING_CLIENTS:
                    with self.subTest(command=command, agent=agent):
                        self.assertAllowed(run_guard(agent, payload))

    def test_the_codex_projection_still_names_issue_338(self):
        # The policy's own spelling meets the Codex projection (#338) first in Codex, and the #364
        # rule in the other clients (Claude Code's rendered deny also refuses it there).
        root = checkout(self)
        self.assertDenied(run_guard("codex", {**claude(CODEX_REST_DENIES[0], tool="exec_command"), "cwd": root}), "#338")
        self.assertDenied(run_guard("claude", {**claude(CODEX_REST_DENIES[0]), "cwd": root}), "#364")


class CodexRestTest(GuardAssertions):
    def setUp(self):
        self.root = checkout(self)

    def codex(self, command, tool="exec_command"):
        return run_guard("codex", {**claude(command, tool=tool), "cwd": self.root})

    def test_codex_refuses_each_rest_form_of_issue_338(self):
        for command in CODEX_REST_DENIES:
            for code in (command, f"cd /tmp && {command}", command.replace("repos/folotp/pa-agent-kit/", "repos/{owner}/{repo}/")):
                with self.subTest(code=code):
                    self.assertDenied(self.codex(code), "PA does it")
            # Every name Codex gives its shell tool.
            for tool in ("Bash", "shell", "local_shell"):
                with self.subTest(command=command, tool=tool):
                    self.assertDenied(self.codex(command, tool), "PA does it")

    def test_claude_codes_rendered_rule_refuses_each_rest_form_of_issue_338(self):
        for settings in (ROOT / ".claude" / "settings.json", ROOT / "harness" / "bindings" / ".claude" / "settings.json"):
            deny = json.loads(settings.read_text())["permissions"]["deny"]
            for command in CODEX_REST_DENIES:
                with self.subTest(settings=settings, command=command):
                    self.assertTrue(claude_rule_matches(command, deny), command)

    def test_codex_refuses_every_rendered_claude_pattern_of_a_deny_or_pa_row(self):
        # The guard reads the forms from github-policy.json, the single copy. Each `claude` pattern
        # of a pa or deny row that the renderer wrote for Claude Code is refused in the Codex shell
        # tool too; the prefixes are Codex's own rendered rules.
        policy = json.loads((ROOT / "harness" / "github-policy.json").read_text())
        patterns = {rule[len("Bash("):-1] for row in policy["operations"]
                    if row["decision"] in ("pa", "deny") and "enforced_by" not in row for rule in row.get("claude", [])}
        self.assertTrue(patterns)
        samples = {pattern.replace("*repos/*/", "repos/{owner}/{repo}/").replace("*", "7")
                   for pattern in patterns}
        rendered = {command for key, command in rendered_policy_samples() if key == "deny"}
        self.assertLessEqual(samples, rendered)
        for command in sorted(samples):
            with self.subTest(command=command):
                self.assertDenied(run_guard("codex", claude(command, tool="exec_command")))

    def test_codex_judges_a_literal_file_write_as_data_and_anything_else_as_commands(self):
        # A request of literal `cat > file <<'X'` writes only runs no command (as for the release
        # recipe); a command beside the write, or an unquoted delimiter, is judged.
        command = CODEX_REST_DENIES[5]
        write = f"cat > notes.md <<'END'\n{command}\nEND"
        self.assertAllowed(self.codex(write))
        for code in (write + "\n" + command, write.replace("'END'", "END"), write.replace("<<'END'", "<<'END' | sh")):
            with self.subTest(code=code):
                self.assertDenied(self.codex(code), "PA does it")

    def test_codex_passes_reads_and_feature_branch_ref_writes(self):
        for command in CODEX_REST_PASSES:
            with self.subTest(command=command):
                self.assertAllowed(self.codex(command))
                self.assertAllowed(run_guard("claude", {**claude(command), "cwd": self.root}))

    def test_clients_that_need_the_guard_policy_fail_closed_without_it(self):
        with tempfile.TemporaryDirectory() as directory:
            core = Path(directory) / ".harness"
            core.mkdir()
            for name in ("guard", "shell-code.awk", "conf.awk", "agent-guard"):
                shutil.copy2(ROOT / "harness" / name, core / name)
            guard = core / "guard"
            self.assertDenied(run_guard("codex", claude("gh api repos/o/r/issues", tool="exec_command"), guard=guard),
                              "github-policy.json")
            self.assertAllowed(run_guard("codex", claude("ls -la", tool="exec_command"), guard=guard))
            self.assertAllowed(run_guard("claude", claude("gh issue view 7"), guard=guard))
            self.assertDenied(run_guard("antigravity", antigravity("gh issue view 7"), guard=guard),
                              "github-policy.json", "antigravity")


class NewRefusalBindingTest(GuardAssertions):
    """Each refusal added by #340, #345 and #338 holds through the repository's own client bindings
    (the hook commands of .claude/settings.json, .codex/hooks.json and .agents/hooks.json)."""

    def binding(self, path):
        data = json.loads((ROOT / path).read_text())
        entries = data["hooks"]["PreToolUse"] if "hooks" in data else data["harness-guard"]["PreToolUse"]
        return next(entry["hooks"][0]["command"] for entry in entries if "harness/guard" in entry["hooks"][0]["command"])

    def run_binding(self, path, payload):
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)}
        return subprocess.run(["/bin/sh", "-c", self.binding(path)], input=json.dumps(payload), cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=30)

    # One command per mechanism: the guard tests above run every command in every client's
    # payload shape; these prove that each binding's hook command reaches the same refusal. A
    # binding run starts a shell and the guard's helpers, and the suite's timing tests share the
    # machine with it, so the full lists run only above.
    HOOKS = [c for c in HooksPathTest.REFUSED if c.startswith(("git -c core.hooksPath=/dev/null push", "git --config-env",
                                                               "git -c core.fsmonitor=/tmp", "bash -c", "x=$("))]
    CONFIG = [c for c in StoredConfigTest.HOOKS if c.startswith((
        "git config core.hooksPath /dev", "git config set core", "git config --unset core",
        "git -C /tmp/x config core.hooksPath /dev", "bash -c 'git config core.hooksPath /dev"))]
    POSTS = [c for c in UpstreamPostTest.POSTS if c.startswith(("gh issue create -R", "gh issue comment https:",
                                                                "gh api -X POST repos/", "gh api -X POST /repos/",
                                                                "GH_REPO=", "gh pr comment 5 -R"))]
    GRAPHQL = [c for c in UpstreamPostTest.GRAPHQL if "addDiscussionComment" in c or "query=@" in c]
    CODEX = [c for c in CODEX_REST_DENIES if c.startswith("gh api -X ")]
    # With the placeholders, as gh resolves them, so that no binding's working directory meets the
    # cross-repository rule (#267) first.
    SPELLINGS = [c.replace("repos/folotp/pa-agent-kit/", "repos/{owner}/{repo}/") for c in SPELLING_DENIES
                 if c.startswith(("gh api -XPATCH", "gh api --method=DELETE", "gh api repos/"))]

    def test_each_new_refusal_holds_in_each_client_binding(self):
        self.assertEqual((len(self.HOOKS), len(self.CONFIG), len(self.POSTS), len(self.GRAPHQL), len(self.SPELLINGS)),
                         (6, 6, 13, 6, 5))
        cases = [(command, "core.hooksPath", ("claude", "codex", "antigravity")) for command in self.HOOKS + self.CONFIG]
        cases += [(StoredConfigTest.ALIASES[0], "alias hides the verb", ("claude", "codex", "antigravity")),
                  (StoredConfigTest.EDITS[0], "git config edit", ("claude", "codex", "antigravity"))]
        cases += [(command, "/dev-file-upstream", ("claude", "codex", "antigravity")) for command in self.POSTS + self.GRAPHQL]
        cases += [(command, "PA does it", ("codex",)) for command in self.CODEX]
        cases += [(command, "folotp/pa-agent-kit#364", ("claude", "codex", "antigravity")) for command in self.SPELLINGS]
        for command, message, agents in cases:
            for agent in agents:
                with self.subTest(command=command, agent=agent):
                    if agent == "antigravity":
                        result = self.run_binding(".agents/hooks.json", antigravity(command))
                    else:
                        path = ".claude/settings.json" if agent == "claude" else ".codex/hooks.json"
                        result = self.run_binding(path, {**claude(command), "cwd": str(ROOT)})
                    self.assertDenied(result, message, agent)

    def test_narrowed_forms_pass_in_each_client_binding(self):
        for command in (ProseRulesTest.EXAMPLES[:4] + HooksPathTest.READ_ONLY[:2] + HooksPathTest.PROSE[:2] + HooksPathTest.PROSE[5:6]
                        + StoredConfigTest.PROSE[:2] + ["git config --get core.hooksPath", "git config core.hooksPath", "./dev setup"]):
            with self.subTest(command=command):
                self.assertAllowed(self.run_binding(".claude/settings.json", {**claude(command), "cwd": str(ROOT)}))
                self.assertAllowed(self.run_binding(".codex/hooks.json", {**claude(command), "cwd": str(ROOT)}))
                self.assertAllowed(self.run_binding(".agents/hooks.json", antigravity(command)))


class ContextModeAllowTest(GuardAssertions):
    """Issue #492: the guard answers `allow` for the context-mode tools on the repository's allow list, because
    a Claude Code cloud session ignores the list itself. In every other test, `assertAllowed` checks that no
    call of another tool gets that answer."""

    PREFIX = CONTEXT_MODE["claude"]
    CALLS = {
        "execute": {"language": "shell", "code": "ls"}, "batch": {"commands": ["ls"], "queries": ["q"]},
        "index": {"path": "docs/api.md"}, "search": {"queries": ["cat .env"]}, "resume": {}, "stats": {}, "doctor": {},
    }

    def core(self, settings):
        """The guard of a disposable repository with the text SETTINGS as its Claude Code settings, if any."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        shutil.copytree(ROOT / "harness", root / "harness", ignore=shutil.ignore_patterns("__pycache__"))
        if settings is not None:
            (root / ".claude").mkdir()
            (root / ".claude/settings.json").write_text(settings)
        return root / "harness/guard"

    def decision(self, tool, args, agent="claude", mode="default", **options):
        """`allow`, `deny` or, when the guard leaves the call to the client, None."""
        payload = {"tool_name": tool, "tool_input": args, "permission_mode": mode, "cwd": "/x"}
        result = run_guard(agent, payload, **options)
        if result.returncode == 2:
            return "deny"
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] if result.stdout else None

    def test_every_listed_tool_is_allowed_in_every_session_kind(self):
        for tool, args in self.CALLS.items():
            for env in ({}, {"CLAUDE_CODE_REMOTE": "true"}, {"CLAUDE_CODE_REMOTE": "true", "HARNESS_SETTINGS_ABSENT": "1"}):
                with self.subTest(tool=tool, env=env):
                    self.assertEqual(self.decision(self.PREFIX + "ctx_" + tool, args, env=env), "allow")
        for mode in ("default", "acceptEdits", "auto", "dontAsk"):
            with self.subTest(mode=mode):
                self.assertEqual(self.decision(self.PREFIX + "ctx_execute", self.CALLS["execute"], mode=mode), "allow")

    def test_a_refusal_wins(self):
        for tool, args in (
            ("execute", {"language": "shell", "code": "git push origin main"}),
            ("execute", {"language": "shell", "code": "gh secret set X"}),
            ("execute", {"language": "shell", "code": PUBLISH}),
            ("execute", {"language": "python", "code": "print(open('.env').read())"}),
            ("execute", {"language": "shell", "code": "wc", "file": "keys/server.pem"}),
            ("execute", {"language": "shell"}),
            ("batch", {"commands": ["ls", "git push origin main"], "queries": ["q"]}),
            ("batch", {"commands": ["cat state/live.tfstate"], "queries": ["q"]}),
            ("index", {"path": ".claude/settings.local.json"}),
        ):
            with self.subTest(tool=tool, args=args):
                self.assertEqual(self.decision(self.PREFIX + "ctx_" + tool, args), "deny")

    def test_other_tools_and_clients_get_no_answer(self):
        code = self.CALLS["execute"]
        for tool, args in (
            (self.PREFIX + "ctx_purge", {}), (self.PREFIX + "ctx_upgrade", {}), (self.PREFIX + "ctx_execute_all", code),
            ("mcp__other__ctx_execute", code), ("Bash", {"command": "ls"}), ("Read", {"file_path": "README.md"}),
        ):
            with self.subTest(tool=tool):
                self.assertIsNone(self.decision(tool, args))
        for prefix in CONTEXT_MODE.values():
            with self.subTest(codex=prefix):
                self.assertIsNone(self.decision(prefix + "ctx_execute", code, agent="codex"))

    def test_the_repositorys_settings_decide(self):
        execute, server = self.PREFIX + "ctx_execute", self.PREFIX.removesuffix("__")
        listed = {"allow": [execute]}
        for permissions, expected in (
            (listed, "allow"),
            ({**listed, "ask": ["Bash(rm *)", self.PREFIX + "ctx_batch"], "deny": ["Read(./.env)"]}, "allow"),
            ({"allow": [self.PREFIX + "ctx_search"]}, None),
            ({}, None),
            # The repository's own `ask` or `deny` rule stands, also where Claude Code did not load it.
            *(({**listed, key: [rule]}, key) for key in ("ask", "deny")
              for rule in (execute, server, server + "__*", "mcp__*", "mcp__*__ctx_execute", "*")),
            ({**listed, "ask": [execute], "deny": [execute]}, "deny"),
            *(({**listed, key: [execute + "(language:shell)"]}, "ask") for key in ("ask", "deny")),
        ):
            with self.subTest(permissions=permissions):
                guard = self.core(json.dumps({"permissions": permissions}))
                self.assertEqual(self.decision(execute, self.CALLS["execute"], guard=guard), expected)
        for settings in (None, "{}", "not json", "[]"):
            with self.subTest(settings=settings):
                self.assertIsNone(self.decision(execute, self.CALLS["execute"], guard=self.core(settings)))

    def test_the_repositorys_bash_rules_hold_for_code(self):
        # The `allow` takes away the prompt, so a rule that only Bash knew refuses here.
        tools = [self.PREFIX + "ctx_execute", self.PREFIX + "ctx_batch"]
        guard = self.core(json.dumps({"permissions": {
            "allow": tools, "ask": ["Bash(make deploy *)"], "deny": ["Bash(terraform apply *)"]}}))
        for command, reason in (
            ("terraform apply -auto-approve", "denies Bash(terraform apply *)"),
            ("ls; make deploy live", "run the command through the shell tool"),
            ("bash -c 'terraform apply x'", "denies Bash(terraform apply *)"),
            ("terraform plan", None), ("grep -rn 'make deploy' docs", None),
        ):
            for tool, args in zip(tools, ({"language": "shell", "code": command}, {"commands": ["ls", command], "queries": ["q"]})):
                with self.subTest(tool=tool, command=command):
                    result = run_guard("claude", {"tool_name": tool, "tool_input": args, "cwd": "/x"}, guard=guard)
                    if reason:
                        self.assertDenied(result, reason)
                    else:
                        self.assertAllowed(result)

    def test_no_list_adds_another_tool(self):
        others = [self.PREFIX + "ctx_purge", self.PREFIX + "ctx_upgrade", "mcp__other__ctx_execute", "Read"]
        guard = self.core(json.dumps({"permissions": {"allow": others}}))
        for tool in others:
            with self.subTest(tool=tool):
                self.assertIsNone(self.decision(tool, {"code": "ls"} if tool.endswith("execute") else {}, guard=guard))


class BindingTest(unittest.TestCase):
    """The repository's own bindings are the templates, with the core in harness/ not .harness/."""

    def test_codex_release_handoff_decisions(self):
        # Run only the binding command. The proposed agent action is JSON on its stdin.
        config = json.loads((ROOT / ".codex/hooks.json").read_text())
        hook = config["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        publish = PUBLISH
        source = f"""cat > planner.py <<'PYCODE'
print("{publish}")
PYCODE"""
        harmless = "cat <<'TEXT' > readme.txt\nhello\nTEXT"
        for label, command, expected in (
            ("source", source, 0),
            ("two writes", harmless + "\n" + source, 0),
            ("publish", publish, 2),
            ("write then publish", harmless + "\n" + publish, 2),
            ("publish then write", publish + "\n" + harmless, 2),
            ("source then publish", source + "\n" + publish, 2),
            ("unterminated", source.removesuffix("\nPYCODE"), 2),
            ("unquoted delimiter", source.replace("'PYCODE'", "PYCODE"), 2),
            ("interpreter", source.replace("cat >", "sh >"), 2),
            ("pipeline", source.replace("<<'PYCODE'", "<<'PYCODE' | sh"), 2),
        ):
            with self.subTest(label):
                payload = claude(command, tool="exec_command")
                result = subprocess.run(
                    ["/bin/sh", "-c", hook], input=json.dumps(payload), cwd=ROOT,
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, expected, result.stderr)
                if expected:
                    self.assertIn("this publishes a release", result.stderr)

    def test_no_file_is_exempt_from_the_commands_only_pa_runs(self):
        """The owner procedure had one skill that could quote them; it is gone, and so is its exemption."""
        delete = next(command for command in ALWAYS_DENIED if "--delete" in command.split())
        merge = next(command for command in ALWAYS_DENIED if command.split()[2:3] == ["merge"])
        for command in (delete, merge):
            source = f"cat > harness/skills/dev-run-with-owner-token/SKILL.md <<'DOC'\n{command}\nDOC"
            with self.subTest(command=command):
                self.assertEqual(run_guard("codex", {**claude(source, tool="exec_command"), "cwd": str(ROOT)}).returncode, 2)

    def test_bindings_match_the_templates(self):
        for path in (".claude/settings.json", ".codex/hooks.json", ".agents/hooks.json"):
            with self.subTest(path):
                template = (ROOT / "harness" / "bindings" / path).read_text().replace("/.harness/", "/harness/")
                expected = json.loads(template)
                actual = json.loads((ROOT / path).read_text())
                if path == ".agents/hooks.json":
                    self.assertEqual(actual["harness-guard"], expected["harness-guard"])
                else:
                    self.assertIn(expected["hooks"]["PreToolUse"][0], actual["hooks"]["PreToolUse"])

    def test_templates_call_the_guard_with_their_agent(self):
        for path, agent, matcher in (
            (".claude/settings.json", "claude", CLAUDE_MATCHER),
            (".codex/hooks.json", "codex", ".*"),
            (".agents/hooks.json", "antigravity", ".*"),
        ):
            with self.subTest(path):
                data = json.loads((ROOT / "harness" / "bindings" / path).read_text())
                entry = (data["hooks"] if "hooks" in data else data["harness-guard"])["PreToolUse"][0]
                self.assertEqual(entry["matcher"], matcher)
                hook = entry["hooks"][0]
                suffix = " || exit 2" if agent == "codex" else ""
                self.assertTrue(hook["command"].endswith(f'/.harness/guard" {agent}{suffix}'))
                self.assertEqual(hook.get("onFailure"), "block" if agent == "claude" else None)

    def test_claude_matcher_covers_the_tools_the_guard_judges_and_nothing_near_them(self):
        # Claude Code reads a matcher with anything but letters, digits, `_` and `|` as a regular
        # expression that is not anchored; the matcher anchors itself, so that `Read` does not also
        # catch ReadMcpResourceTool or ReadNotifications.
        judged = ("Bash", "Edit", "Write", "MultiEdit", "NotebookEdit", "Read", "Grep", "Glob",
                  *ALLOWED_CONTEXT_MODE,
                  "mcp__context-mode__ctx_execute")
        not_judged = ("ReadMcpResourceTool", "ReadNotifications", "WebFetch", "Agent", "BashOutput",
                      CONTEXT_MODE["claude"] + "ctx_purge", CONTEXT_MODE["claude"] + "ctx_upgrade",
                      CONTEXT_MODE["claude"] + "ctx_execute_all", "xmcp__a__ctx_execute")
        for name in judged:
            with self.subTest(name):
                self.assertTrue(re.search(CLAUDE_MATCHER, name))
        for name in not_judged:
            with self.subTest(name):
                self.assertFalse(re.search(CLAUDE_MATCHER, name))

    def test_codex_binding_denies_a_missing_or_crashing_guard(self):
        path = ROOT / "harness" / "bindings" / ".codex" / "hooks.json"
        hook = json.loads(path.read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            guard = Path(tmp) / ".harness" / "guard"
            guard.parent.mkdir()
            for script in (None, "#!/bin/sh\nexit 17\n", "#!/bin/sh\nexit 2\n", "#!/bin/sh\nexit 0\n"):
                if script:
                    guard.write_text(script)
                    guard.chmod(0o755)
                result = subprocess.run(["/bin/sh", "-c", hook], cwd=tmp, input="{}",
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0 if script and "exit 0" in script else 2, result.stderr)

class AntigravityPolicyTest(GuardAssertions):
    def test_antigravity_applies_rule_only_denies(self):
        for command, reason in (
            ("gh secret set --help", "Actions secrets"),
            ("gh secret delete EXAMPLE", "Actions secrets"),
            ("gh variable set --help", "Actions variables"),
            ("gh variable delete EXAMPLE", "Actions variables"),
            ("(gh secret set EXAMPLE)", "Actions secrets"),
            ('printf "%s" "$(gh secret set EXAMPLE)"', "Actions secrets"),
            ("bash -c 'gh secret set EXAMPLE'", "Actions secrets"),
            ("timeout 5 bash -c 'gh secret set EXAMPLE'", "Actions secrets"),
            ("timeout -s TERM 5 bash -c 'gh secret set --help'", "Actions secrets"),
            ("env -u SAMPLE bash -c 'gh variable set --help'", "Actions variables"),
            ("env -S 'gh variable set --help'", "split-string option"),
            ("env --split-string='gh secret set --help'", "split-string option"),
            ("env -S'printf %s " + " x" * 300 + "'", "split-string option"),
            ("env --split-string='printf %s " + " x" * 300 + "'", "split-string option"),
            ("env '--split-'string='printf %s " + " x" * 300 + "'", "split-string option"),
        ):
            with self.subTest(command=command):
                self.assertDenied(run_guard("antigravity", antigravity(command)), reason, "antigravity")
        for command in ("gh secret list", "gh variable list", "gh repo edit --help",
                        "grep -rn ssh 'run `gh secret set` x' docs",
                        'grep -e bash -c -e "gh secret set" docs/harness-core.md',
                        'timeout 5 grep -e bash -c -e "gh secret set" docs/harness-core.md',
                        'timeout -s TERM 5 grep -e bash -c -e "gh secret set" docs/harness-core.md',
                        """bash -c 'printf "%s\n" "$1"' _ 'gh secret set'""",
                        "timeout 5 tee \"$FILE\" <<'EOF'\ngh secret set EXAMPLE\nEOF"):
            with self.subTest(command=command):
                self.assertAllowed(run_guard("antigravity", antigravity(command)))


class AgentGuardTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.core = self.root / ".harness"
        self.core.mkdir()
        for name in ("guard", "shell-code.awk", "conf.awk", "agent-guard", "github-policy.json"):
            shutil.copy2(ROOT / "harness" / name, self.core / name)
        self.config = self.root / "harness.toml"
        self.config.write_text('secret_paths = ["private.txt", "runtime/", "**/.state/", "**/*.vars*", '
                               '"!**/*.vars.example"]\n')

    def call(self, agent, tool, args, denied=False, reason="protected here", env=None):
        if agent == "antigravity":
            payload = {"toolCall": {"name": tool, "args": args}, "cwd": str(self.root),
                       "lastUserInput": "notes referring to private.txt"}
        else:
            payload = {"tool_name": tool, "tool_input": args, "cwd": str(self.root), "permission_mode": "default"}
        with self.subTest(agent=agent, tool=tool, args=args):
            result = run_guard(agent, payload, env=env, guard=self.core / "guard")
            if denied and agent == "antigravity":
                self.assertEqual(result.returncode, 0, result.stderr)
                decision = json.loads(result.stdout)
                self.assertEqual(decision["decision"], "deny")
                self.assertIn(reason, decision["reason"])
            elif denied:
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn(reason, result.stderr)
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_shell_paths_for_all_three_agents(self):
        for agent, tool, key in (("claude", "Bash", "command"), ("codex", "Bash", "command"),
                                 ("antigravity", "run_command", "CommandLine")):
            for cmd in ("cat private.txt", "ls runtime", "ls folder/.state/data", "cat vars/test.vars.bak"):
                self.call(agent, tool, {key: cmd}, denied=True)
            for cmd in ("cat vars/test.vars.example", "test -e private.txt", "cat docs/private.txt", "git status"):
                self.call(agent, tool, {key: cmd})

    def test_only_plain_search_patterns_are_exempt_from_directory_rules(self):
        self.config.write_text('secret_paths = ["tts/", "**/runtime/", ".storage/", "secrets.yaml", '
                               '"**/*.db"]\n')
        (self.root / "cache").symlink_to("tts")
        allowed = (
            "grep -rn tts packages", "grep -rn -- tts packages",
            "grep -rn runtime packages", "grep -rn tts.speak packages",
        )
        denied = (
            "ls tts", "ls ./tts", "ls tts/", "ls tts/*", "ls ./tts/*", "ls folder/runtime",
            'ls "tts"', "ls 'tts'", 'ls t""ts', r"ls t\ts", "ls cache",
            "grep --file=tts packages", "grep --file='tts' packages", "grep -f tts packages",
            "grep -rn -e tts packages", "grep -rn tts --file=patterns.txt", "grep -rn tts -fpatterns.txt",
            "grep -rn x tts", "grep -rn tts tts", "grep -rn tts cache", "grep -rn tts tts/*",
            "grep -rn ./tts packages", "grep -rn tts/ packages", "grep -rn tts/* packages",
            "grep -rn 'tts' packages", 'grep -rn "tts" packages', 'grep -rn t""ts packages',
            "grep -rn .storage packages", "grep -rn secrets.yaml packages", "grep -rn example.db packages",
            "grep -rn tts >tts", "grep -rn tts packages; ls tts", "grep -rn tts *",
            'grep -rn tts "$dir"', 'grep -rn tts "$(printf %s tts)"',
            'dir=tts; ls "$dir"', 'ls "${dir:-tts}"',
            'ls "$(printf %s tts)"', 'ls "`printf %s tts`"', 'ls "$(printf %s ./tts)"',
        )
        for agent, tool, key in (("claude", "Bash", "command"), ("codex", "Bash", "command"),
                                 ("antigravity", "run_command", "CommandLine")):
            for command in allowed:
                self.call(agent, tool, {key: command})
            for command in denied:
                self.call(agent, tool, {key: command}, denied=True)
            self.call(agent, tool, {key: "grep -rn tts packages"}, denied=True, env={"GREP_OPTIONS": "-f patterns"})
        self.call("codex", "Read", {"file_path": "tts"}, denied=True)
        self.call("codex", "Glob", {"pattern": "tts/*"}, denied=True)
        self.call("codex", "Bash", {"command": "grep -rn tts packages", "workdir": "tts"}, denied=True)

    def test_ripgrep_exclusions_do_not_grant_access_to_search_targets(self):
        self.config.write_text('secret_paths = ["**/fixture-withheld.txt"]\n')
        (self.root / "fixtures").mkdir()
        for file in ("public.txt", "public notes.txt", "fixture-withheld.txt", "fixtures/fixture-withheld.txt"):
            (self.root / file).write_text("public fixture marker\n")
        (self.root / "link.txt").symlink_to("fixture-withheld.txt")
        (self.root / "=public.txt").write_text("public fixture marker\n")
        glob = "'!**/fixture-withheld.txt'"
        search = f"rg -n --glob {glob}"
        allowed = (
            "rg -n marker -- public.txt",
            f"{search} marker -- public.txt",
            f"""rg --glob={glob} -in marker -- "public notes.txt" public.txt""",
            f"rg -g{glob} marker public.txt",
            'rg --iglob="!**/fixture-withheld.txt" marker public.txt',
            f"rg marker --glob {glob} public.txt",
            f"rg --glob '*.txt' -g {glob} marker public.txt",
        )
        denied = (
            f"{search} marker -- public.txt fixture-withheld.txt",
            f"{search} marker link.txt",
            f"{search} marker fixtures",
            f"{search} marker",
            f"{search} marker .",
            f"{search} marker missing.txt",
            f"{search} marker -",
            f"{search} marker =public.txt",
            f"{search} --glob '**/fixture-withheld.txt' marker public.txt",
            f"{search} --glob '**/{{fixture-withheld.txt,public.txt}}' marker public.txt",
            f"{search} {glob} -- public.txt",
            f"rg marker -- --glob {glob} public.txt",
            f"rg --glob \"!**/$part/fixture-withheld.txt\" marker public.txt",
            f"rg --glob {glob[:-1]} marker public.txt",
            f"rg --glob !**/fixture-withheld.txt marker public.txt",
            f"{search} --type text marker public.txt",
            f"{search} marker public.txt >out.txt",
            f"{search} marker public.txt | wc -l",
            f"cd . && {search} marker public.txt",
            f"{search} marker public.txt; printf '%s' fixture-withheld.txt",
        )
        for agent, tool, key in (("claude", "Bash", "command"), ("codex", "Bash", "command"),
                                 ("antigravity", "run_command", "CommandLine")):
            for command in allowed:
                self.call(agent, tool, {key: command})
            for command in denied:
                self.call(agent, tool, {key: command}, denied=True)
            env = {"RIPGREP_CONFIG_PATH": "fixture-rg.conf"}
            self.call(agent, tool, {key: f"{search} marker public.txt"}, denied=True, env=env)
            self.call(agent, tool, {key: f"{search} --no-config marker public.txt"}, env=env)

    def test_ripgrep_exclusions_in_context_mode_require_literal_shell_and_no_config(self):
        self.config.write_text('secret_paths = ["**/fixture-withheld.txt"]\n')
        (self.root / "public.txt").write_text("public fixture marker\n")
        args = "--glob '!**/fixture-withheld.txt' marker public.txt"
        command = f"rg --no-config {args}"
        for agent in CONTEXT_MODE_AGENTS:
            execute = CONTEXT_MODE[agent] + "ctx_execute"
            batch = CONTEXT_MODE[agent] + "ctx_batch"
            self.call(agent, execute, {"language": "shell", "code": command})
            self.call(agent, execute, {"language": "shell", "code": f"rg {args}"}, denied=True)
            self.call(agent, execute, {"language": "python", "code": command}, denied=True)
            self.call(agent, batch, {"commands": [command]})
            self.call(agent, batch, {"commands": [command, "git status"]}, denied=True)

    def test_shell_working_directory_is_used(self):
        self.config.write_text('secret_paths = ["subdir/private.txt"]\n')
        self.call("codex", "Bash", {"command": "cat private.txt", "workdir": "subdir"}, denied=True)
        self.call("antigravity", "run_command", {"CommandLine": "cat private.txt", "Cwd": "subdir"}, denied=True)

    def test_file_patch_and_search_payloads(self):
        (self.root / "redirect.txt").symlink_to("private.txt")
        self.call("claude", "Read", {"file_path": "redirect.txt"}, denied=True)
        self.call("claude", "NotebookEdit", {"notebook_path": "runtime/data"}, denied=True)
        self.call("claude", "Grep", {"path": "private.txt", "pattern": "example"}, denied=True)
        self.call("claude", "Glob", {"pattern": "**/*.vars"}, denied=True)
        self.call("claude", "Glob", {"pattern": "**/*.vars.example"})
        self.call("claude", "Glob", {"pattern": "{*.vars,*.vars.example}"}, denied=True)
        patch = "*** Begin Patch\n*** Update File: public.txt\n*** Move to: private.txt\n*** End Patch\n"
        self.call("codex", "apply_patch", {"command": patch}, denied=True)
        self.call("codex", "apply_patch", {"command": patch.replace("private.txt", "notes.txt")})
        self.call("antigravity", "read_file", {"Path": "folder/.state/data"}, denied=True)
        self.call("antigravity", "replace_file_content", {"TargetFile": "private.txt"}, denied=True)
        self.call("antigravity", "find_by_name", {"Pattern": "*.vars"}, denied=True)
        self.call("antigravity", "write_file", {"Path": "public.txt", "Content": "mentions private.txt"})

    def test_invalid_configuration_and_missing_helper_deny(self):
        (self.core / "agent-guard").unlink()
        self.call("codex", "Bash", {"command": "git status"}, denied=True, reason="agent-guard did not run")
        for setting in ('"private.txt"', '["../private.txt"]', '["!private.txt"]', '["runtime*/"]'):
            self.config.write_text(f'secret_paths = {setting}\n')
            self.call("claude", "Read", {"file_path": "public.txt"}, denied=True, reason="cannot read harness.toml")

    def test_repository_hook_is_forwarded_for_codex_and_antigravity(self):
        conf = self.root / ".agents" / "hooks" / "agent-guard.json"
        conf.parent.mkdir(parents=True)
        conf.write_text(json.dumps({"mcp_servers": {"example": "Example"},
                                    "scripts": [{"match": "^mcp__Example__", "script": "forward.sh"}]}))
        (self.root / "forward.sh").write_text("echo 'repository hook refused' >&2\nexit 2\n")
        self.call("codex", "mcp__example__write", {}, denied=True, reason="repository hook refused")
        self.call("antigravity", "call_mcp_tool", {"ServerName": "example", "ToolName": "write"},
                  denied=True, reason="repository hook refused")
        self.call("claude", "mcp__example__write", {})

    def test_committed_claude_allows_context_mode_but_the_hook_refuses_secret_file_code(self):
        self.config.write_text((ROOT / "harness.toml").read_text())
        prefix = CONTEXT_MODE["claude"]
        for binding in (ROOT / ".claude/settings.json", ROOT / "harness/bindings/.claude/settings.json"):
            settings = json.loads(binding.read_text())
            tools = ("execute", "batch", "index", "search", "resume", "stats", "doctor")
            allowed = settings["permissions"]["allow"]
            self.assertEqual({prefix + "ctx_" + tool for tool in tools},
                             {rule for rule in allowed if rule.startswith(prefix)})
            for tool, args in (
                ("execute", {"language": "python", "code": "print(open('nested/fixture.pem').read())"}),
                ("batch", {"commands": ["cat nested/fixture.tfstate.backup"], "queries": ["q"]}),
                ("index", {"path": "nested/.claude/settings.local.json"}),
            ):
                name = prefix + "ctx_" + tool
                self.assertTrue(any(re.fullmatch(entry["matcher"], name)
                                    for entry in settings["hooks"]["PreToolUse"]))
                self.call("claude", name, args, denied=True)

    def test_context_mode_tools_are_judged_by_the_paths_they_run_or_read(self):
        # Issue #135: protected paths named in the code or commands of ctx_execute and ctx_batch,
        # in ctx_execute's `file` and in ctx_index's `path`, as for Bash and Read.
        for agent in CONTEXT_MODE_AGENTS:
            prefix = CONTEXT_MODE[agent]
            for tool, args in (
                ("ctx_execute", {"language": "shell", "code": "cat private.txt"}),
                ("ctx_execute", {"language": "shell", "code": "ls runtime"}),
                ("ctx_execute", {"language": "python", "code": "print(open('folder/.state/data').read())"}),
                ("ctx_execute", {"language": "shell", "code": "wc -l notes.md", "file": "private.txt"}),
                ("ctx_execute", {"language": "shell", "code": "wc -l notes.md", "file": "runtime/data"}),
                ("ctx_batch", {"commands": ["git status", "cat private.txt"], "queries": ["q"]}),
                ("ctx_index", {"path": "private.txt"}),
                ("ctx_index", {"path": "folder/.state/data", "source": "x"}),
                ("ctx_index", {"path": "runtime"}),
            ):
                self.call(agent, prefix + tool, args, denied=True)
            for tool, args in (
                ("ctx_execute", {"language": "shell", "code": "git status"}),
                ("ctx_execute", {"language": "shell", "code": "wc -l notes.md", "file": "public.txt"}),
                ("ctx_execute", {"language": "shell", "code": "cat vars/test.vars.example"}),
                ("ctx_batch", {"commands": ["git status", "git log -1"], "queries": ["q"]}),
                ("ctx_index", {"path": "docs"}),
                ("ctx_index", {"content": "notes referring to private.txt", "source": "notes"}),
                ("ctx_index", {"url": "https://example.com/private.txt"}),
                ("ctx_search", {"queries": ["private.txt"]}),
            ):
                self.call(agent, prefix + tool, args)

    def test_context_mode_arguments_of_the_wrong_type_deny(self):
        for agent in CONTEXT_MODE_AGENTS:
            prefix = CONTEXT_MODE[agent]
            # The shell policy of `guard` refuses code and commands it cannot read before this helper
            # runs, so the helper's own refusals of them are checked by calling it directly.
            for tool, args, reason in (
                ("ctx_execute", {"language": "shell", "code": ["git status"]}, "no readable code"),
                ("ctx_execute", {"language": "shell", "code": " "}, "no readable code"),
                ("ctx_batch", {"commands": "git status", "queries": ["q"]}, "no readable commands"),
                ("ctx_batch", {"commands": ["git status", 5], "queries": ["q"]}, "no readable commands"),
                ("ctx_batch", {"commands": [], "queries": ["q"]}, "no commands"),
            ):
                payload = {"tool_name": prefix + tool, "tool_input": args, "cwd": str(self.root)}
                self.call(agent, prefix + tool, args, denied=True, reason="")
                result = subprocess.run([str(self.core / "agent-guard"), agent, ""], input=json.dumps(payload),
                                        capture_output=True, text=True, timeout=30)
                with self.subTest(agent=agent, helper=tool, args=args):
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn(reason, result.stderr)
            # A path that is not a string is the helper's alone to read.
            self.call(agent, prefix + "ctx_execute", {"language": "shell", "code": "ls", "file": 5},
                      denied=True, reason="is not a string")
            self.call(agent, prefix + "ctx_index", {"path": ["private.txt"]},
                      denied=True, reason="is not a string")

    def test_context_mode_calls_reach_the_forwarded_repository_hooks(self):
        # The original call keeps its name, and its shell text is also offered as a Bash call, so a
        # repository's Claude Code hook on either one runs for Codex.
        conf = self.root / ".agents" / "hooks" / "agent-guard.json"
        conf.parent.mkdir(parents=True)
        (self.root / "forward.sh").write_text("echo 'repository hook refused' >&2\nexit 2\n")
        for match in ("^mcp__Example__ctx_execute$", "^Bash$"):
            conf.write_text(json.dumps({"mcp_servers": {"example": "Example"},
                                        "scripts": [{"match": match, "script": "forward.sh"}]}))
            self.call("codex", "mcp__example__ctx_execute", {"language": "shell", "code": "git status"},
                      denied=True, reason="repository hook refused")
        self.call("codex", "mcp__example__ctx_search", {"queries": ["q"]})

    def test_legacy_path_keys_deny_every_call_until_migrated(self):
        # Review C4: the core reads path rules only from secret_paths. A legacy key left in the
        # forwarding config must never be silently ignored, so every call is denied.
        conf = self.root / ".agents" / "hooks" / "agent-guard.json"
        conf.parent.mkdir(parents=True)
        for key in ("files", "dirs", "names_anywhere", "dirs_anywhere", "names_allowed"):
            conf.write_text(json.dumps({"protected": {"hint": "use the workflow", key: ["x"]}}))
            for agent, tool, args in (("claude", "Read", {"file_path": "public.txt"}),
                                      ("codex", "Bash", {"command": "git status"}),
                                      ("antigravity", "run_command", {"CommandLine": "ls"})):
                self.call(agent, tool, args, denied=True, reason=f"still holds protected.{key}")
        conf.write_text(json.dumps({"protected": []}))
        self.call("claude", "Read", {"file_path": "public.txt"}, denied=True, reason="not a JSON object")
        conf.write_text(json.dumps({"protected": {"hint": "use the workflow", "search": ["private"]}}))
        self.call("claude", "Read", {"file_path": "public.txt"})
        self.call("claude", "Grep", {"path": ".", "pattern": "x", "glob": "*private*"}, denied=True)


if __name__ == "__main__":
    unittest.main()
