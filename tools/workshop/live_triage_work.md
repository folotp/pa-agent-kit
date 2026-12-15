# Verify R5 on the disposable repository

Run by hand from a checkout of `folotp/test-repo` with the Codex App
installed. Run from the test repository so the linked-branch writes stay
in the current checkout's repository. The commands below use the R5
worktree and the disposable verification checkout from this session.

## V27

```sh
cd /private/tmp/triage-r5-test-239 && ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/gh-token.sh codex -- python3 -B ~/Developer/Worktrees/pa-agent-kit/triage-r5/tools/workshop/live_triage_work.py v27
```

Two callers send the same issue, base OID and derived branch name.
Exactly one response must contain the new linked branch. The other may
return HTTP 200 with `linkedBranch: null`. Read the issue's Development
links and require exactly one branch with that name. Issue #102 returned
one named link, one null link and a read-back of `issue-102` alone.

## Owner directive

```sh
cd /private/tmp/triage-r5-test-239 && ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/gh-token.sh codex -- python3 -B ~/Developer/Worktrees/pa-agent-kit/triage-r5/tools/workshop/live_triage_work.py prepare
```

The recipe prints the closed parent's number. Issue #103 was the parent
for this session. Substitute the printed number for a new run.

```sh
cd /private/tmp/triage-r5-test-239 && ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/gh-token.sh codex -- ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/issue-triage take 103
cd /private/tmp/triage-r5-test-239 && ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/github-read codex '{"operation":"issue-relationships","repo":"folotp/test-repo","number":103}'
```

At the one prompt, PA confirms reopening, scheduling and claiming with
`yes`. Read back the parent and the two steps. The parent is open and Todo,
and its summary records the directive. The first step is In progress, with
one linked branch and a claim record. The second step is Todo, blocked by the
first. The brief names the first step and its branch.

To test the autonomous refusal at the test repository's `off` setting,
release the first step, then run `claim` on that step. The command must stop
before it creates another branch. The offline tests additionally exercise
`TRIAGE_AUTONOMY=low` against an owner-attributed High Risk, and demonstrate
that raising the variable permits a claim only within the reviewed ceiling.
