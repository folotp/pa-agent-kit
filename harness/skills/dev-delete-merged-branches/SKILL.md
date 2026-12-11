---
name: dev-delete-merged-branches
description: Deletes local git branches, with their worktrees, once GitHub shows their pull request merged, including squash-merged branches that `git branch -d` calls not fully merged. Use this skill whenever the user wants to clean up, prune, remove or delete a local branch or worktree after a merge, has stale merged branches, or had a forced branch delete refused; plain git cannot see a squash merge and the guard refuses a forced delete, so this is the sanctioned way. Not for remote branches, renames or unmerged work.
metadata:
  audience: agents
---

# Delete merged branches

The prune script requires a merged GitHub PR that contains all the local branch's commits. It accepts an identical PR head or verifies equivalent commit changes and reports the match, including PRs merged from a different head branch. It also checks the worktree for local files. Eligible ignored Finder metadata, verified generated Python environments ignored `__pycache__` directories that hold only `.pyc` files and the empty `.cc-writes` folder that Claude Code leaves in a `.claude` directory of an entered worktree, at its root or below are listed in the preview and removed with the worktree. Tracked changes, untracked files and other ignored files produce a KEEP result. Cleanup preserves `main`, `master`, names in `harness.toml`'s `protected_branches` and the remote branch.

`<core>` is `.harness` in a repository that syncs the core and `harness` in the workshop (`pa-agent-kit`); run from the repository root. `<bot>` is your own GitHub App: `claude` in Claude Code, `codex` in Codex, `antigravity` in Antigravity.

## Run

From the main checkout, never from inside the worktree being removed:

```bash
<core>/gh-token.sh <bot> -- <core>/git-prune-merged.sh <branch>…
<core>/gh-token.sh <bot> -- <core>/git-prune-merged.sh --all      # every local branch; open ones are skipped
```

Add `--dry-run` to see what would go without deleting anything. Without a branch name from PA, use `--all`.

## Relay

Show PA the script's output, then its last three lines (`done:`, `left for PA:`, `next:`) verbatim: they say what happened, what is left for PA and the one next step. Do not paraphrase them or add a next step of your own.

A `KEEP` line is a refusal with its reason (commits after the merge, uncommitted files, no merged PR). It is final: do not delete that branch another way; tell PA what the line says.

The agent sandbox cannot remove a worktree: its agent paths and `.git/worktrees` are read-only, and a removal started there would delete tracked files before it failed (#203). So in the sandbox the script keeps a verified branch that has a worktree, changes nothing, and ends with `left for PA: approve the agent running the cleanup outside its sandbox …` and the exact command in `next:`. Run that `next:` command yourself, unchanged, as one call with the sandbox off (Claude Code: `dangerouslyDisableSandbox: true`; Codex: `sandbox_permissions="require_escalated"` with a justification naming the cleanup). First ask PA in the chat (in Claude Code, with `AskUserQuestion`), naming the exact command and what it changes, and run it only on a yes: a permission prompt alone is not that approval, since in auto mode a classifier may answer it, and Claude Code tells the agent not to redo a write the sandbox refused to agent files without asking PA. Do not hand PA the command for a terminal unless that call is refused. Then relay the second run's output and ending as above. A `left for PA: run the cleanup in your own terminal` line, from a run outside the sandbox that failed, goes to PA as it is.
