---
name: dev-update-local-repo
description: Pulls main, sets up and deletes merged branches, after merges. Fetch, fast-forward, ./dev setup, prune, and a restart line when agent files changed; refuses, changing nothing, on uncommitted files or local commits GitHub lacks. Run when PA types /dev-update-local-repo.
disable-model-invocation: true
---

# Update the local repository

Wraps the core verb `./dev update-local-repo`, run as the bot so that the fetch and the prune of merged branches use the bot's token. It is idempotent: a second run says "already up to date".

`<core>` is `.harness` in a repository that syncs the core and `harness` in the workshop (`pa-agent-kit`); run from the repository root. `<bot>` is your own GitHub App: `claude` in Claude Code, `codex` in Codex, `antigravity` in Antigravity.

## Run

```bash
<core>/gh-token.sh <bot> -- ./dev update-local-repo
```

It works on the main checkout (the first entry of `git worktree list`) wherever it is run from, provided this process can write it. A Claude Code session inside a linked worktree cannot: leave it first with `ExitWorktree` and `keep`, or the verb refuses before fetching and ends with the whole command for PA's terminal. `./dev setup` inside it installs only what is missing: with every tool and hook in place it writes nothing outside the checkout and passes in the agent sandbox. When it must install a tool (mise's install and shim directories) or set the git hooks (`.git/config`), the sandbox refuses the write, and the verb ends with the whole command to run in PA's own terminal: relay it as it is. Do not offer `./dev setup` instead; the next run would run setup in the sandbox again. The same goes for a fast-forward the sandbox refuses because the incoming commits change a protected agent path (`unable to unlink old '…': Operation not permitted`): the verb has already put the checkout back and ends with the whole command, so do not redo the update outside the sandbox yourself. Likewise, when the sandbox refuses to remove a merged branch's worktree, the ending gives the exact cleanup command for PA's terminal: relay it rather than `/dev-delete-merged-branches`.

## Relay

Show PA the script's output, then its last three lines (`done:`, `left for PA:`, `next:`) verbatim: they say what happened, what is left for PA and the one next step. Do not paraphrase them or add a next step of your own.

When `left for PA` asks for a restart, the agent files or plugins changed: PA restarts the session (in Claude Code, `/reload-plugins` is enough for plugins).
