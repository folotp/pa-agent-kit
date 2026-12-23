---
name: dev-repo-create
description: Set up a new GitHub repository from a released harness with the plain or live settings profile, through a setup pull request and prepared settings steps for PA.
argument-hint: '<checkout> --profile <plain|live> [--dry-run]'
disable-model-invocation: true
compatibility: "Requires the workshop checkout, Git, and its pinned tools. PA creates the repository, merges and changes its settings in GitHub."
---

Use the workshop checkout. Collect the profile, the repository name and its visibility. Never prepare a command that uses PA's credential: PA's steps are in GitHub.

1. **PA creates the repository.** Give PA the link `https://github.com/new?owner=<owner>&name=<name>&visibility=<private|public>` and the choices: **Add a README** on, so that `main` exists, no .gitignore and no license. Then the access: the agent account as a collaborator (`https://github.com/<owner>/<name>/settings/access`) and, until the Apps leave local sessions, the three agent Apps (`https://github.com/settings/installations`). Clone it when PA is done.
2. **Plan.** Run `python3 -B ./tools/new-repo/init.py <checkout> --profile <profile> --dry-run` with the arguments quoted. This needs no token. Report any conflict before continuing.
3. **Prepare the files.** On a named branch of the clone, run the same command without `--dry-run`. It installs the core and the starter files, and activates the hooks. Run `./dev ci` there.
4. **Open the setup pull request.** Its commit adds workflow files, so the push needs PA's approval: follow the `workflow_file` row of the [GitHub policy](../../../harness/github-policy.md). A bot App cannot push workflow files; use the agent account's credential (`gh auth status` shows it). Open a draft PR and give PA its link to review and merge.
5. **Prepare the settings.** After the merge, run `/dev-github-settings-fix-drift` for the repository: it lists each setting for PA with its page and value, then verifies the result.
