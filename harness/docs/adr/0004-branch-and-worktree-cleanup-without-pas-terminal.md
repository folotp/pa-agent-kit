# 0004 — Branch and worktree cleanup without PA's terminal

- **Status:** Accepted; decision 2 amended by
  [0005](0005-chat-approval-before-an-unsandboxed-handoff.md) (PA approves an
  unsandboxed handoff in the chat, not only in the permission prompt)
- **Date:** 2026-12-07
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record and of the change for
  [#203](https://github.com/folotp/pa-agent-kit/issues/203)

## Context and problem statement

Claude Code's Bash sandbox keeps `.git/worktrees` and the agent paths of every
checkout (`.claude/settings.json`, `.claude/hooks`, `.agents/skills`, …)
read-only. Every branch and worktree step that writes them ended with a command
for PA's terminal: creating a worktree, removing a merged branch's worktree in
`/dev-delete-merged-branches` and `/dev-update-local-repo`, the update's own
refused writes, and the deletion of an abandoned branch, which the guard also
denied to agents (review C3).

[#203](https://github.com/folotp/pa-agent-kit/issues/203) showed the cost of
trying the removal in the sandbox anyway: `git worktree remove` deleted the
tracked files it could reach, stopped at the first protected path and left a
half-deleted worktree, for which the terminal command it then printed could no
longer succeed.

PA set the goal that a Claude Code session can create, use and delete branches
and worktrees without PA running a terminal command.

## Decision

1. **Refuse up front in the sandbox.** A process can tell it runs in an agent
   sandbox: Claude Code sets `SANDBOX_RUNTIME=1` there and Codex sets
   `CODEX_SANDBOX`; neither is set in a call that runs with the sandbox off
   (probed 2026-12-07). `git-prune-merged.sh` and `git-prune-abandoned.sh` do
   not start `git worktree remove` in a sandbox. They keep the branch, change
   nothing, and end with the same command. A removal that still fails part-way
   outside the sandbox restores the tracked files (`git checkout -- .`); the
   prune has already verified that every other local change is disposable.
2. **The agent runs the handoff itself.** An ending whose step needs writes the
   sandbox refuses (`handoff_note` in `harness/lib/ending.sh`) says so in its
   `left for PA:` line. The agent runs the `next:` command unchanged as one call
   with the sandbox off (Claude Code: `dangerouslyDisableSandbox`; Codex:
   `require_escalated`). PA only answers the permission prompt; the terminal
   remains the fallback. Outside a sandbox the ending still names PA's terminal.
3. **Creating a worktree needs no prompt.** The workshop's
   `.claude/settings.json` allows `./dev preflight worktree *` and
   `git worktree add *` and excludes both from the sandbox, as it already does
   for the fixed GitHub reader. Removal keeps its prompt: it deletes files.
4. **An abandoned branch is deleted on PA's prompt.** In an attended Claude Code
   session (permission mode `default`, `acceptEdits`, `plan` or `auto`, not a
   cloud session) the guard answers `ask` instead of denying a Bash call of
   `git-prune-abandoned.sh --delete`. Claude Code then shows PA the exact
   command, with the tip from the preview, and runs it only on PA's approval.
   Every other rule and the agent-guard helper are judged first, and a denial
   wins. Codex, Antigravity, the context-mode tools, cloud sessions and the
   modes that do not prompt keep the denial.

## Consequences

- The three cleanup skills work without PA typing a command; PA approves
  prompts instead. A removal no longer half-deletes a worktree in the sandbox.
- Decision 4 relaxes a guard protection from deny to ask. The protection that
  remains is PA's answer to the prompt, which Claude Code shows even in auto
  mode for a hook's `ask`. `tests/test_guard.py` keeps the denial everywhere a
  prompt cannot carry that answer.
- The sandbox markers are client behaviour, not a contract. If a client stops
  setting them, the scripts try the removal again and #203's half-removal can
  return, now with the tracked files restored afterwards. The harness review
  re-probes them.
