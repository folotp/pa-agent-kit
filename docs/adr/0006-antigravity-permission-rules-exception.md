# 0006 — Antigravity has no committed permission rules: approved exception

- **Status:** Accepted
- **Date:** 2026-12-26
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record
- **Amends:** [0003](0003-same-behavior-in-every-client-and-session-kind.md): row X18
  moves from its tracked differences to its approved exceptions, and row X21
  (#450) joins the tracked differences;
  [0005](0005-github-access-exceptions.md): X18 is no longer "A difference that
  stays a defect"

## Context and problem statement

[Harness ADR 0007](../../harness/docs/adr/0007-github-access-identities-and-approvals.md)
renders one GitHub policy into each client's own permission rules, committed to the
repository. Probe G9 found that Antigravity keeps project permission rules in the
app's local state (`~/.gemini/config/projects/`), not in any committed file, and that
its `PreToolUse` hooks fail open on execution errors, timeouts and invalid JSON
([#401](https://github.com/folotp/pa-agent-kit/issues/401)).
[0005](0005-github-access-exceptions.md) listed the missing rules as row X18, a
defect until PA approved it in a later record. This is that record.

## Decision drivers

- [0003](0003-same-behavior-in-every-client-and-session-kind.md): each difference is
  an approved exception or an open issue, and only PA approves an exception.
- The limit is the vendor's: nothing the repository commits can load a permission
  rule in Antigravity.
- #401 blocked the closing session of the GitHub access work
  ([#312](https://github.com/folotp/pa-agent-kit/issues/312)).

## Considered options

1. **Approve an exception.** The guard and the git hooks stay the only protection in
   Antigravity.
2. **Keep it a defect.** #401 stays open and keeps blocking #312.

Neither option changes what happens when the hook itself fails: the command runs.

## Decision outcome

**Chosen option: 1.** PA approved it on 2026-12-26.

**X18. Antigravity has no permission rules that the repository can commit.**

- *What differs.* No `ask` or `deny` rule of the GitHub policy is rendered for
  Antigravity. The guard and the git hooks are the only protection in that client.
- *What happens instead.* An action that would ask PA elsewhere (a release tag, a
  publication, a move of `stable`, closing an issue that the agent did not open, a
  push of a workflow file) is refused. The agent follows
  [When an ask cannot reach PA](../../harness/github-policy.md#when-an-ask-cannot-reach-pa),
  which queues the request for PA.
- *The limit PA accepted.* If the hook crashes or times out, the command runs.
- *Exit condition.* Antigravity loads `ask` and `deny` rules from a file that the
  repository commits, and the policy is rendered into it. A prompt raised by the
  guard itself (`force_ask`) can be looked at with
  [#404](https://github.com/folotp/pa-agent-kit/issues/404).

### What this exception does not cover

The approval is about the guard's refusals in Antigravity's shell tool.

- context-mode's code-running tools, which Antigravity calls through `call_mcp_tool`,
  skip the guard's shell policy. That is a defect, row X21 of 0003:
  [#450](https://github.com/folotp/pa-agent-kit/issues/450), under
  [#262](https://github.com/folotp/pa-agent-kit/issues/262).
- `issue-triage take` and `migrate` are not built yet, and the guard does not refuse
  them today. Their refusal in Antigravity belongs to
  [harness ADR 0001](../../harness/docs/adr/0001-issue-triage-and-state-machine.md),
  D11, and to [#240](https://github.com/folotp/pa-agent-kit/issues/240), which adds it.

## Evidence

On 2026-12-26, `harness/guard antigravity` was given payloads for the shell tool, on
`main` at `a1344df`; nothing was executed. It refused the sampled forms of each action
named above: REST writes to a workflow file, closing and deleting an issue that the
agent did not open, the release tag script and tag pushes, the `stable` script, and
the publication script and commands. It allowed the closure of an issue that the agent
had opened, as the policy does in every client. A `git push` that changes a workflow
file is refused by the `pre-push` hook, not by the guard
([what carries each form](../../harness/github-policy.md#what-carries-each-form)).
These are offline checks of the guard, not a live Antigravity session.

### Positive consequences

- The record says what protects an Antigravity session, and what does not.
- #401 closes and no longer blocks #312.

### Negative consequences and accepted trade-offs

- In Antigravity, PA gets no prompt: a refused action waits in the issue queue.
- A hook that fails lets the command run. Server-side rulesets still apply in
  `pa-agent-kit`; the private repositories have none (harness ADR 0007, decision 2).

## Links

- [0003](0003-same-behavior-in-every-client-and-session-kind.md),
  [0005](0005-github-access-exceptions.md)
- [Harness ADR 0007](../../harness/docs/adr/0007-github-access-identities-and-approvals.md),
  probe G9
- Issues: #298, #304, #401, #312, #404, #450
