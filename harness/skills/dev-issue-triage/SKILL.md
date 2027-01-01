---
name: dev-issue-triage
description: Starts the GitHub triage run on issues PA names by number (/dev-issue-triage 493 450) or by a criterion (/dev-issue-triage all open issues about organon).
disable-model-invocation: true
---

# Start triage on issues

What follows the command names the issues: numbers, or a criterion in plain words. With nothing after it, ask PA which issues.

The rules are in one place, the "Run triage" section of `<core>/skills/github-issues/SKILL.md` (`<core>` is `harness` in the workshop and `.harness` in a consumer). Read it and follow it:

- **Numbers:** `<core>/issue-triage run N…`, with `--repo OWNER/NAME` for another repository of PA's.
- **A criterion:** find the matches as that section says under "Issues that PA names by a criterion", then run them.

Typing this command is PA asking for triage on those issues. The command returns before the runs end: report what it started, and read results with `<core>/issue-triage preview N`.
