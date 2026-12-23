---
name: dev-github-settings-check-drift
description: Read GitHub repository settings against the workshop baseline and list what differs, what PA must check, and the browser checks, each with its page and expected value.
argument-hint: '<owner/repo> --profile <plain|live> [--dry-run]'
disable-model-invocation: true
compatibility: "Requires the workshop checkout and GitHub CLI with the session's own credential."
---

Use the workshop checkout. Collect the repository and its profile. If its CI check name differs from the starter, include the repository's existing check name as `--required-check "<name>"`.

Run the read yourself. Locally:

```bash
./harness/gh-token.sh <bot> --repo "<owner/repo>" --read-only -- python3 -B ./tools/new-repo/settings.py check "<owner/repo>" --profile "<profile>"
```

In a Claude Code cloud session, run the `python3` command alone. For an offline plan, add `--dry-run` without the wrapper.

GitHub hides some settings from an account that does not administer the repository. Those lines start with `PA checks` and are unverified, never a match. Relay them with the differences (`PA sets`), any ruleset to import, and the browser checklist, keeping each link and value. Exit 1 indicates verified drift. Exit 2 indicates an error that needs diagnosis.
