---
name: dev-harness-release
description: Prepare an annotated harness core tag, release draft, publication and consumer sync after the core PR merges.
argument-hint: harness-vX.Y [merged PR number]
disable-model-invocation: true
---

Use the workshop main checkout. Confirm the tag and intended merged core PR with PA if the session does not identify them. Fetch origin/main. Create a private temporary evidence directory. Refresh all four JSON files on every inspection. Run each GitHub command separately through the tracked wrapper from AGENTS.md with your bot identity and the required per-command approval. Redirect stdout to the indicated file. Stop on a failed read.

| File | Command following the wrapper |
|---|---|
| pr.json | `gh pr view <PR> --repo folotp/pa-agent-kit --json number,state,baseRefName,mergeCommit` |
| runs.json | `gh run list --repo folotp/pa-agent-kit --workflow validate.yml --branch main --event push --commit <mergeCommit.oid> --json databaseId,conclusion,headSha,event,headBranch,workflowName` |
| releases.json | `gh api --method GET --paginate --slurp 'repos/folotp/pa-agent-kit/releases?per_page=100'` |
| latest.json | `gh api repos/folotp/pa-agent-kit/releases/latest --jq '.tag_name | @json'` |

Use read-only scope except for the exact releases-list GET. GitHub requires the ordinary bot token to see drafts. A 404 on Latest permits JSON null only after confirming the releases list has no published stable release. Other read failures stop the inspection.

Run `./dev x python3 -B -m tools.workshop.harness_release <tag> <evidence-directory>` to plan. For a draft, ask whether to keep Latest unchanged (default), set it, or leave it off. Re-plan with the corresponding `--latest unchanged|yes|no` and retain the expected Latest tag for the read-back.

Show PA the printed command with the actual quoted checkout directory. Ask separately for each tag push, draft and publication. PA runs each owner command in the terminal and approves Keychain once. On HTTP 500, an empty response, or interrupted output, refresh evidence before proposing another write. If the write took effect, continue from its observed state. Otherwise give PA the printed recovery page and field values for that stage. For notes from a file, give the full notes for the Body field. Obtain approval for UI recovery. After publication re-run the planner with the printed `--expected-latest` argument from the approved plan. It verifies the observed Latest before handing off to the two consumers.
