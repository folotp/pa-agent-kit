---
name: dev-clean-up-diff
description: Stopgap for Codex and Antigravity, which have no built-in cleanup (Claude Code uses /simplify). Simplify a change and remove duplication before its independent review, keeping behavior. Use after the code works and before the Normal or Sensitive review of docs/protected-main.md. Not a bug hunt and not a review.
argument-hint: "[base-ref]"
disable-model-invocation: true
compatibility: "Requires a feature worktree with a committed or uncommitted diff against the PR base. For Codex and Antigravity, local or cloud; Claude Code uses its built-in /simplify."
---

# Clean up a diff before review

A stopgap for clients without a built-in cleanup. Delete it when Codex and Antigravity have one (exit condition in [`docs/protected-main.md`](../../../docs/protected-main.md), 'Client bindings').

The cleanup pass of the review tiers ([`docs/protected-main.md`](../../../docs/protected-main.md), 'Reviews'): it runs before the independent review, so that review sees the final code. It is optional for Prose changes and manifest-only edits. It changes structure, never behavior. The tiers, the PA-only review levels and the unverified rule are stated there, not here.

## Scope

1. Base ref: the argument, else the PR base.
2. Changed files: `git diff --name-only <base>...HEAD`, plus `git status --short` for uncommitted work. Touch only lines the change added or edited, and the nearest code needed to remove a duplicate of them.

## Pass

For each changed hunk, in this order:

1. **Duplication.** For each function, script, skill or document the change adds, look for an existing one that already does the job, files outside the diff included. A copy usually has a different name, so `git grep` the body's distinctive expressions (a regex, a constant, a command, a sentence), not the new name, and list sibling modules only where the grep hits. Reuse the existing one and delete the copy. Two copies of one policy become one authoritative text that the other place links to.
2. **Simplification.** Remove dead code, unused parameters, needless wrappers, single-use indirection, redundant conditions and comments that restate the code.
3. **Altitude.** Move logic to the level that owns it (a shared script instead of an inline copy per client; a core file instead of a workshop one) only when the repository already has that level.
4. **Explanatory text.** Keep or add a comment or doc line only for a non-obvious contract, side effect, failure behavior or reason (`AGENTS.md`, 'Code and documentation').

## Guardrails

- Preserve behavior: no new feature, no changed interface, no changed message that a test or document quotes.
- No new dependency (flag it to PA instead). Do not weaken a gate, guard, hook, test or refusal.
- Leave alone any file that says its defects are intentional, such as `tests/fixtures/`.
- Run `./dev check` once at the end (`/dev-run-ci-locally` explains a failure). A cleanup that turns a check red is reverted, not patched.

## Report

Files changed; each duplicate removed and what replaced it; each simplification in one line; anything left alone on purpose. The independent review runs next on the result.
