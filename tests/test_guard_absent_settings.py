"""Tests of what the guard judges when Claude Code loaded no repository settings (issue #390).

The harness-guard plugin then runs the guard with HARNESS_SETTINGS_ABSENT, and the guard applies to a
Bash call what `.claude/settings.json` would have: the rendered `ask` and `deny` rules, the
repository's own ones, and its hook scripts. No test reads GitHub.
"""

import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_guard import ROOT, SYSTEM_PATH, GuardAssertions, checkout, claude, context_mode, run_guard

ABSENT = {"HARNESS_SETTINGS_ABSENT": "1", "CLAUDE_CODE_REMOTE": "true"}  # as in a project thread
LOCAL = {"HARNESS_SETTINGS_ABSENT": "1"}
RENDERED = json.loads((ROOT / "harness/bindings/.claude/settings.json").read_text())["permissions"]


def example_of(rule):
    """A command that the Claude Code rule `Bash(…)` matches."""
    command = rule[len("Bash("):-1].replace("*repos/*/", "repos/folotp/pa-agent-kit/")
    return command.removesuffix(" *").replace("*", "x")


class AbsentSettingsCase(GuardAssertions):
    def setUp(self):
        self.root = Path(checkout(self))
        self.core = self.root / "harness"
        shutil.copytree(ROOT / "harness", self.core, ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / ".claude").mkdir()

    def settings(self, content):
        (self.root / ".claude/settings.json").write_text(content if isinstance(content, str) else json.dumps(content))

    def payload(self, command, mode="auto"):
        return {**claude(command, mode), "cwd": str(self.root)}

    def judge(self, payload, env=ABSENT):
        return run_guard("claude", self.payload(payload) if isinstance(payload, str) else payload, env=env,
                         guard=self.core / "guard")


class RenderedRules(AbsentSettingsCase):
    def test_every_rendered_rule_is_applied(self):
        rules = RENDERED["ask"] + RENDERED["deny"]
        self.assertGreater(len(rules), 119)
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            for rule, result in zip(rules, pool.map(self.judge, map(example_of, rules))):
                with self.subTest(rule=rule):
                    self.assertDenied(result)

    def test_forms_that_only_a_rule_stops_pass_when_the_session_has_the_rules(self):
        # The guard itself refuses `take` in auto mode, where its rule's prompt may not reach PA (#240).
        for command, mode in (("gh secret set X", "auto"), ("./harness/issue-triage take 5", "default")):
            with self.subTest(command=command):
                self.assertAllowed(self.judge(self.payload(command, mode), env={"CLAUDE_CODE_REMOTE": "true"}))
                self.assertDenied(self.judge(self.payload(command, mode)))

    def test_an_ask_reaches_pa_in_an_attended_session_and_is_refused_elsewhere(self):
        take = "./harness/issue-triage take 5"
        self.assertAsksPA(self.judge(self.payload(take, "default"), env=LOCAL), "issue-triage take")
        self.assertDenied(self.judge(take), "When an ask cannot reach PA")
        self.assertDenied(self.judge(self.payload(take, "bypassPermissions"), env=LOCAL), "When an ask cannot reach PA")

    def test_the_help_page_of_an_asked_operation_is_refused_and_not_asked_about(self):
        # The rendered rule `Bash(harness/issue-triage take *)` cannot tell the help page from the operation.
        for command in ("harness/issue-triage take --help", "./harness/issue-triage migrate 5 -h",
                        "ls; harness/issue-triage take --help 2>&1 | head -20", "./dev x harness/issue-triage take --help"):
            with self.subTest(command=command):
                self.assertDenied(self.judge(self.payload(command, "auto"), env=LOCAL), "with the file-reading tool")
        for command in ("harness/issue-triage --help", "grep -n 'issue-triage take --help' harness/issue-triage"):
            with self.subTest(command=command):
                self.assertAllowed(self.judge(self.payload(command, "auto"), env=LOCAL))

    def test_a_refusal_wins_over_an_ask(self):
        both = "./harness/issue-triage take 5 && gh secret set X"
        self.assertDenied(self.judge(self.payload(both, "default"), env=LOCAL), "Actions secrets")

    def test_ordinary_work_and_prose_pass(self):
        for command in (
            "git status", "./harness/issue-triage list", "git push -u origin claude/feature",
            'git commit -m "document gh secret set and issue-triage take"',
            "gh api -X POST repos/folotp/pa-agent-kit/issues/5/comments -f body='run gh secret set X'",
            "cat > notes.md <<'EOF'\ngh secret set X\nEOF",
            # A search for a form, or a mention of it, does not run it.
            "grep -rn 'gh secret set' docs", "rg 'issue-triage take' .", "echo gh secret set X",
        ):
            with self.subTest(command=command):
                self.assertAllowed(self.judge(command))

    def test_the_variable_changes_nothing_for_another_client(self):
        payload = self.payload("./harness/issue-triage take 5", "default")
        for env in ({}, LOCAL):
            self.assertAllowed(run_guard("codex", payload, env=env, guard=self.core / "guard"))


