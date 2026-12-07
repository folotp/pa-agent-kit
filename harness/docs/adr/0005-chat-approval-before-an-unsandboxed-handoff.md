# 0005 — PA's chat approval before an unsandboxed handoff

- **Status:** Accepted
- **Date:** 2026-12-07
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record; Codex, reviewer of
  [#207](https://github.com/folotp/pa-agent-kit/pull/207)
- **Amends:** [0004](0004-branch-and-worktree-cleanup-without-pas-terminal.md),
  decision 2 (the agent runs the handoff itself) and the consequence that PA
  approves prompts instead of typing commands.

## Context and problem statement

ADR 0004, decision 2, lets the agent run an ending's `next:` command itself,
with the sandbox off for one call, and says PA only answers the permission
prompt. The first live run after #204 showed two problems with relying on that
prompt:

- In auto mode a classifier, not PA, can answer the permission prompt of a call
  that leaves the sandbox. That prompt is therefore no evidence that PA decided.
- When `./dev update-local-repo` stopped on a fast-forward the sandbox refused
  (`.claude/settings.json`), Claude Code told the agent not to redo the command
  outside the sandbox on its own, because the incoming agent files can run code,
  but to tell the user.

## Decision

1. Before it runs a handoff's `next:` command outside the sandbox (a
   merged-branch cleanup, or the update, its setup or its prune), the agent asks
   PA in the chat (in Claude Code, with `AskUserQuestion`). It names the exact
   command and what the command changes. It runs the command only after PA says
   yes, unchanged, as one call with the sandbox off.
2. PA's chat answer is the approval. Any permission prompt that follows is an
   additional check, not a replacement for that answer.
3. PA's terminal stays the fallback when PA declines the run or the call is
   refused.

Decisions 1, 3 and 4 of ADR 0004 are unchanged. Worktree creation needs no
approval. The guard's `ask` for an abandoned-branch deletion is already PA's own
prompt, and `/dev-delete-abandoned-branches` asks PA per branch before it.

## Consequences

- The cleanup skills still never send PA to a terminal. PA answers one chat
  question per unsandboxed run, which auto mode cannot answer on PA's behalf.
- `harness/skills/dev-update-local-repo`,
  `harness/skills/dev-delete-merged-branches` and the core README section
  "Worktrees in the agent sandbox" state this rule. This record is its source
  of truth.
