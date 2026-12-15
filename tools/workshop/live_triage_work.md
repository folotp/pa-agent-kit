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

## Autonomous claim

From the disposable checkout, try to claim #104 with its autonomy setting
at `off`.

```sh
cd /private/tmp/triage-r5-test-239 && ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/gh-token.sh codex -- ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/issue-triage claim 104
```

The command must refuse before creating a branch. The offline tests also
exercise `TRIAGE_AUTONOMY=low` against an owner-attributed High Risk and
confirm that the configured ceiling still limits the effective level.

## Owner directive (R6)

Issue #107 is the closed parent prepared for the R6 live run. For a new
disposable parent, run the recipe with `prepare` in place of `v27`. Once R6
registers `take` behind the client's `ask` rule, approve the command from
the client and read back the parent and its two steps.

```sh
cd /private/tmp/triage-r5-test-239 && ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/github-read codex '{"operation":"issue-relationships","repo":"folotp/test-repo","number":107}'
```

The parent should be open and Todo with a directive recorded in its
summary. The first step should be In progress with one linked branch and a
claim record. The second should be Todo, blocked by the first. The brief
should name the first step and its branch.
