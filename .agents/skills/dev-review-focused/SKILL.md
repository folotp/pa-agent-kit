---
name: dev-review-focused
description: Stopgap for Codex and Antigravity, which have no built-in task-shaped review (Claude Code uses the pr-review-toolkit agents). Review a diff for one concern. `failures` traces swallowed errors and misleading success paths; `tests` finds behavior the tests do not cover and assertions that pass despite a regression. Use when the diff is mostly error handling or tests, as the task-shaped review of docs/protected-main.md. Read-only.
argument-hint: "failures|tests [base-ref]"
disable-model-invocation: true
compatibility: "Requires a feature worktree with a diff against the PR base. For Codex and Antigravity, local or cloud; Claude Code uses the pr-review-toolkit agents. A reviewer that cannot run is reported as unverified."
---

# Task-shaped review

A stopgap for clients without a built-in. Delete it when Codex and Antigravity have one (exit condition in [`docs/protected-main.md`](../../../docs/protected-main.md), 'Client bindings').

The specialist review of the review tiers ([`docs/protected-main.md`](../../../docs/protected-main.md), 'Reviews'). It adds to the tier's evidence and never replaces it. The tiers, the PA-only review levels and the unverified rule are stated there, not here. Read-only: report findings, do not edit.

## Focus

The first argument picks the instructions; apply that file.

| Argument | Concern | Instructions |
|---|---|---|
| `failures` | Swallowed errors, misleading success, lost causes | [references/swallowed-failures.md](references/swallowed-failures.md) |
| `tests` | Behavior the tests miss, assertions that cannot fail | [references/test-gaps.md](references/test-gaps.md) |

With no or another focus, ask which one; where no one can answer (`claude -p`, `codex exec`, a cloud task), stop with `verdict: unverified (no focus given)`. For a diff that is both, read and trace the changes once, apply both files to that reading, and give one verdict.

## Scope

1. Base ref: the second argument, else the PR base. Review `git diff <base>...HEAD` plus uncommitted changes that belong to the PR. Name the base and head SHAs in the report.
2. Read each changed hunk with its enclosing function or section; read the whole file only when the hunk depends on module state. Trace callers, callees and tests only for what the diff changed. Code the diff did not touch counts only when the diff makes it reachable or breaks its assumption.
3. On a Sensitive path, also read the review guidelines in `AGENTS.md`.

## Delivery

The instructions file is the one source of the review. The client cells of 'Client bindings' say how each client hands it to a reviewer; where none can run, apply the steps in this session. Whichever client runs it, the result has the report shape below.

## Report

One line per finding, most severe first, then the verdict:

```text
<path>:<line> | P0|P1|P2 | <failures|tests> | <defect> | <input or state that triggers it> | <fix>
verdict: findings | clean | unverified (<reason>) — base <sha>, head <sha>
```

P0: data loss, security or a lost protection. P1: a wrong result in practice. P2: a minor gap. A reviewer that is absent or fails to run gives `unverified`, never `clean`. The author fixes or answers each finding in the PR.
