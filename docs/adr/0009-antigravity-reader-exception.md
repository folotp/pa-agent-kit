# 0009 — The fixed reader has no login in sandboxed Antigravity: approved exception

- **Status:** Accepted
- **Date:** 2026-12-30
- **Deciders:** PA (repository owner)
- **Amends:** [0003](0003-same-behavior-in-every-client-and-session-kind.md), approved exception X25

## Context

In sandboxed Antigravity, the connected GitHub plugin gives the agent account's
login to a `gh` command that Antigravity runs itself. A live run on 2026-12-30,
with bypass disabled, showed:

| Call | Exit | Result |
|---|---|---|
| `gh api user --jq .login` | 0 | `folotp-agent` |
| `sh -c 'gh api user --jq .login'` | 4 | `gh` reports no login |
| `github-read`, a repository read | 1 | No GitHub credential |

A process that a shell or a script starts gets no login, so the fixed reader,
which starts `gh api` from Python, cannot read. Antigravity documents a separate
sandbox for a plugin's trusted command-line tool. Its
[permission documentation](https://antigravity.google/docs/permissions/)
describes no way to make a repository script such a tool.

PA could add an Antigravity rule that runs the reader outside the sandbox
without asking. That rule would cover the command in every project, whatever the
script then holds, including after an agent has edited it.

## Decision

| Row | What is missing | Session | What happens instead | Exit condition |
|---|---|---|---|---|
| X25 | `github-read` has no GitHub login | Antigravity local, sandboxed | Read with a `gh api` GET request that the agent runs directly | Antigravity gives the plugin's login to the reader, and the reader passes a live repository read inside the sandbox |

PA approved X25 on 2026-12-30. No Antigravity permission rule is added.

A direct `gh api` call can also write, unlike the reader's fixed operations. The
guard and the agent account's access are what limit it, as for every other
direct `gh` call.

## Links

- [PA's decision and the live run on #499](https://github.com/folotp/pa-agent-kit/issues/499)
- [Antigravity sandbox and the fixed reader](../../harness/github-access.md#antigravity-sandbox-and-the-fixed-reader)
- [0006](0006-antigravity-permission-rules-exception.md): Antigravity has no committed permission rules
