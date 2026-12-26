# 0006 — Cross-repository reads and issue work across PA's repositories

- **Status:** Proposed. Edited in place on 2026-12-23 (#310): sessions use their own
  GitHub login, as [0007](0007-github-access-identities-and-approvals.md) decides
- **Date:** 2026-12-13
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record
- **Relates to:** [#267](https://github.com/folotp/pa-agent-kit/issues/267),
  [#262](https://github.com/folotp/pa-agent-kit/issues/262) (cloud parity),
  [#166](https://github.com/folotp/pa-agent-kit/issues/166) (issue triage),
  [0001](0001-issue-triage-and-state-machine.md) decisions 7 and 8 and
  "Harness and credential limits",
  [0007](0007-github-access-identities-and-approvals.md) (the login of each session)

## Context and problem statement

PA allows agent sessions to read every one of PA's repositories and to write
issues in them. On 2026-12-13 sessions reported that they could not, for two reasons,
both rooted in the App tokens and the wrapper that sessions used then
(`harness/gh-token.sh`, removed by #308).

- **Code.** `harness/github-read` minted its read-only App token for the current
  checkout's repository only. A private repository that token cannot see answers
  HTTP 404, so a session in pa-agent-kit read `folotp/ha-config` and
  `folotp/network-config` as "not found".
- **Instructions.** The shared AGENTS.md block, `harness/gh-token.md` and
  `docs/harness-core.md` spoke of "the single-repository bot path" and "never
  change another checkout". A session reasonably read that as a ban on other
  repositories, and no text showed the command for issue work there.

Issue writes there were possible, but the same token also carried Contents write,
and nothing refused a file, branch or PR write to another repository.

## Decision

1. **Reads.** `github-read` reads the repository named in the request with the
   session's own login (0007), so it sees what the agent account sees: every one of
   PA's repositories where the account is a collaborator, and every public one. A
   Claude Code cloud session sees only its attached repositories. The reader mints
   and holds no credential.
2. **Issue work.** Creating, editing, commenting on, labelling and linking issues
   in any of PA's repositories is allowed, through
   `gh api -X POST repos/OWNER/NAME/issues -f title=… -f body=…` and the matching
   `issues/N/comments` and `issues/N/labels` paths. The `gh issue` subcommands are not
   used: they need GraphQL, which a Claude Code cloud session refuses (root ADR 0003,
   X16), and one form serves every client.
3. **Contents stay local.** Files, branches and PRs are written only in the
   current checkout's repository. The instructions say so, and a guard rule
   refuses a command that writes contents (`git push`, `gh pr create|edit|merge|
   ready|review|close|reopen`, `gh api` writes on `contents`, `git/refs`, `pulls`
   or `branches`) and names another repository through `--repo`, `-R`, a GitHub
   URL or a `repos/OWNER/NAME/` path. With no readable origin the rule fails
   closed. Like every guard rule it is an early warning, not the boundary: the agent
   account can write to each repository where it is a collaborator.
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
  terminal, local or cloud; the 404 of 2026-12-12 is gone for every repository where
  the agent account is a collaborator.
- A read of a private repository that the account cannot see answers "not found", as
  GitHub does. PA adds the account as a collaborator.
- A Claude Code cloud session needs the other repository attached before it can read
  it or file an issue there.
- The write limit is an instruction and a hook, not a credential limit: a session
  that bypasses the guard can still write contents elsewhere. The agent account has
  one token for all of PA's repositories (0007).

## Alternatives considered

- **A reader token per repository with a different grant.** Rejected: at the time PA
  excluded new token kinds and minting schemes (#267). #298 lifted that constraint, and
  0007 then removed the minted tokens altogether.
- **Refuse `--repo` for other repositories altogether.** Rejected: it blocks the
  issue work PA wants.
