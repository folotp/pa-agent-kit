# 0004 — Independent Normal-tier review with Codex subagents

- **Status:** Accepted
- **Date:** 2026-12-22
- **Deciders:** PA (repository owner)
- **Amends:** [0003](0003-same-behavior-in-every-client-and-session-kind.md), by recording the shared Normal-tier Codex review binding

## Context and problem statement

[Probe F321](../../harness/docs/adr/0007-github-access-identities-and-approvals.md#f321-independent-review-in-codex-cloud)
found that the standalone Codex CLI in a managed Cloud task failed with HTTP
401 after filesystem approval. A GitHub-hosted Codex reviewer returned a
verdict on a draft PR through the separate PR review step. The proposed Cloud
exception would have handed the independent diff review to an authenticated
session outside the task.

[Issue #352](https://github.com/folotp/pa-agent-kit/issues/352) tested a fresh
built-in subagent in Cloud and on local macOS against the same clean committed
PR #351 diff, from base `f9e6663c5668761f47776e5a44a14a1960af00e0` to head
`73ceecc76eb6123b85efa443dcabdd14c03943dd`. Both verified the pinned checkout
and independently reported the P1 conflict with ADR 0003 exception X7: the
proposed wording required post-merge cleanup of Cloud feature worktrees that
do not persist. The [earlier Claude Code review](https://github.com/folotp/pa-agent-kit/pull/351#issuecomment-7903173344)
found the same issue.

## Decision drivers

- Use one reproducible Codex procedure locally and in Cloud.
- Require an independent verdict for the pinned final diff.
- Preserve the separate GitHub PR review.

## Considered options

1. Use a fresh built-in Codex subagent in both session kinds. This avoids an
   extra handoff and depends on the session exposing built-in delegation.
2. Use the standalone local Codex reviewer and hand Cloud work off to an
   authenticated session. This retains the existing CLI path and requires
   coordinating an extra session for Cloud work.
3. Wait for standalone CLI authentication in Cloud. This retains one CLI
   binding and leaves affected Cloud reviews unverified in the meantime.

## Decision outcome

Use a fresh built-in Codex subagent for Normal-tier independent review in
both local and Cloud Codex sessions. Give it a clean checkout at the pinned
head and the verified PR base, without the implementation conversation.
Record the reviewed SHAs and verdict in the PR and fix or answer findings.
The [review runbook](../protected-main.md#codex-normal-tier-review) defines
the authenticated fallback when delegation is unavailable.

### Positive consequences

- Both session kinds can produce the same review evidence on the final diff.
- GitHub PR review remains a separate check.

### Negative consequences and accepted trade-offs

- A client without delegation needs an authenticated fallback reviewer.
- A changed final diff needs a fresh independent review.
