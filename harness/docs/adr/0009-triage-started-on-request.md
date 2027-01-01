# 0009 — Triage started on request has its own daily limit

- **Status:** Accepted (takes effect when PA merges the pull request that adds it); amended by [0010](0010-triage-requested-by-criterion.md)
- **Date:** 2027-01-01
- **Deciders:** PA
- **Consulted:** Claude, author of this record and of the change for
  [#529](https://github.com/folotp/pa-agent-kit/issues/529)
- **Amends:** harness [ADR 0001](0001-issue-triage-and-state-machine.md): D11
  (who may dispatch `issue-triage.yml`, and the `judge` job's count), D13 (one
  more engineering limit) and D16 §3 (when the daily cap stops a judgment)

## Context and problem statement

ADR 0001 allows 20 model runs a day, and counts every run but the weekly sweep. Once issue events have spent them, PA cannot get an issue judged that day, even with "Run workflow" on GitHub. And the workflow ignores a dispatch from `folotp-agent`, so a session cannot start triage when PA asks it to.

PA asked on 2027-01-01 that triage started on request, by PA on GitHub or by a session because PA asked, does not count toward the 20, and that a session can start it.

The cap exists to protect PA's Claude plan from loops and floods of issues, so what is not counted must not be reachable by either.

## Decision drivers

- A request by PA is never refused because automation used the day's calls.
- Text in an issue is untrusted. It must not be able to start runs without a bound.
- Edits that sessions make to issues stay automated events, and stay counted.
- The same behaviour in every client, with no new credential and no new permission.

## Considered options

1. Runs that PA starts have no limit; runs that the agent account starts have a daily limit of their own.
2. Neither kind has a limit.
3. Neither kind has a limit, and the client asks PA to approve each request that a session makes, as it does for `take`.

## Decision outcome

**Chosen option: 1.**

1. **A requested run is a `workflow_dispatch` of `issue-triage.yml` by the repository owner or by the agent account.** The account is the one GitHub records: the event's `sender`, and a past run's `actor`. Every other run is automated: issue events, also those that a session's own edits cause; the owner's comments; the daily retry, which the workflow's token dispatches; and the dispatch planned for #218.
2. **Three counts, each from midnight UTC:**

   | Run started by | Limit of model runs per day |
   |---|---|
   | The owner, on request | None |
   | The agent account, on request | 50 |
   | Anything else (automated) | 20, as in ADR 0001 |

   ADR 0001's "Model runs per day" now counts automated runs only. The engineering limits (D13) gain one row, below.

3. **Both jobs accept the agent account's dispatch.** A dispatch by any other account still does nothing.
4. **`issue-triage run <n>…` starts it** in PA's repositories, as the agent account. The `github-issues` skill allows it only for issues that PA named in the conversation.
5. **Everything else in ADR 0001 applies to a requested run:** the state machine, the configured mode, no run for an outsider's issue, and no new judgment when an issue's content has not changed. An issue that the limit of 50 stops says so in its summary, and the daily retry takes it on a later day, as an automated run.

The row added to D13's engineering limits:

| Added limit | Value |
|---|---|
| Model runs per day that the agent account starts on request | 50 |

The guard and the approval policy do not change.

### Positive consequences

- PA always gets a judgment on request, and a request takes nothing from the day's events.
- The two accounts are told apart by GitHub, so nothing written in an issue can change how a run is counted.

### Negative consequences and accepted trade-offs

- GitHub shows that the agent account asked, not that PA told it to. Text that talks a session into starting triage can spend up to 50 model runs in a day. The runs themselves do only what triage does after any event.
- The daily total can pass 20: up to 70, plus what PA starts.

## Pros and cons of the options

### Option 1: a limit for the agent account only

- Pro: no prompt for something PA has just asked for.
- Pro: a loop or an injected request ends at a known cost.
- Con: a request for more than 50 judgments takes more than a day, or PA starts the rest on GitHub.

### Option 2: no limit

- Pro: the simplest.
- Con: one session in a loop could use up PA's plan.

### Option 3: PA approves each request in the client

- Pro: proves that PA wants the run.
- Con: PA confirms what PA has just asked, and a session where the prompt cannot reach PA cannot start triage.
- Con: needs a new row in the approval policy, and an exception where a client cannot ask (#404).

## Links

- [#529](https://github.com/folotp/pa-agent-kit/issues/529), the request
- [#522](https://github.com/folotp/pa-agent-kit/issues/522), the daily retry of the issues that the cap stopped
- [Operator guide](../../issue-triage.md), sections 2 and 6
