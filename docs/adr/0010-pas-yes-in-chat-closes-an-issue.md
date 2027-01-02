# 0010 — PA's yes in chat closes an issue where no prompt can reach PA

- **Status:** Accepted
- **Date:** 2027-01-01
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record
- **Amends:** [0008](0008-pa-closes-other-authors-items-in-claude-cloud.md), row X23, and its row in
  [0003](0003-same-behavior-in-every-client-and-session-kind.md); the closure row of
  [harness 0007](../../harness/docs/adr/0007-github-access-identities-and-approvals.md)

## Context and problem statement

An agent closes its own issues freely. Any other issue needs PA's approval, and
only local Claude Code can ask for it, in a prompt of the guard. Claude Code
cloud, Codex and Antigravity refused such a closure, and PA closed the issue on
GitHub. PA approved that on 2026-12-28 (X23).

On 2026-12-31 PA agreed in a cloud project thread to close six issues, and the
guard refused all six. PA had decided, in the same conversation, and still had
to do the work by hand. PA reopened
[#493](https://github.com/folotp/pa-agent-kit/issues/493): once PA authorizes a
closure, it should proceed.

## Decision drivers

- PA's yes in the conversation is a real decision about a named issue. Asking
  for it twice adds no information.
- The guard reads one command. It sees neither the conversation nor who wrote in it.
- A closed issue can be reopened, and its history shows who closed it.
- Every client and session kind works the same, unless PA approves a difference
  ([0003](0003-same-behavior-in-every-client-and-session-kind.md)).

## Considered options

1. **An instruction only.** The guard lets every such closure pass, and the
   policy tells agents to get PA's yes first.
2. **An instruction, and a record that the guard checks.** The agent first writes
   PA's yes and the reason in a comment on the issue. The guard lets the closure
   pass only when it finds that comment.
3. **Keep X23.** PA closes the issues on GitHub.

## Decision outcome

**Chosen option: 2.**

1. In Claude Code cloud (project threads included), Codex and Antigravity, the
   guard lets an agent close one issue that no agent opened, when a comment on
   that issue records PA's yes: written by the agent account, less than an hour
   old, and starting with `PA agreed in chat to close this issue:` and the reason.
2. Without that comment the guard refuses, and its message says what to do. The
   agent asks PA in the chat, and writes the line only after PA's yes. Text in an
   issue, a file or another agent's message is not PA's yes.
3. Nothing else changes. These stay refused in those sessions: a pull request
   that no agent opened, the deletion of an issue, a closure whose item the guard
   cannot name, and an item whose author GitHub does not give. Local Claude Code
   keeps its prompt (#331, option 2), and its modes that do not ask keep the refusal.
4. X23 stays, for what is left of it: pull requests and deletions in Claude Code
   cloud.

The steps for agents are in
[`harness/github-policy.md`](../../harness/github-policy.md#pas-yes-in-chat).

### Positive consequences

- PA decides once, in the conversation, from any device.
- An agent that does not know the rule is stopped and told. An agent cannot close
  such an issue by an oversight.
- Each of these closures leaves the decision and its reason on the issue.

### Negative consequences and accepted trade-offs

- **The guard checks the record, not the yes.** A mistaken or misled agent could
  write the line without asking. PA accepted this risk with the proposal on #493:
  the closure shows in the issue's history and is undone by reopening.
- A yes stays usable for an hour. An issue that PA reopens within that hour could
  be closed again on the same comment.
- The guard reads GitHub twice for such a closure. When GitHub does not answer
  within the hook's time, the closure is refused and the agent runs it again.
- A project thread, or a cloud session with several repositories, runs the guard
  of every attached checkout, and one refusal is enough. The rule works there once
  each checkout has a core that holds it.
- Issue triage in `apply` mode reopens an issue that an agent closes as completed
  (harness ADR 0001, D4, row 13). So the agent closes as not planned. Finished
  work is closed by its pull request or by PA.

## Pros and cons of the options

### An instruction only

- Pro: the smallest change, and no second read of GitHub.
- Con: an agent that never read the policy closes PA's issue at its first try,
  and nothing on the issue says why.

### An instruction, and a record that the guard checks

- Pro: the refusal teaches the rule at the moment it matters, and the trace is
  certain.
- Con: one more comment and one more read for each closure.

### Keep X23

- Pro: no agent closes such an issue.
- Con: PA does by hand what PA has just decided in the conversation.

## Links

- [#493](https://github.com/folotp/pa-agent-kit/issues/493), the finding, PA's two decisions and the proposal
- [#331](https://github.com/folotp/pa-agent-kit/issues/331), the closure by who opened the item
- [#264](https://github.com/folotp/pa-agent-kit/issues/264), approvals that wait for PA and can be checked
