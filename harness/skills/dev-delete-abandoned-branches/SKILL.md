---
name: dev-delete-abandoned-branches
description: Previews a local branch with a missing upstream and no open PR, showing its worktree and commits absent from remote-tracking refs, then deletes it at the displayed tip only on PA's approval. Run when PA types /dev-delete-abandoned-branches. In Claude Code the deletion runs after PA approves the exact command in the permission prompt; elsewhere PA runs it from a terminal.
disable-model-invocation: true
---

# Delete an abandoned branch

Use `/dev-status` to find candidates when PA has given no branch name. An out-of-place worktree is a location finding. Inspect its named branch before proposing any deletion. A detached worktree has no branch to abandon: use `/dev-delete-merged-branches --worktree <path>`, which removes it when its commit is merged and otherwise gives PA the exact commands.

`<core>` is `harness` in the workshop and `.harness` in a consumer. Use your own bot in the tracked token wrapper and run from the primary checkout.

Local eligibility, artifacts, worktree recovery and exact handoffs come from `<core>/lib/branch-cleanup.sh`, shared with merged cleanup. See [Shared branch cleanup](../../README.md#shared-branch-cleanup) for the authoritative rules and sanctioned client execution paths; PA's per-branch approval remains specific to this skill.

1. Preview one branch with `<core>/gh-token.sh <bot> --read-only -- <core>/git-prune-abandoned.sh <branch>`. Show PA the branch, full tip, worktree, commits, each removable artifact and any KEEP reason. The script refreshes and prunes origin's branch-tracking refs before checking the upstream and comparing commits.
2. Ask PA separately for each branch whether to keep it or delete the displayed tip and its worktree (in Claude Code, with `AskUserQuestion`). The deletion removes commits that may exist nowhere else, so it is PA's decision. Never delete such a branch another way (for example with `git update-ref -d` or `git branch -D`).
3. If PA chooses deletion:
   - **Claude Code, attended session.** Run the preview's `next:` command yourself, unchanged, as one call with the sandbox off (`dangerouslyDisableSandbox: true`): removing a worktree needs writes the sandbox refuses, and the script refuses it in the sandbox before changing anything. The guard answers `ask`, so Claude Code shows PA the exact command with the tip, and it runs only if PA approves it there. If PA declines, the branch stays: do not retry.
   - **Elsewhere** (Codex, Antigravity, a cloud session or a mode that does not prompt), the guard denies the deletion to agents. Give PA the `next:` command verbatim; PA runs it in a terminal.

   The script rechecks the upstream, open PRs, worktree contents and tip, so a KEEP result from that run is final for it. If the tip changed, run a fresh preview and get a new decision.

When GitHub verifies that a merged PR contains the local branch's commits, use `/dev-delete-merged-branches`.
