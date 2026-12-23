---
name: dev-github-settings-fix-drift
description: Prepare the GitHub settings changes that bring a repository back to the workshop baseline, for PA to make in GitHub, and verify the result by reading it back.
argument-hint: '<owner/repo> --profile <plain|live>'
disable-model-invocation: true
compatibility: "Requires the workshop checkout and GitHub CLI with the session's own credential. PA changes the settings in GitHub."
---

Run `/dev-github-settings-check-drift` first, with the profile and any required check name of the repository. Only PA changes repository settings, in GitHub: never prepare a command or a credential for it.

Give PA one numbered list, grouped by settings page so that PA opens each page once:

1. For each `PA sets` line: the link, GitHub's name of the setting, the value to choose and the current value.
2. For a missing ruleset: save the printed JSON to a file PA can open, then the link to the Rulesets page and **New ruleset → Import a ruleset**. For a ruleset that differs, name only the rules to change.
3. For each `PA checks` line: the link and the value to confirm.

When PA says it is done, run `/dev-github-settings-check-drift` again and relay the read-back. Report a setting that this credential cannot read as confirmed by PA, not as verified. CODEOWNERS changes use an ordinary pull request.
