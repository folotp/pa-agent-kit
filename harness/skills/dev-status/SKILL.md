---
name: dev-status
description: Shows what waits for you, each item with its command. Includes PRs, local branch and worktree cleanup, a stale main, missing hooks, draft releases, a newer core and a personal GitHub login. Run when PA types /dev-status.
disable-model-invocation: true
---

# What waits for PA

Reads local state and, as the bot, GitHub's; changes nothing.

`<core>` is `.harness` in a repository that syncs the core and `harness` in the workshop (`pa-agent-kit`); run from the repository root. `<bot>` is your own GitHub App: `claude` in Claude Code, `codex` in Codex, `antigravity` in Antigravity.

## Run

```bash
<core>/gh-token.sh <bot> -- <core>/commands next --online
```

The bot's ordinary token shows GitHub draft releases. The command reads PRs and releases, checks branch cleanup eligibility, inventories linked worktrees, and reads current core tags from the public workshop. If the token cannot be minted (no Keychain item for the bot, a denied dialog), run `<core>/commands next --online` without a token to report verified local items and the incomplete online check.

Cleanup discovery and local safety come from `<core>/lib/branch-cleanup.sh`, through the same merged-prune preview and abandoned-branch listing used by the cleanup skills. See [Shared branch cleanup](../../README.md#shared-branch-cleanup). An abandoned listing is a candidate inventory; its per-branch preview still verifies worktree contents before PA decides.

## Relay

Show PA the script's output, then its last three lines (`done:`, `left for PA:`, `next:`) verbatim: they say what happened, what is left for PA and the one next step. Do not paraphrase them or add a next step of your own.

Never act on an item yourself: each is PA's to decide (a merge, a ready, a release are PA's; the guard refuses them to agents).
