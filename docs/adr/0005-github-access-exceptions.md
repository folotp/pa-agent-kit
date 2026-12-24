# 0005 — GitHub access: gaps closed and exceptions left

- **Status:** Proposed. It becomes Accepted, in the pull request that adds it, once PA
  has decided [#411](https://github.com/folotp/pa-agent-kit/issues/411) and
  [#413](https://github.com/folotp/pa-agent-kit/issues/413) ([Awaiting PA](#awaiting-pa))
- **Date:** 2026-12-23
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record
- **Amends:** [0003](0003-same-behavior-in-every-client-and-session-kind.md): its
  tables of exceptions and tracked differences, and what counts as a cloud session

## Context and problem statement

[0003](0003-same-behavior-in-every-client-and-session-kind.md) listed three
differences in GitHub access as defects: the bot identities and `github-read`
needed App keys on the Mac (X1), owner operations needed a Keychain prompt (X2),
and a cloud session could not publish upstream (X3).
[Harness ADR 0007](../../harness/docs/adr/0007-github-access-identities-and-approvals.md)
replaces that design: every session acts as the agent account `folotp-agent`
through the login its client already has.

The new design closes the three defects. It also meets limits that the vendors
set. 0003 allows a difference only when PA approved it and a record lists it, so
this record does that.

## Decision drivers

- 0003's rule: each difference is an approved exception or an open issue.
- PA's decisions of 2026-12-14 in harness ADR 0007, which this record applies and
  does not reopen.
- An exception names the smallest scope that is true, and the event that ends it.

## Considered options

1. **Record the exceptions here and keep the tables in 0003.** One place shows
   every current difference; this record holds the reasons.
2. **Record them in harness ADR 0007 only.** 0003 would keep three rows that no
   longer hold, and its reader would miss the new exceptions.
3. **Work around the vendor's limits**, with a relay for GraphQL or without the
   guard's hook. Harness ADR 0007 set both aside.

## Decision outcome

**Chosen option: 1**, because a reader of 0003 must find every current difference
in one place.

### Rows removed

| ID | What replaced the difference |
|---|---|
| X1 | Every session uses its own GitHub login, as `folotp-agent`. No session needs an App key (#308) |
| X2 | No owner token exists. What only PA may do, PA does on GitHub; the agent prepares the link or asks (#305, #308) |
| X3 | PA posts upstream from a link that the agent prepares, in every session kind (#306, #265) |

### Exceptions PA approved

PA approved both on 2026-12-14, with harness ADR 0007.

**X16. GraphQL-only operations are unavailable in a Claude Code cloud session.**

- *What differs.* Anthropic's GitHub proxy refuses every GraphQL request, whatever
  the credential. It affects what GitHub offers in GraphQL only: discussions, issue
  statuses and fields, the editors of an issue, linked branches, resolving a review
  thread, and the many `gh pr` and `gh issue` subcommands that use GraphQL.
- *What limits it.* Harness code uses REST wherever REST exists, in every client, so
  no other path forks. The same command behaves the same everywhere, or stops there
  with a message that names this exception.
- *What an agent does there instead.* It uses `gh api` with a REST path. For a
  GraphQL-only operation it stops, changes nothing, and hands the step to a local
  session. The commands of issue triage are such a case
  ([harness ADR 0001](../../harness/docs/adr/0001-issue-triage-and-state-machine.md),
  "the GraphQL limit").
- *Exit condition.* Anthropic's proxy allows GraphQL.

**X17. `/steward` and `/ship` do not run in a local Claude Code session.**

- *What differs.* Both refuse to start where the repository sets a hook on shell
  commands. The guard is that hook in every repository that uses the core, and PA
  chose to keep it.
- *What an agent does there instead.* It follows the PR in the session. A cloud
  session has the platform's own PR watch.
- *Exit condition.* `/steward` accepts a hook that only denies, or the guard needs no
  Claude Code shell matcher. The second is not met: after its trim (#303) the guard
  still needs that matcher. The probe (G6) is to be run again on a PR that the agent
  account opened with plain `gh`.

### Cloud session kinds

A cloud session is a session of Claude Code cloud, of Codex Cloud, or of an
Antigravity remote agent. PA's plan does not include Antigravity remote agents
(harness ADR 0007, G4), so nothing is configured or proven there. The rule of 0003
applies to them from the day PA uses them.

### Differences that stay defects

These are not exceptions. Each stays in 0003's tracked table until its issue removes
it, or until PA approves it in a later record.

- **X18. Antigravity has no rendered permission rules** for the GitHub policy. The
  guard and the git hooks do apply there. Antigravity keeps such rules in the app's own
  state, not in a committed file
  ([#401](https://github.com/folotp/pa-agent-kit/issues/401)), and PA postponed the
  Antigravity session on 2026-12-23
  ([#304](https://github.com/folotp/pa-agent-kit/issues/304)).
- **X19 and X20. Two more limits of a Claude Code cloud session.** See the next
  section.

### Awaiting PA

**PA has not decided these two. Nothing here is approved.**

**X19.** Claude Code's cloud proxy also refuses two of the 18 REST reads of `github-read`,
although the account may read both
([#411](https://github.com/folotp/pa-agent-kit/issues/411)):

| Operation | Used for |
|---|---|
| `user` (`GET /users/{login}`) | The numeric ID of a machine identity, in issue triage |
| `repo-variable` (`GET /repos/{owner}/{repo}/actions/variables/{name}`) | The variable that pauses issue triage |

X16 does not cover them, because they are REST. Triage does not run in such a session
either way: its other reads are GraphQL-only.

**X20.** A Claude Code cloud session reaches only the repositories attached to it, where
a local session and a Codex Cloud task reach every repository of the agent account
([#413](https://github.com/folotp/pa-agent-kit/issues/413)). Harness ADR 0007 names it
among its accepted trade-offs, but not among the exceptions for 0003. An agent that
needs another repository asks PA to attach it.

| If PA | Then, in this pull request |
|---|---|
| accepts a limit (recommended for both) | Its row moves to 0003's approved table, and it joins 'Exceptions PA approved' here. Exit condition of X19: Anthropic's proxy allows both reads. Of X20: a session can reach every repository of the connected account |
| does not accept it | Its row stays tracked in 0003, and its issue says what comes next |

Either way, PA's decisions then replace this section and the status becomes Accepted.

### Positive consequences

- No difference in GitHub access depends on the Mac being on.
- Each remaining difference comes from a vendor's limit or from a protection PA chose,
  and each has an exit condition or an open issue.

### Negative consequences and accepted trade-offs

- Issue triage, discussions and the native issue status need a local session, or
  Codex Cloud, whose connection allows GraphQL.

## Links

- Design: [harness ADR 0007](../../harness/docs/adr/0007-github-access-identities-and-approvals.md),
  "Effects on existing records" and "`/steward` and the guard"
- How a session reaches GitHub: [the GitHub access guide](../../harness/github-access.md)
- Issues: #298, #310, #411, #413, #304, #401, #254, #262
