# 0008 — GitHub closures and Actions log text in cloud sessions

- **Status:** Accepted; row X23 narrowed to PRs and deletions by [0010](0010-pas-yes-in-chat-closes-an-issue.md)
- **Date:** 2026-12-28
- **Deciders:** PA (repository owner)
- **Amends:** [0003](0003-same-behavior-in-every-client-and-session-kind.md), approved exceptions X23 and X24

## Context

The guard checks who opened an issue or PR before letting an agent close it.
Closing another author's item normally needs PA's approval. In Claude Code
cloud, a rendered permission rule can reach PA, but the guard treats its own
content-dependent approval checks as unattended. GA12 observed the refusal for
an issue PA opened, and PA closed the issue on GitHub. The refusal was observed
after a second repository was attached. The unattended check also applies to
one-repository sessions.

GA12 found that Codex Cloud could read failed Actions run and job results,
while the log download failed. The GitHub CLI could exit successfully with
empty output for both the failed run and the failed job.

## Decision

| Row | What is missing | Session | What happens instead | Exit condition |
|---|---|---|---|---|
| X23 | A prompt from the guard to close an issue or PR opened by PA or another non-agent author | Claude Code cloud, including a single attached repository | The guard refuses the closure and PA closes the item on GitHub | PA approves retiring the exception after a live one-repository cloud test proves that the guard can prompt for the named item and enforce PA's answer |
| X24 | Failed GitHub Actions log text is unavailable | Codex Cloud | Read run and job results in Codex Cloud. Use a local session for the failed log text | Codex Cloud can download log text |

PA approved X23 on 2026-12-28. It applies to closures that require an
author-based approval. The agent can still close its own items through REST,
subject to the usual checks. This decision requires no guard or approval feature.

PA approved X24 on 2026-12-28. An empty successful answer is reported as
missing log text. Run and job results still show the failing steps.

## Links

- [PA's decision on #493](https://github.com/folotp/pa-agent-kit/issues/493)
- [PA's decision on #497](https://github.com/folotp/pa-agent-kit/issues/497)
- [Harness ADR 0007](../../harness/docs/adr/0007-github-access-identities-and-approvals.md)
