---
name: dev-update-local-repo
description: Pulls main, sets up and deletes merged branches, after merges. Fetch, fast-forward, ./dev setup, prune, and a restart line when agent files changed; refuses, changing nothing, on uncommitted files or local commits GitHub lacks. Run when PA types /dev-update-local-repo.
disable-model-invocation: true
---

# Update the local repository

Wraps the core verb `./dev update-local-repo`, run as the bot so that the fetch and the prune of merged branches use the bot's token. It is idempotent: a second run says "already up to date" and takes seconds. The `timing:` line shows each step's duration; see [How long an update takes](../../README.md#how-long-an-update-takes).

Primary-checkout discovery and cleanup safety use `<core>/lib/branch-cleanup.sh`; merged proof stays in the same prune engine used by standalone cleanup and status, including branches with no commits beyond `main` and detached worktrees. See [Shared branch cleanup](../../README.md#shared-branch-cleanup).

`<core>` is `.harness` in a repository that syncs the core and `harness` in the workshop (`pa-agent-kit`); run from the repository root. `<bot>` is your own GitHub App: `claude` in Claude Code, `codex` in Codex, `antigravity` in Antigravity.

## Run

```bash
<core>/gh-token.sh <bot> -- ./dev update-local-repo
```

It works on the main checkout (the first entry of `git worktree list`) wherever it is run from, provided this process can write it. A Claude Code session inside a linked worktree cannot: leave it first with `ExitWorktree` and `keep`, or the verb refuses before fetching, changing nothing. `./dev setup` inside it installs only what is missing: with every tool and hook in place it writes nothing outside the checkout and passes in the agent sandbox.

For sandbox-blocked setup, fast-forward or cleanup, follow [Worktrees in the agent sandbox](../../README.md#worktrees-in-the-agent-sandbox): ask PA in chat before running the exact `next:` command outside the sandbox. A permission prompt alone is not approval. The verb restores a refused fast-forward and refuses sandbox removal before deleting anything. Its next step is the whole verb or the prune of the branches it kept; do not substitute `./dev setup` or `/dev-delete-merged-branches`. Relay the next run's output and ending; PA's terminal is the fallback if that call is refused.

## Relay

Show PA the script's output, then its last three lines (`done:`, `left for PA:`, `next:`) verbatim: they say what happened, what is left for PA and the one next step. Do not paraphrase them or add a next step of your own.

When `left for PA` asks for a restart, the agent files or plugins changed: PA restarts the session (in Claude Code, `/reload-plugins` is enough for plugins).