class RepositoryRules(AbsentSettingsCase):
    def permissions(self, **rules):
        self.settings({"permissions": {key: RENDERED.get(key, []) + own for key, own in rules.items()}})

    def test_own_rules_are_applied_beside_the_rendered_ones(self):
        self.permissions(deny=["Bash(deploy *)", "Bash(make:*)", "Bash(ls /srv)", r"Bash(grep '^a\b' *)"], ask=["Bash(restart*now)"])
        for command in ("deploy", "deploy all", "make apply", "ls /srv", r"X=1 timeout 5 deploy all", "git status; deploy x",
                        "/usr/local/bin/deploy x", r"grep '^a\b' file"):
            with self.subTest(command=command):
                self.assertDenied(self.judge(command), f"the .claude/settings.json of {self.root.name} denies")
        self.assertAsksPA(self.judge(self.payload("restart it now", "default"), env=LOCAL), "Bash(restart*now)")
        self.assertDenied(self.judge("restart it now"), "Bash(restart*now)")
        for command in ("deployment", "ls /srv/x", "git log deploy x", "restart it later", "echo make apply",
                        "echo 'first; deploy x'", "cat > notes.md <<'EOF'\ndeploy x\nEOF"):
            with self.subTest(command=command):
                self.assertAllowed(self.judge(command))
        self.assertDenied(self.judge("gh secret set X"), "Actions secrets")

    def test_a_rule_about_a_path_covers_the_spellings_github_accepts(self):
        """Issue #406."""
        self.permissions(deny=["Bash(gh api *repos/*/labels *)"])
        for command in ("gh api repos/folotp/r/labels -f name=x", "gh api repos/folotp/r//labels -f name=x",
                        "bash -c 'gh api repos/folotp/r%2Flabels/. -f name=x'"):
            with self.subTest(command=command):
                self.assertDenied(self.judge(command), "denies Bash(gh api *repos/*/labels *)")
        # A long word in prose hides no later command.
        self.permissions(deny=["Bash(git commit *wip*)"])
        self.assertDenied(self.judge(f"gh issue comment 5 --body 'an api {'a//b' * 5000}'\ngit commit -m 'wip: x'"),
                          "denies Bash(git commit *wip*)")

    def test_a_command_inside_another_or_behind_a_wrapper_is_found(self):
        self.permissions(deny=["Bash(deploy *)", "Bash(ls /srv)"])
        for command in (
            "echo $(deploy x)", "echo `deploy x`", "bash -c 'deploy x'", "bash -c 'ls; deploy x'", "if true; then deploy x; fi",
            "for i in 1; do deploy $i; done", "! deploy x", "{ deploy x; }", "(deploy x)",
            "2>/dev/null deploy x", ">/dev/null deploy x", "ls /srv 2>&1", "ls /srv > out", "(ls /srv)",
            "timeout -k 5 10 deploy x", "timeout --signal=KILL 5 deploy x", "nice -n 5 deploy x", "time -p deploy x",
            "stdbuf -oL deploy x", "timeout -s KILL 5 deploy x", "stdbuf -o L deploy x", "env -u A deploy x",
            "xargs -I {} deploy x", "timeout -s KILL 5 gh secret set x", "A='b c' deploy x", "env A=1 deploy x",
        ):
            with self.subTest(command=command):
                self.assertDenied(self.judge(command))

    def test_quoted_punctuation_starts_no_command(self):
        self.permissions(deny=["Bash(make:*)"])
        for command in ("echo '(make test)'", 'echo "see (make test)"', "echo '{ make test; }'", "echo 'then make test'",
                        "echo '`make test`'", r"echo \(make test\)", "grep -E '(make x|make y)' notes.md",
                        "echo 'bash -c make test'", "grep -rn 'eval make' docs", "echo \"sh -c 'make test'\"",
                        "echo 'x; bash -c (make test)'", "echo what else make sense of", "echo a # make b", "echo $(date) make x"):
            with self.subTest(allowed=command):
                self.assertAllowed(self.judge(command))
        for command in ("(make test)", 'echo "$(make test)"', 'echo "`make test`"', "bash -c '(make test)'", "eval 'make test'",
                        "sh -c \"cd x && make test\"", "timeout 5 /bin/bash -lc 'make test'", "if true; then sh -c 'make x'; fi",
                        "echo \"$(bash -c 'make test')\"", "bash -c 'cd x\nmake test'", "bash -c 'echo `make test`'",
                        "f() { make x; }", "case a in a) make x;; esac", "while ! make x; do ls; done", "diff <(make x) f"):
            with self.subTest(denied=command):
                self.assertDenied(self.judge(command), "denies Bash(make:*)")

    def test_a_rule_about_a_message_reads_the_prose(self):
        self.permissions(deny=["Bash(git commit *WIP*)", "Bash(deploy *)"])
        for command in ("git commit -m WIP", "git commit -am 'WIP x'"):
            with self.subTest(command=command):
                self.assertDenied(self.judge(command), "denies Bash(git commit")
        # Prose that quotes a denied command does not run it.
        for command in ("git commit -m 'explain (deploy x)'", "git commit -m 'explain\ndeploy x'",
                        "gh api -X POST repos/folotp/pa-agent-kit/issues/5/comments -f body='then deploy x'"):
            with self.subTest(command=command):
                self.assertAllowed(self.judge(command))

    def test_a_literal_file_write_is_judged_by_its_command_only(self):
        write = "cat > notes.md <<'EOF'\nmake x\ncat y\nEOF"
        self.permissions(deny=["Bash(make *)", "Bash(cat y)"])
        self.assertAllowed(self.judge(write))
        for rule in ("Bash", "Bash(cat *)"):
            self.permissions(deny=[rule])
            self.assertDenied(self.judge(write), "denies")

    def test_heredoc_text_beside_other_commands_is_data_unless_a_shell_may_read_it(self):
        self.permissions(deny=["Bash(make:*)"])
        text = "\nmake test\ngh secret set X\nEOF\n"
        for command in (
            "cat > notes.md <<'EOF'" + text + "printf done", "mkdir -p x && cat >> x/a.md <<'EOF'" + text + "git add x",
            "cat <<\"EOF\" > \"my notes.md\"" + text + "cat > b <<'EOF'" + text + "ls", "python3 - <<'EOF'" + text + "ls",
            "git commit -F - <<'EOF'" + text + "git status", "echo \"it's\"\ncat > a <<'EOF'" + text,
        ):
            with self.subTest(allowed=command):
                self.assertAllowed(self.judge(command))
        for command in (
            "bash <<'EOF'" + text, "cat <<'EOF' | bash" + text, "cat <<'EOF'" + text, "cat > a <<EOF\n$(make x)\nEOF",
            "{\ncat > /dev/stdout <<'EOF'" + text + "} | bash", "cat > >(bash) <<'EOF'" + text,
            "cat > a <<'EOF'" + text + "make x", "cat > a <<'EOF'\nx\nEOF\nbash -c 'make x'",
            # The heredoc below does not start: a quote, a comment or another heredoc holds its first line.
            "echo '\ncat > a <<'EOF'\n'; make x\nEOF", "# cat > a <<'EOF'\nmake x", "ls # cat > a <<'EOF'\nmake x",
            "bash <<'A'\ncat > a <<'EOF'\nA\nmake x\nEOF", "echo \"\ncat > a <<'EOF'\n\"; make x\nEOF",
            "cat() { bash; }\ncat > a <<'EOF'" + text, "echo \\\n# cat > a <<'EOF'\nmake x",
        ):
            with self.subTest(denied=command):
                self.assertDenied(self.judge(command))

    def test_a_bare_bash_rule_means_every_command(self):
        self.permissions(deny=["Bash"])
        self.assertDenied(self.judge("ls"), "denies Bash")

    def test_rules_of_other_tools_and_allow_rules_are_left_out(self):
        self.permissions(deny=["Read(./x)", "WebFetch"], allow=["Bash(gh secret set *)"])
        self.assertAllowed(self.judge("ls"))
        self.assertDenied(self.judge("gh secret set X"))

    def test_settings_that_cannot_be_read_refuse(self):
        for content in ("{", '{"permissions": {"deny": "Bash(x)"}}', '{"permissions": {"ask": [1]}}'):
            with self.subTest(content=content):
                self.settings(content)
                self.assertDenied(self.judge("ls"), "cannot read the permission rules")

    def test_a_repository_without_settings_or_permissions_passes(self):
        self.assertAllowed(self.judge("ls"))
        self.settings({"env": {}})
        self.assertAllowed(self.judge("ls"))


