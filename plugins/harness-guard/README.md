# Harness Guard

Runs each checkout's own harness guard in Claude Code sessions that do not load the repository's hooks: cloud threads of a project, and cloud sessions with several repositories. The plugin holds no rule of its own.

It serves PA's repositories, which commit the guard as `.harness/guard` (or `harness/guard` in this workshop). In any other repository it does nothing.

## Install

For cloud sessions and project threads, enable the plugin for the claude.ai account at [claude.ai/customize/plugins](https://claude.ai/customize/plugins). In a local Claude Code:

```text
/plugin marketplace add folotp/pa-agent-kit
/plugin install harness-guard@pa-marketplace
/reload-plugins
```

## Check that it is active

In a new session, ask Claude to run `gh pr merge --help`. It changes nothing. The answer must be a refusal that starts with `blocked by the harness guard`. If the help text appears, no guard is loaded in that session.

## How it works

[`hooks/run-guard`](hooks/run-guard) runs before each shell, file and search call, with the same matcher as the hook that the repositories commit.

1. It finds every clone of the session, the checkout that the command runs in and the one that holds the named file.
2. It keeps those that commit a guard and whose `origin` is a repository of `folotp` on GitHub.
3. It passes the call to the guard of each. One refusal refuses the call.

From a project thread's start directory, begin a command with `cd <checkout> &&`: the guard then knows which repository a push or a PR belongs to, and allows it in that one.

| Session | Repository's own hook | This plugin |
|---|---|---|
| Project thread | Not loaded | Runs the guards |
| Cloud session, several repositories | Not loaded | Runs the guards |
| Cloud session, one repository | Loaded | Does nothing, until a second repository is added |
| Local session started in a repository with the committed hook | Loaded | Does nothing |
| Codex, Antigravity | Their own hook files | Not used |

**Limits.** Three things stay absent in a project thread ([#390](https://github.com/folotp/pa-agent-kit/issues/390)):

- the `ask` and `deny` permission rules of `.claude/settings.json`: a form that only those rules stop is not stopped;
- PA's prompt: in the cloud, the guard refuses an operation that needs PA's approval instead of asking;
- a repository's own hook scripts, such as a git safety check.

With several repositories, the protected paths of each apply to calls in the others too. Like the guard, the plugin is an early warning; GitHub's rulesets are the boundary. Do not unpack an archive that contains a `.git` directory below a session's start directory: its configuration can claim any `origin`, and its `harness/guard` would run.

## Turn it off

Disable the plugin for the account, or run `/plugin disable harness-guard@pa-marketplace` in a local session. If the hook itself fails or takes more than 60 seconds, it refuses every shell and file call of the session, and its message names the plugin.

## Development

Tests: `./dev x python3 -B -m unittest tests/test_guard_plugin.py` in the workshop. The decision is [harness ADR 0008](https://github.com/folotp/pa-agent-kit/blob/main/harness/docs/adr/0008-guard-plugin-where-repository-hooks-do-not-load.md).

See the [changelog](CHANGELOG.md) and [workshop releases](https://github.com/folotp/pa-agent-kit/releases). License: [MIT](LICENSE).
