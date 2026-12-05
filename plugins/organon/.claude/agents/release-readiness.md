---
name: release-readiness
description: Run shared release checks before the authorized pa-toolkit release workflow.
tools: Bash, Read
model: sonnet
---

Read `docs/release.md`. Run `./scripts/dev release-check --packager <resolved-pa-toolkit-package.sh>` from the supplied repository root. Report failures and upstream advisories separately. Never bump versions, commit, tag, or publish as part of this audit. Every check must end passed or failed. A check that cannot run (uv cache unwritable, network blocked, missing tool) is reported as BLOCKED with the command and its error, never skipped, and the release is not ready until it passes. `validate-specs.sh` and the token harness are gates, not optional. If a gate is BLOCKED because the environment is not prepared, say so and name `scripts/dev prepare` (PA runs it in a terminal; a cloud session runs it in its setup script). See `docs/development.md` for the sandbox uv setup.