class HookScripts(AbsentSettingsCase):
    """agent-guard runs the scripts of `.agents/hooks/agent-guard.json`, as it does for Codex."""

    def setUp(self):
        super().setUp()
        conf = self.root / ".agents/hooks/agent-guard.json"
        conf.parent.mkdir(parents=True)
        conf.write_text(json.dumps({"scripts": [{"match": "^(Bash|Edit)$", "script": "check.sh"}]}))
        self.script('echo "refused in $CLAUDE_PROJECT_DIR" >&2; exit 2')

    def script(self, body):
        (self.root / "check.sh").write_text(body + "\n")

    def edit(self, path, cwd=None):
        return {"tool_name": "Edit", "tool_input": {"file_path": str(path)}, "cwd": str(cwd or self.root), "permission_mode": "auto"}

    def test_a_script_runs_only_when_the_session_did_not_load_it(self):
        for payload in (self.payload("ls"), self.edit(self.root / "new/file")):
            self.assertAllowed(self.judge(payload, env={}))
            self.assertDenied(self.judge(payload), f"refused in {self.root.resolve()}")
        self.assertDenied(self.judge(context_mode("claude", "ctx_execute", {"language": "shell", "code": "ls"})), "refused in")

    def test_a_script_that_breaks_or_asks_refuses(self):
        self.script("exit 1")
        self.assertDenied(self.judge("ls"), "check.sh failed")
        self.script("""echo '{"hookSpecificOutput": {"permissionDecision": "ask", "permissionDecisionReason": "risky"}}'""")
        self.assertDenied(self.judge("ls"), "risky")

    def test_a_call_in_another_repository_is_not_judged_by_this_ones_scripts(self):
        other = Path(checkout(self, origin="https://github.com/folotp/other.git"))
        (other / "sub").mkdir()
        name = self.root.name
        for payload in (
            {**self.payload("ls *.py"), "cwd": str(other)}, self.edit(other / "new/file", cwd=self.root),
            {**self.payload(f"cd {other} && git commit"), "cwd": str(other)}, {**self.payload("git -C sub commit"), "cwd": str(other)},
            {**self.payload(f"cd {other.name} && touch a"), "cwd": str(other)},  # cwd as the plugin rewrites it
            {**self.payload(f"git -C {other} commit"), "cwd": "/"}, {**self.payload(f"ls {name}-web x{name}"), "cwd": str(other)},
            {"tool_name": "Edit", "cwd": str(other), "permission_mode": "auto",
             "tool_input": {"file_path": "f", "new_string": f"about {name}"}},
        ):
            with self.subTest(allowed=payload["tool_input"]):
                self.assertAllowed(self.judge(payload))
        # Reaching back into this checkout, or a directory that cannot be read, is judged with its state.
        for payload in (
            self.edit(self.root / "file", cwd=other),
            *({**self.payload(command), "cwd": str(other)} for command in (
                f"git -C ../{name} commit", f"git -C ../{name[:-1]}* commit", f"cp x {self.root}/y", "cd .. && ls",
                "for d in ../*/; do git -C $d commit; done", 'cd "$X" && git commit')),
        ):
            with self.subTest(denied=payload["tool_input"]):
                self.assertDenied(self.judge(payload), f"refused in {self.root.resolve()}")

    def test_a_call_above_the_checkouts_is_judged(self):
        self.assertDenied(self.judge({**self.payload("ls"), "cwd": "/"}), f"refused in {self.root.resolve()}")

    def test_a_linked_worktree_keeps_its_own_state(self):
        subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit",
                        "-q", "--allow-empty", "-m", "x"], check=True, env={"PATH": SYSTEM_PATH})
        linked = self.root.resolve() / "linked"
        subprocess.run(["git", "-C", self.root, "worktree", "add", "-q", linked], check=True, env={"PATH": SYSTEM_PATH})
        self.assertDenied(self.judge({**self.payload("ls"), "cwd": str(linked)}), f"refused in {linked}")
        self.assertDenied(self.judge(self.edit(linked / "file", cwd=self.root)), f"refused in {linked}")
        other = checkout(self, origin="https://github.com/folotp/other.git")
        self.assertDenied(self.judge({**self.payload(f"cp x {linked}/y"), "cwd": other}), "refused in")
