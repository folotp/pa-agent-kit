---
name: dev-run-with-owner-token
description: Prepares one approved GitHub operation for PA's owner token or links to a held workflow's approval page. Use when PA types /dev-run-with-owner-token or another command names it.
disable-model-invocation: true
---

# Prepare a command for the owner token

PA's token is released by `<core>/gh-token.sh owner -- CMD` for one command after PA answers the Keychain dialog. Give PA one terminal line starting with `cd "<absolute checkout path>" &&`, with the actual checkout path and all recipe values filled in. In Claude Code, PA can type `!` before the line. In local Codex, follow the per-command approval instructions in `AGENTS.md` if PA explicitly authorizes Codex to run that exact operation. PA still answers the separate Keychain prompt. The reference is the owner-token section of `<core>/gh-token.md`.

`<core>` is `.harness` in a consumer and `harness` in the workshop. Use the tracked bot wrapper for preparatory reads. `<bot>` is `claude`, `codex`, or `antigravity` according to the active agent. If the requested operation or target is unclear after those reads, ask PA to choose. Obtain separate approval for each mutation.

Follow the core's [GitHub approval guide](../../github-policy.md#when-an-ask-cannot-reach-pa) when a required GitHub approval prompt cannot reach PA.

## Choose the recipe

| Operation | Command after the checkout prefix |
|---|---|
| Push a branch containing workflow changes | `HARNESS_APPROVED_WORKFLOW_PUSH=<full reviewed SHA> <core>/gh-token.sh owner -- git push origin HEAD:refs/heads/<branch>` |
| Dispatch a workflow | `<core>/gh-token.sh owner -- gh workflow run <workflow-file-or-id> --repo <owner>/<repo> --ref <branch-or-tag>` |
| Rerun a CI run's failed jobs | `<core>/gh-token.sh owner -- gh run rerun <run-id> --repo <owner>/<repo> --failed` |
| Delete a reviewed remote branch | `<core>/gh-token.sh owner -- git push origin --delete <branch>` |
| Apply a batch of repository settings | `<core>/gh-token.sh owner -- gh api -X PATCH repos/<owner>/<repo> --input <file>` |
| Archive a repository | `<core>/gh-token.sh owner -- gh repo archive <owner>/<repo> --yes` |
| List PA's repositories | `<core>/gh-token.sh owner -- gh repo list <owner> --limit 100` |
| Verify owner identity | `<core>/gh-token.sh owner -- gh api user --jq .login` |
| Set up or move the Keychain item | Use the owner-token section of `<core>/gh-token.md`. PA handles the credential steps. |

For a workflow push, show PA the workflow diff first and fill in the full SHA of the commit PA reviewed (`git rev-parse HEAD`). The core's `pre-push` hook refuses the push without it, and a later commit needs a new review and SHA.

For dispatch, confirm the workflow supports `workflow_dispatch`, the workflow exists on the default branch, and PA approved the ref and any inputs. Include the agreed inputs in the command. Read back the run URL and ref through the bot wrapper.

For remote deletion, verify `origin` identifies the intended repository. Read the full remote tip and check open PRs and whether the branch's work is accounted for. Exclude the default and protected branches. Give PA the branch, tip and review evidence for approval. Recheck the tip and open PRs just before the handoff and stop if either changed. Verify the remote ref is absent afterward. Use `/dev-delete-merged-branches` for local cleanup.

## Approve a held workflow in GitHub

Verify the held run belongs to the PR and current head. Give PA the Actions run URL and the PR URL so PA can review the workflow and select **Approve workflows to run** in the PR merge box. Wait for that run's checks on the same head. A dispatch creates a separate run and leaves the held run pending.

## Publish a draft release

For workshop releases, use `/dev-harness-release` or `/dev-plugin-release` as appropriate. For a generic release, confirm the draft ID, exact existing tag and expected assets. If bot scope hides the draft, point PA to `https://github.com/<owner>/<repo>/releases` to verify those details. Ask whether to set the release as Latest, with keeping the current Latest as the default. Read the current Latest tag before preparing the command. Pass the string `true` for an approved Latest change and `false` to preserve the current selection.

```sh
<core>/gh-token.sh owner -- gh api -X PATCH repos/<owner>/<repo>/releases/<release-id> -f tag_name=<tag> -F draft=false -f make_latest=<true-or-false>
```

After publication, use read-only queries to verify the release ID, tag, draft and immutable state, and the expected Latest selection. If the result is uncertain, read it back before considering another patch.

## Hand off one Dependabot merge

Use `/dev-merge-dependabot-prs` to get the review order. Review the first eligible PR's diff, checks and review state at its full head SHA. Give PA the PR URL and SHA. For a repository that uses squash merges, PA's terminal line uses:

```sh
<core>/gh-token.sh owner -- gh pr merge <number> --repo <owner>/<repo> --squash --match-head-commit <full-reviewed-sha>
```

Confirm the repository's allowed merge method before preparing the line. PA performs the merge. If the head changes or a requirement blocks the merge, refresh the triage and review. Re-run triage after each merge before handing off another PR.

## Relay

State what the command will do. After PA runs it, relay the wrapper's `done:`, `left for PA:`, and `next:` lines verbatim if PA pastes them.
