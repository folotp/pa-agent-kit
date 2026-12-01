---
name: dev-delete-abandoned-branches
description: Previews a local branch with a missing upstream and no open PR, showing its worktree and commits absent from remote-tracking refs. Run when PA types /dev-delete-abandoned-branches. Deletion requires PA's approval for each branch and displayed tip.
disable-model-invocation: true
---

# Delete an abandoned branch

Use `/dev-status` to find candidates when PA has given no branch name. An out-of-place worktree is a location finding. Inspect its named branch before proposing any deletion. Leave a detached worktree for PA to review separately.

`<core>` is `harness` in the workshop and `.harness` in a consumer. Use your own bot in the tracked token wrapper and run from the primary checkout.

1. Preview one branch with `<core>/gh-token.sh <bot> --read-only -- <core>/git-prune-abandoned.sh <branch>`. Show PA the branch, full tip, worktree, commits and any KEEP reason. The commit comparison uses remote-tracking refs from the last fetch.
2. Ask PA separately for each branch whether to keep it or delete the displayed tip and its worktree. Wait for PA's explicit approval before passing `--delete`.
3. After approval, run `<core>/gh-token.sh <bot> --read-only -- <core>/git-prune-abandoned.sh --delete <full-tip> <branch>`. The script rechecks the upstream, open PRs, worktree and tip. Report its last three lines to PA. A KEEP result is final for that run. If the tip changed, show PA a fresh preview and get a new decision.

For a GitHub-verified merge at the local tip, use `/dev-delete-merged-branches`.
