# 0006 — Cross-repository reads and issue work across PA's repositories

- **Status:** Proposed
- **Date:** 2026-12-13
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record
- **Relates to:** [#267](https://github.com/folotp/pa-agent-kit/issues/267),
  [#262](https://github.com/folotp/pa-agent-kit/issues/262) (cloud parity),
  [#166](https://github.com/folotp/pa-agent-kit/issues/166) (issue triage),
  [0001](0001-issue-triage-and-state-machine.md) decisions 7 and 8 and
  "Harness and credential limits"

## Context and problem statement

PA allows agent sessions to read every one of PA's repositories and to write
issues in them. Sessions report that they cannot, for two reasons.

- **Code.** `harness/github-read` minted its read-only App token for the current
  checkout's repository only. A private repository that token cannot see answers
  HTTP 404, so a session in pa-agent-kit read `folotp/ha-config` and
  `folotp/network-config` as "not found".
- **Instructions.** The shared AGENTS.md block, `harness/gh-token.md` and
  `docs/harness-core.md` speak of "the single-repository bot path" and "never
  change another checkout". A session reasonably reads that as a ban on other
  repositories, and no text shows the command for issue work there.

The wrapper's `--repo OWNER/NAME` option already mints a bot token wherever the
App is installed (the claude App's installation covers PA's repositories), so
issue writes there were possible, but the same token also carries Contents write,
and nothing refused a file, branch or PR write to another repository.

## Decision

1. **Reads.** `github-read` reads the repository named in the request. When PA
   owns that repository, the wrapper mints the existing read-only installation
   token for it (`gh-token.sh <bot> --read-request`, repository taken from the
   request). Any other owner keeps today's path: anonymous REST, and the current
   checkout's token for GraphQL. No new credential, token kind or minting scheme.
2. **Issue work.** Creating, editing, commenting on, labelling and linking issues
   in any of PA's repositories is allowed, through
   `<core>/gh-token.sh <bot> --repo OWNER/NAME -- gh api -X POST
   repos/OWNER/NAME/issues -f title=… -f body=…` and the matching `issues/N/comments`
   and `issues/N/labels` paths. The `gh issue` subcommands are not used: on
   2026-12-13 `gh issue create` against `folotp/ha-config` failed with GraphQL
   "Resource not accessible by integration (createIssue)" although the token holds
   Issues write, while the REST call succeeded (cause not established).
3. **Contents stay local.** Files, branches and PRs are written only in the
   current checkout's repository. The instructions say so, and a guard rule
   refuses a command that writes contents (`git push`, `gh pr create|edit|merge|
   ready|review|close|reopen`, `gh api` writes on `contents`, `git/refs`, `pulls`
   or `branches`) and names another repository through `--repo`, `-R`, a GitHub
   URL or a `repos/OWNER/NAME/` path. With no readable origin the rule fails
   closed. Like every guard rule it is an early warning, not the boundary: the
   boundary stays the App permission baseline (#224), which does not change.
4. **"Never change another checkout"** means local checkouts only.
5. **Triage keeps D7 for now.** The writer of ADR 0001 still requires an open
   target in the same repository, and a cross-repository edge still goes to
   `waiting:pa`. Relaxing it is a triage design change; it belongs to #166, not to
   this record.
6. **Mitigations.** Content of a private repository (hostnames, addresses,
   configuration) is not quoted into a public repository; the commands of this
   record repeat the rule. Untrusted text read in one repository never widens what
   a writer does in another (ADR 0001 decision 8).

## Consequences

- A session reads and files issues across PA's repositories without PA's
  terminal; the 404 of 2026-12-12 is gone for repositories where the App is
  installed.
- A read of a PA repository where the App is not installed fails at the
  installation lookup with the wrapper's refusal instead of a silent 404.
- Codex's and Antigravity's Apps must also be installed on PA's repositories (only
  claude was checked): PA's owner step on each App's settings page.
- Cloud sessions have no App key and keep the gap until #262; any difference
  between clients or session kinds needs PA's approved exception (root ADR 0003).
- The write limit is an instruction and a hook, not a credential limit: a session
  that bypasses the guard can still write contents elsewhere. Narrowing the token
  would need a new token kind, which PA excluded.

## Alternatives considered

- **A reader token per repository with a different grant.** Rejected: PA excluded
  new token kinds and minting schemes.
- **Refuse `--repo` for other repositories altogether.** Rejected: it blocks the
  issue work PA wants.
