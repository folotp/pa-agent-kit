---
name: dev-read-github-actions-log
description: Reads GitHub Actions logs of a failed check, workflow run or job, from inside the agent sandbox (where a plain `gh run view --log` fails), and names the failing step and its error. Use this skill whenever a check is red on a PR, a workflow run failed, CI fails on GitHub but passes locally, or the user asks what an Actions log says, rather than asking PA for a summary. Not for writing, pinning or re-running workflows.
metadata:
  audience: agents
---

# Read a GitHub Actions log

Agents read the logs themselves where the client can access them. In Codex Cloud
(X24, root ADR 0008), find the run ID and repository as described below. Read
the run and job results with `gh run view "$run_id" --repo "$repo" --json conclusion,jobs`.
Use a local session to get the failed log text.

For a client that can download logs, check the cache and network requirements:

1. `gh` writes a cache under `~/.cache/gh`, which the sandbox refuses. Set `XDG_CACHE_HOME` to a directory under `$TMPDIR` for the command (`GH_CACHE_DIR` is not honoured).
2. The log itself comes from `results-receiver.actions.githubusercontent.com`. Allow exactly that host for the command (in Claude Code's auto mode, its `allowed_domains`). Do not use the `gh api …/jobs/<id>/logs` route: it redirects to a rotating storage host that cannot be allowed narrowly.

## Run

```bash
gh api "repos/{owner}/{repo}/commits/$(gh api 'repos/{owner}/{repo}/pulls/<pr>' --jq .head.sha)/check-runs" --jq '.check_runs[] | [.name, .conclusion, .details_url] | @tsv'   # the run and job links
```

The first command is REST because a Claude Code cloud session refuses the GraphQL of `gh pr checks`. Set `run_id` and `repo` (OWNER/NAME) from those results, then run this check as one shell command:

```bash
failed_log=$(XDG_CACHE_HOME="${TMPDIR:-/tmp}/xdgcache" GH_TELEMETRY=false gh run view "$run_id" --repo "$repo" --log-failed) || exit "$?"
case "$failed_log" in
  *[![:space:]]*) printf '%s\n' "$failed_log" ;;
  *) printf '%s\n' 'Failed Actions log text is missing. Read the run and job results, then use a local session for the log.' >&2
     exit 1 ;;
esac
```

Use `--log` for the whole log or `--job <job-id> --log` for one job, with the
same check for missing text. Filter nonempty output for the failing script's
prefix or for `error` when the log is long.

## Relay

Quote the failing lines and the step they come from, then the fix you propose.
