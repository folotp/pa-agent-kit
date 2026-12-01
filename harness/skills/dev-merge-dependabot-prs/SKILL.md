---
name: dev-merge-dependabot-prs
description: Lists open Dependabot PRs in review order and identifies what blocks each one. Use when PA requests Dependabot triage or merge ordering.
---

# Triage Dependabot pull requests

Use the repository's tracked bot wrapper in read-only mode to run the queue.
Discover `<core>` and apply the per-command rules in `AGENTS.md`.

```sh
<core>/gh-token.sh <bot> --read-only -- <core>/commands dependabot
```

The command considers open Dependabot PRs into `main`. It puts GitHub's clean,
mergeable PRs in oldest-first order and shows each exact head commit. The queue
is read-only. Inspect the first PR's diff and review before giving PA its number
and exact head. PA performs each merge. Run the queue again after each merge to
read the current base, checks and reviews.

Relay the command's three ending lines verbatim.
