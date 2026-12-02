---
name: dev-delete-abandoned-branches
description: Previews a local branch with a missing upstream and no open PR, showing its worktree and commits absent from remote-tracking refs. Run when PA types /dev-delete-abandoned-branches. Agents only preview; PA deletes each approved branch at its displayed tip from a terminal.
disable-model-invocation: true
---

# Delete an abandoned branch

Use `/dev-status` to find candidates when PA has given no branch name. An out-of-place worktree is a location finding. Inspect its named branch before proposing any deletion. Leave a detached worktree for PA to review separately.

`<core>` is `harness` in the workshop and `.harness` in a consumer. Use your own bot in the tracked token wrapper and run from the primary checkout.

1. Preview one branch with `<core>/gh-token.sh <bot> --read-only -- <core>/git-prune-abandoned.sh <branch>`. Show PA the branch, full tip, worktree, commits and any KEEP reason. The script refreshes and prunes origin's branch-tracking refs before checking the upstream and comparing commits.
2. Ask PA separately for each branch whether to keep it or delete the displayed tip and its worktree. The deletion removes commits that may exist nowhere else, so it is PA's own action: the guard refuses `--delete` to agents, and you never run it or work around the refusal (for example with `git update-ref -d` or `git branch -D`).
3. If PA chooses deletion, give PA the preview's `next:` line verbatim: it is the exact terminal command, with the main checkout, your bot and the full tip. PA runs it. The script rechecks the upstream, open PRs, worktree contents and tip, so a KEEP result from PA's run is final for that run. If PA reports a changed tip, run a fresh preview and get a new decision.

When GitHub verifies that a merged PR contains the local branch's commits, use `/dev-delete-merged-branches`.
