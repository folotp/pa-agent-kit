# 0007 — The release skills and the `stable` move are proven on the first real release: approved exception

- **Status:** Accepted
- **Date:** 2026-12-26
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record
- **Amends:** [0003](0003-same-behavior-in-every-client-and-session-kind.md): row X22
  joins its approved exceptions

## Context and problem statement

[#298](https://github.com/folotp/pa-agent-kit/issues/298) asks that every GitHub
operation and every harness skill that uses GitHub has been run in each client and
session kind, and session GA12
([#311](https://github.com/folotp/pa-agent-kit/issues/311)) collects that evidence.
The GA12 runs write to `folotp/test-repo` only. Three items cannot be run there:
`/dev-plugin-release`, `/dev-harness-release` and the move of the `stable` tag. They
act on the workshop, and `test-repo` has neither the two skills nor
`scripts/pin-release.py`
([#473](https://github.com/folotp/pa-agent-kit/issues/473)). Running them only to
collect evidence would publish a release, which is permanent, or move the tag that
installed marketplaces follow.

## Decision drivers

- [0003](0003-same-behavior-in-every-client-and-session-kind.md): a difference is an
  approved exception or an open issue, and only PA approves an exception.
- A published release and its tag cannot be taken back.
- The release scripts themselves can be rehearsed on `test-repo`, as
  [#305](https://github.com/folotp/pa-agent-kit/issues/305) did.

## Considered options

1. **Count them on the first real release.** The scripts are rehearsed on
   `test-repo` now; the two skills and the `stable` move count when they work on
   that release.
2. **Require the evidence before GA12 ends.** It needs a release or a `stable` move
   made for the evidence alone, or a copy of the workshop to make them in.

## Decision outcome

**Chosen option: 1.** PA approved it on 2026-12-26, on a decision card in the GitHub
access project, recorded on #473.

**X22. `/dev-plugin-release`, `/dev-harness-release` and the `stable` move have no
GA12 evidence.**

- *What is missing.* No GA12 run executes these three. They count as proven when
  they work on the first real release.
- *What happens instead.* The tag and publication scripts are rehearsed on
  `test-repo`. The move of `stable` and the draft of a core release are not: they
  run for the first time on the real thing. While this exception is open, each
  release skill has the agent post what happened on #298, and a failure is a
  finding.
- *Exit condition.* Both skills have released for real, and `stable` has moved for
  real twice, which are the two checks that #305 lists: the first move creates the
  tag, and the second shows that it can be updated.
- *One run counts for all.* A run from any one client and session kind counts for
  every other. PA decided this on 2026-12-26, on a second decision card.

### What this exception does not cover

- Every other operation and skill, which still needs a run. The other gaps of #473
  (draft PRs, reviews and review threads, the release scripts, the upstream post,
  and PA's answer to each `ask`) are among them, and so is `/dev-harness-sync`.

### Positive consequences

- GA12, and the closing session after it, do not wait for a release made only to be
  observed.

### Negative consequences and accepted trade-offs

- A defect in either skill or in the `stable` move shows on a real release, which
  cannot be undone.
- A difference between clients in these three can stay unseen until one of the
  others runs them.

## Links

- [0003](0003-same-behavior-in-every-client-and-session-kind.md)
- [Harness ADR 0007](../../harness/docs/adr/0007-github-access-identities-and-approvals.md),
  "Implementation outline" step 6
- Issues: #298, #305, #311, #312, #473
