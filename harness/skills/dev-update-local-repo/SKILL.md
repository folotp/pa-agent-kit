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

It works on the main checkout (the first entry of `git worktree list`) wherever it is run from, provided this process can write it. A Claude Code session inside a linked worktree cannot: leave it first with `ExitWorktree` and `keep`, or the verb refuses before fetching, changing nothing. `./dev setup` inside it installs only what is missing: with every tool and hook in place it writes nothing outside the checkout and passes in the agent sandbox.

Some steps need writes the agent sandbox refuses: installing a tool (mise's install and shim directories), setting the git hooks (`.git/config`), a fast-forward whose incoming commits change a protected agent path (`unable to unlink old '…': Operation not permitted`), and removing a merged branch's worktree. The verb then stops cleanly (it puts a refused fast-forward back, and the prune refuses a removal before deleting anything) and ends with `left for PA: approve the agent running … outside its sandbox` and one exact command in `next:`: the whole verb, or the prune of the branches it kept. Run that `next:` command yourself, unchanged, as one call with the sandbox off (Claude Code: `dangerouslyDisableSandbox: true`; Codex: `sandbox_permissions="require_escalated"` with a justification naming the update). First ask PA in the chat (in Claude Code, with `AskUserQuestion`), naming the exact command and what it changes, and run it only on a yes: a permission prompt alone is not that approval, since in auto mode a classifier may answer it, and Claude Code tells the agent not to redo a write the sandbox refused to agent files without asking PA. Do not substitute `./dev setup` or `/dev-delete-merged-branches`, and do not hand PA the command for a terminal unless that call is refused. Then relay that run's output and ending.

## Relay

Show PA the script's output, then its last three lines (`done:`, `left for PA:`, `next:`) verbatim: they say what happened, what is left for PA and the one next step. Do not paraphrase them or add a next step of your own.

When `left for PA` asks for a restart, the agent files or plugins changed: PA restarts the session (in Claude Code, `/reload-plugins` is enough for plugins).
