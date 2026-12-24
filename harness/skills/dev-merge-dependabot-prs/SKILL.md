---
name: dev-merge-dependabot-prs
description: Lists open Dependabot PRs in review order and identifies what blocks each one. Use when PA requests Dependabot triage or merge ordering.
---

# Triage Dependabot pull requests

`<core>` is `.harness` in a repository that syncs the core and `harness` in the workshop.

```sh
<core>/commands dependabot
```

The command considers open Dependabot PRs into `main`. It puts GitHub's clean,
mergeable PRs in oldest-first order and shows each exact head commit. The queue
is read-only. Inspect the first PR's diff, checks and review at that head.

Then prepare the merge for PA, who does it in GitHub: give the PR's link, the full
head commit you reviewed, what the update changes, and the step: "Check that the
last commit is `<head>`, then select **Squash and merge**." Name the method that
the repository allows. If the head moved since your review, review again before
handing it over. Run the queue again after each merge, because the base, checks
and reviews of the next PR changed.

Relay the command's three ending lines verbatim.
