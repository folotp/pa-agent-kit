# 0002 — Let the repository admin bypass main's ruleset in pull requests only

- **Status:** Accepted
- **Date:** 2026-12-06
- **Deciders:** PA
- **Consulted:** Claude (implementation, issue #196)
- **Amends:** [0001](0001-protect-main-with-a-ruleset.md): the empty bypass
  list of the `main` ruleset. The ruleset itself, its rules and the baseline's
  read-back stay as 0001 decided.

## Context and problem statement

ADR 0001 protects `main` with a repository ruleset whose bypass list is empty.
PA is the only code owner (`.github/CODEOWNERS`), and GitHub never lets a pull
request's author approve it. With no bypass, a pull request that PA opens can
never get its code-owner approval and can never merge; every change has to come
through an agent's pull request. PA needs to merge PA's own pull requests.

## Decision drivers

- PA must be able to merge PA's own pull requests.
- `main` still changes only through a pull request: no direct push, force push
  or deletion by any account, the owner token included.
- GitHub offers no setting that lets an author approve their own pull request.

## Considered options

1. Keep the empty bypass list (ADR 0001).
2. Add a second code owner who can approve PA's pull requests.
3. Lower the required approvals to zero and drop code-owner review.
4. Add the repository-admin role as a bypass actor in `pull_request` mode.
5. Add the repository-admin role as a bypass actor in `always` mode.

## Decision outcome

**Chosen option: 4, a repository-admin bypass in `pull_request` mode**, because
it lets PA merge PA's own pull requests while keeping every change to `main`
inside a squash-merged pull request.

In `pull_request` mode an admin can merge a pull request whose requirements are
not met by choosing to bypass the rules in the merge box; GitHub records the
bypass on the pull request. Direct pushes, force pushes and deletion stay
blocked for every account. On a personal repository the repository-admin role
is the owner, PA. The settings baseline records the bypass as
`{"role": "repository_admin", "mode": "pull_request"}` and the read-back
requires it exactly.

### Positive consequences

- PA can merge PA's own pull requests.
- No account can push to, force-push or delete `main`.

### Negative consequences and accepted trade-offs

- PA can merge any pull request, an agent's included, without a green check,
  an approval or resolved threads. The bypass is a deliberate act in the merge
  box and is recorded on the pull request, but it is not prevented. The owner
  token can do the same through the API (`gh pr merge --admin`), so agents never
  prepare a merge that uses the bypass.
- The harness review guideline flags a gate losing a protection. This decision
  is that loss, accepted by PA for pull request merges only.

## Pros and cons of the options

### Option 1: empty bypass list

- Pro: binds every account at merge time too.
- Con: PA's own pull requests can never merge.

### Option 2: a second code owner

- Pro: keeps every merge behind an approval.
- Con: needs another trusted person; a bot's approval does not count as a code
  owner's.

### Option 3: no required approval

- Pro: no bypass actor.
- Con: drops the approval for agents' pull requests too, which is the review
  the protection exists for.

### Option 4: admin bypass in `pull_request` mode

- Pro: all changes still go through a pull request; PA can merge PA's own.
- Con: PA, and the owner token, can merge a pull request past its checks.

### Option 5: admin bypass in `always` mode

- Pro: PA can also recover by pushing directly.
- Con: the owner token can push to, force-push or delete `main`; this was the
  state found on 2026-12-06 and removed under ADR 0001.

## Links

- [ADR 0001](0001-protect-main-with-a-ruleset.md); issue #196; PR #199.
- [`docs/protected-main.md`](../protected-main.md).
