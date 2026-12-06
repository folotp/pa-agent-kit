# 0001 — Protect main with a repository ruleset and no bypass

- **Status:** Accepted; the empty bypass list is amended by [0002](0002-admin-pull-request-bypass-on-main.md)
- **Date:** 2026-12-06
- **Deciders:** PA
- **Consulted:** Claude (assessment and implementation, issue #196)

## Context and problem statement

`main` was first protected with classic branch protection (#46), and the
new-repository settings baseline (`tools/new-repo/`, #111 and #112) applied the
same classic protection to every repository it provisions. Release tags were
already protected by a repository ruleset, `release-tags`.

A repository ruleset named `main` was created for this repository's `main` on
2026-12-05, and on 2026-12-06 `main` had no classic protection left. The
ruleset had one gap: the ruleset
listed PA's own account as a bypass actor with mode `always`. The documentation
said protection was enforced for administrators, but the owner account, and so
any command run with the owner token, could push to `main`, force-push, delete
it or merge without the required check and approval.

The repository files still described and applied classic protection, so a new
repository would have received classic protection, and a read-back of this one
would have reported drift. A decision was needed on which mechanism the baseline
records and on who may bypass it.

## Decision drivers

- A protection must bind every account, including the owner's: a person merges,
  and no credential, PA's included, may bypass the gate (the shared block of
  `AGENTS.md`).
- One mechanism for branch and tag protection, read back by one code path.
- The agents' GitHub Apps hold no Administration permission. They cannot read
  classic protection, but any client can read the rules that apply to a branch
  (`GET repos/<owner>/<repo>/rules/branches/main`), anonymously for a public
  repository.
- Settings outside the baseline that PA adds by hand, such as a code scanning
  rule, must survive a baseline correction.

## Considered options

1. Keep classic branch protection in the baseline, and the tag ruleset beside it.
2. Protect `main` with a ruleset, keeping PA as a bypass actor (`always` or
   `pull_request` mode) so that PA can merge a PR nobody else can approve.
3. Protect `main` with a ruleset with an empty bypass list.

## Decision outcome

**Chosen option: 3, a `main` ruleset with an empty bypass list**, because it is
the only option where the protection binds the owner token as the documentation
already states, and it puts branch and tag protection under one mechanism that
agents can verify.

The ruleset records these rules, all live on this repository since 2026-12-06:

- deletion and non-fast-forward updates blocked;
- the required check (`Marketplace validation` here, `Core checks` in a new
  repository's starter), with the branch up to date before merging;
- a pull request with one approval, code-owner review, stale approvals
  dismissed, every review thread resolved, and squash as the only merge method.

The baseline treats these rules as a floor. A rule or parameter it does not
name stays as GitHub or PA set it, and a required check keeps the app that
reports it. The bypass list, the target branch and the enforcement must match
exactly. Classic protection still found on `main` is reported for PA to remove
and is never written or deleted by the tool.

### Positive consequences

- No account can bypass `main`'s protection, including through the owner token.
- One read-back path for both rulesets in `tools/new-repo/settings.py`.
- Agents can check the protection that applies to `main` without
  Administration access.
- Resolved review threads become a requirement instead of a target, so an open
  Codex finding cannot be merged past by accident.

### Negative consequences and accepted trade-offs

- A PR that PA opens cannot merge: PA is the only code owner and GitHub refuses
  self-approval. Changes go through an agent's PR, which PA approves. Adding a
  second code owner, or a `pull_request` bypass for PA, would be a new decision.
- Every review thread must be resolved, including trivial ones.
- ha-config and network-config are private repositories on a personal account,
  where GitHub accepts a ruleset but does not enforce it (ha-config's ADR 0008).
  For them the decision takes effect only when they move to an organization;
  until then the settings tool reports that the ruleset requires a plan.

## Pros and cons of the options

### Option 1: classic branch protection

- Pro: already implemented in the baseline.
- Con: needs Administration access to read, so agents cannot verify it.
- Con: two protection mechanisms and two read-back paths.

### Option 2: ruleset with PA as a bypass actor

- Pro: PA can merge PA's own PRs, which otherwise lack a code-owner approval.
- Con: the owner token can bypass the gate (in `always` mode, also by pushing
  directly), which contradicts the shared rule that no credential bypasses
  `main`'s protection.

### Option 3: ruleset with an empty bypass list

- Pro: binds every account; matches the documented contract.
- Con: PA's own PRs cannot merge; changes go through an agent's PR.

## Links

- Issue #196 (this change); #46 (first protection of `main`); #111 and #112
  (new-repository settings baseline).
- [`docs/protected-main.md`](../protected-main.md),
  [`docs/new-repository.md`](../new-repository.md).
- GitHub: [About rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets).
