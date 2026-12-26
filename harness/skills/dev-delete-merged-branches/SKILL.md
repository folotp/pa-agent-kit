---
name: dev-delete-merged-branches
description: Deletes local git branches, with their worktrees, once GitHub shows their work merged, including squash-merged or rebased branches that `git branch -d` calls not fully merged, branches with no commits beyond main, and detached worktrees of merged work. Use this skill whenever the user wants to clean up, prune, remove or delete a local branch or worktree after a merge, has stale merged branches, or had a forced branch delete refused; plain git cannot see a squash merge and the guard refuses a forced delete, so this is the sanctioned way. Not for remote branches, renames or unmerged work.
metadata:
  audience: agents
---

# Delete merged branches

The prune script requires proof that all the local branch's commits are merged, normally a merged GitHub PR that contains them. It accepts an identical PR head or verifies equivalent commit changes and reports the match, including PRs merged from a different head branch. A branch whose tip is already in `origin/main` counts as merged without a PR, unless a PR is open from it. A detached worktree is judged by its HEAD in the same way. Local eligibility and recovery come from `<core>/lib/branch-cleanup.sh`, also used by abandoned cleanup. Its verified artifacts appear in the preview. See [Shared branch cleanup](../../README.md#shared-branch-cleanup) for the authoritative artifact, protected-ref and worktree rules.

`<core>` is `.harness` in a repository that syncs the core and `harness` in the workshop (`pa-agent-kit`); run from the repository root.

## Run

From the main checkout, never from inside the worktree being removed:

```bash
<core>/git-prune-merged.sh <branch>…
<core>/git-prune-merged.sh --worktree <path>   # one detached worktree
<core>/git-prune-merged.sh --all      # every local branch and detached worktree; open ones are skipped
```

Add `--dry-run` to see what would go without deleting anything. Without a branch name from PA, use `--all`. It prints `skipped` for a branch with no commits of its own, or a detached worktree, that was created or moved in the last 24 hours, because a session may be using it. Run the command on that line only when PA asks for that target.

In a Claude Code cloud session GitHub refuses the script's GraphQL reads, so it proves nothing and keeps every branch: say so (an exception recorded in ADR 0003). The checkout there goes away with the session.

## Relay

Show PA the script's output, then its last three lines (`done:`, `left for PA:`, `next:`) verbatim: they say what happened, what is left for PA and the one next step. Do not paraphrase them or add a next step of your own.

A `KEEP` line is a refusal with its reason (commits after the merge, uncommitted files, local Claude settings, no merged PR). It is final: do not delete that branch another way; tell PA what the line says. For a detached worktree with unmerged commits, the line holds the exact commands for PA to review and remove it; do not run the removal yourself.

For a blocked removal, follow [Worktrees in the agent sandbox](../../README.md#worktrees-in-the-agent-sandbox): ask PA in chat before running the exact `next:` command outside the sandbox. A permission prompt alone is not approval. Relay the second run's output and ending as above; a terminal fallback goes to PA verbatim.
