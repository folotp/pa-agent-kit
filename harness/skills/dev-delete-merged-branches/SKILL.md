---
name: dev-delete-merged-branches
description: Deletes local git branches, with their worktrees, once GitHub shows their pull request merged, including squash-merged branches that `git branch -d` calls not fully merged. Use this skill whenever the user wants to clean up, prune, remove or delete a local branch or worktree after a merge, has stale merged branches, or had a forced branch delete refused; plain git cannot see a squash merge and the guard refuses a forced delete, so this is the sanctioned way. Not for remote branches, renames or unmerged work.
metadata:
  audience: agents
---

# Delete merged branches

The prune script requires a merged GitHub PR that contains all the local branch's commits. It accepts an identical PR head or verifies equivalent commit changes and reports the match, including PRs merged from a different head branch. It also checks the worktree for local files. Eligible ignored Finder metadata, verified generated Python environments ignored `__pycache__` directories that hold only `.pyc` files and the empty `.cc-writes` folder that Claude Code leaves in the `.claude` directory of an entered worktree are listed in the preview and removed with the worktree. Tracked changes, untracked files and other ignored files produce a KEEP result. Cleanup preserves `main`, `master`, names in `harness.toml`'s `protected_branches` and the remote branch.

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

A `KEEP` line is a refusal with its reason (commits after the merge, uncommitted files, no merged PR). It is final: do not delete that branch another way; tell PA what the line says. When a verified branch is kept only because its removal failed (`git worktree remove` or the ref delete; in the agent sandbox, `.git/worktrees` is read-only), the `next:` line is the exact command for PA's own terminal, naming those branches: relay it as it is.
