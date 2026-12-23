---
name: dev-harness-release
description: Prepare an annotated harness core tag, release draft, publication and consumer sync after the core PR merges.
argument-hint: harness-vX.Y [merged PR number]
disable-model-invocation: true
---

Use the workshop checkout. Confirm the tag and intended merged core PR with PA if the session does not identify them. Fetch origin/main. Create a private temporary evidence directory. Refresh all four JSON files on every inspection. Run each GitHub read separately and redirect stdout to the indicated file: with plain `gh` when `gh api user --jq .login` prints `folotp-agent` (a cloud session), otherwise through the tracked wrapper from AGENTS.md with your bot identity and the required per-command approval. Stop on a failed read.

| File | Command |
|---|---|
| pr.json | `gh api repos/folotp/pa-agent-kit/pulls/<PR> --jq '{number, state: (if .merged then "MERGED" else .state end), baseRefName: .base.ref, mergeCommit: {oid: .merge_commit_sha}}'` |
| runs.json | `gh api 'repos/folotp/pa-agent-kit/actions/workflows/validate.yml/runs?branch=main&head_sha=<mergeCommit.oid>&per_page=100' --jq '[.workflow_runs[] | {databaseId: .id, conclusion, headSha: .head_sha, event, headBranch: .head_branch, workflowName: .name}]'` |
| releases.json | `gh api --method GET --paginate --slurp 'repos/folotp/pa-agent-kit/releases?per_page=100'` |
| latest.json | `gh api repos/folotp/pa-agent-kit/releases/latest --jq '.tag_name | @json'` |

Behind the wrapper use read-only scope except for the exact releases-list GET. GitHub requires the ordinary bot token to see drafts. A 404 on Latest permits JSON null only after confirming the releases list has no published stable release. Other read failures stop the inspection.

Marketplace validation has no push trigger, so the merge commit may have no run. The planner then prints the command that starts one while `main` is at that commit; run it (or show it to PA when it starts with `harness/gh-token.sh owner --`), wait for the run and refresh the evidence.

Run `./dev x python3 -B -m tools.workshop.harness_release <tag> <evidence-directory>` to plan. For a draft, ask whether to keep Latest unchanged (default), set it, or leave it off. Re-plan with the corresponding `--latest unchanged|yes|no` and retain the expected Latest tag for the read-back.

A release needs PA's yes twice: once for the tag, once for the publication. At each of those steps the planner prints one line that starts with `ask: `. Run exactly the text after `ask: ` through the shell tool, alone and with nothing added, so that the client's rule asks PA. If PA declines, stop. If the guard says it cannot ask here, or no prompt can reach PA, follow "When an ask cannot reach PA" in `harness/github-policy.md`. The step between them, creating the draft, needs no approval: run the text after `draft: `. For release notes, put `folotp-harness-core-release-notes-<tag>.md` in `~/Developer`, or in the evidence directory where `~/Developer` does not exist, before the draft step.

If the planner prints commands that start with `harness/gh-token.sh owner --`, this session does not act as the agent account, which alone can tag. Show PA each command and stop: PA runs it in the terminal from the workshop checkout and approves Keychain once.

On HTTP 500, an empty response, or interrupted output, refresh evidence before proposing another write. The three release commands (tag, draft, publication) read GitHub back themselves and say what it holds. If the write took effect, continue from its observed state. Otherwise, for a draft or a publication, give PA the printed recovery page and field values for that stage; for notes from a file, give the full notes for the Body field. Obtain approval for UI recovery. Never create the tag in the new-release form. After publication re-run the planner with the printed `--expected-latest` argument from the approved plan. It verifies the observed Latest before handing off to the two consumers.
