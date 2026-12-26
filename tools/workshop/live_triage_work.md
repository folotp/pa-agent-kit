# Verify R5 on the disposable repository

Run by hand from a checkout of `folotp/test-repo` whose `gh` is signed in as
the agent account. Run from the test repository so the linked-branch writes stay
in the current checkout's repository. The commands below use the R5
worktree and the disposable verification checkout from this session.

## V27

```sh
cd /private/tmp/triage-r5-test-239 && python3 -B ~/Developer/Worktrees/pa-agent-kit/triage-r5/tools/workshop/live_triage_work.py v27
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
cd /private/tmp/triage-r5-test-239 && ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/issue-triage claim 104
```

The command must refuse before creating a branch. The offline tests also
exercise `TRIAGE_AUTONOMY=low` against an owner-attributed High Risk and
confirm that the configured ceiling still limits the effective level.

## Owner directive (R6)

Issue #107 is the closed parent prepared for the R6 live run. For a new
disposable parent, run the recipe with `prepare` in place of `v27`. Once R6
registers `take` behind the client's `ask` rule, approve the command from
the client and read back the parent and its two steps.

The command names no repository: run it from a clone of test-repo that no
other session uses, through a `harness` link to the branch under test. Tell
PA what the prompt will do before it appears. On a closed parent, the
command is `harness/issue-triage take 107 --reopen`.

```sh
cd /private/tmp/triage-r5-test-239 && ~/Developer/Worktrees/pa-agent-kit/triage-r5/harness/github-read '{"operation":"issue-relationships","repo":"folotp/test-repo","number":107}'
```

The parent should be open and Todo with a directive recorded in its
summary. The first step should be In progress with one linked branch and a
claim record. The second should be Todo, blocked by the first. The brief
should name the first step and its branch, in at most 40 lines. Run the same
command again: it should refuse because the first step is claimed, and the
parent should still have two steps.

R6 ran this on 2026-12-26. The first run made both steps and stopped at a
link that GitHub showed a moment late, which the read-backs now wait for. The
second run found both steps and claimed #133. The third refused.

## Reservation recovery (#317)

Replays a claim transition's reservation on an existing managed issue of the
test repository (`TRIAGE_RECOVER_ISSUE`, default #104). The issue needs no
claim, since an unclaimed issue's transitions reserve the same way, and each
step is a fresh run with its own read budget. The holder wins the
reservation. A rival is refused while the lease runs. The holder then leaves
a stop marker, and two concurrent adopters contend for `-recovery-1`:
exactly one must win. The winner's fence saves the issue's summary. The
optional argument records the chain read as a fixture.

```sh
cd <checkout of folotp/test-repo> && TRIAGE_RECOVER_ISSUE=106 python3 -B ~/Developer/Worktrees/pa-agent-kit/triage-317/tools/workshop/live_triage_work.py recover tests/fixtures/issue_triage/reservation_chain/live-317.json
```

The chain is keyed by the issue's claim snapshot, so a second replay on the
same issue meets the first one's chain. Use another issue, or wait for the
lease to end.

The first run, on #104 (2026-12-21), found a defect: both adopters built
the same intent commit in the same second, because git names a commit by its
content. Each then read the winner's ref as its own lost-response win. The
fence stopped the loser at its first save, but the election had failed. The
intent now carries a nonce. The rerun on #106 refused the rival during the
lease, wrote the stop marker, and refused one adopter with "active
transition" while the other adopted `-recovery-1`. GitHub's commit date read
3 s behind the local clock. `tests/fixtures/issue_triage/reservation_chain/live-317.json`
is that run's chain, replayed by `LiveReservationChainTests`.

An interrupted `release` and a resumed failing `complete` need a live claim.
Making one needs PA's scheduling on a disposable issue, or an autonomy that
allows it, so those two cases are proven offline (AT-CD-19, AT-CD-20).
