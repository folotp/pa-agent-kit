# GitHub issues

Two skills of PA's harness core, for the chat clients that have no checkout of a repository:

- `github-issues` does every issue action in PA's repositories. Where a shell and a harness checkout exist, it runs the `issue-triage` command; in a chat, it uses the client's GitHub connector for what that connector offers, and says what it cannot do.
- `dev-file-upstream` prepares a post for a repository that PA does not own. PA submits it.

## Where to install it

Install it in the chat apps only. A repository with the harness already has both skills in its core, at the version of its command, so do not enable this plugin for Claude Code or Codex sessions there: they would load each skill twice.

## Where the skills come from

`skills/` is generated from `harness/skills/`. Edit the core's copy, then run from the repository root:

```sh
python3 -B tools/workshop/issue_plugin.py --write
```

`./dev check` fails when the copies differ. A change of a skill needs a version bump of this plugin.
