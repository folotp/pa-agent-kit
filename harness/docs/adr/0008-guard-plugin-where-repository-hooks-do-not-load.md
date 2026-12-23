# 0008 — A plugin runs the guard where Claude Code does not load the repository's hooks

- **Status:** Accepted
- **Date:** 2026-12-23
- **Deciders:** PA

## Context and problem statement

The guard reaches Claude Code through a hook in the repository's `.claude/settings.json`. Claude Code does not load that file's hooks, permission rules and `env` in the cloud threads of a project, whatever the number of repositories, nor in a cloud session with several repositories (code.claude.com, "Settings in cloud sessions", read 2026-12-23). A test in a project thread with one repository confirmed it: `git push --force --help` and `gh pr merge --help` both ran ([#390](https://github.com/folotp/pa-agent-kit/issues/390)). PA's private repositories have no ruleset on GitHub, so the guard is their only barrier (#262).

## Decision drivers

- One guard and one policy file, kept in each repository.
- Works for every repository of PA, private ones included, without a step per environment.
- Rests on behavior that was seen to work, or that is documented.

## Considered options

1. A plugin whose hook runs the checkout's own guard, enabled once on PA's claude.ai account.
2. The cloud environment's setup script writes the hook into the container's user settings.
3. No project threads for this work: cloud sessions with one repository, or Remote Control.
4. An exception in root ADR 0003.

## Decision outcome

**Chosen option: 1** (PA, 2026-12-23): the plugin [`harness-guard`](../../../plugins/harness-guard/README.md).

- The plugin holds no rule. It passes each call to the guards of all the session's clones, and of the checkout it runs in or names a file of. One refusal is enough. Choosing only the clones that a command concerns was tried and dropped: a glob or a second `cd` escaped the choice.
- It runs only the guard of a checkout whose `origin` belongs to `folotp` on GitHub, because a plugin's hook runs without the trust question that Claude Code asks before it loads a repository's own hooks.
- It does nothing when the session started in a directory that commits the hook, and, in a cloud session, that repository is the only one. A second run there would refuse what the committed `ask` rules bring to PA.
- Elsewhere in the cloud, the guard refuses an operation that needs PA's approval, whatever the permission mode: the `ask` rule it would otherwise rely on is not loaded.
- It is a Claude Code adapter. Codex and Antigravity call the same guard through their own hook files, so no exception to root ADR 0003 is needed.

### Positive consequences

- Project threads and sessions with several repositories get the guard, with the rules of the branch they work on.
- A guard fix reaches them with the repository's next harness sync, without a plugin release.

### Negative consequences and accepted trade-offs

- The rendered `ask` and `deny` rules stay absent there. The guard has to judge those forms itself for the Bash tool, as it does for the context-mode tools. A repository's own hook scripts are absent too: `agent-guard` leaves them to `.claude/settings.json` in Claude Code. #390 stays open for both.
- The vendor may stop running plugin hooks in project threads: [anthropics/claude-code#114226](https://github.com/anthropics/claude-code/issues/114226) reports that it happened on 2026-12-05. Nothing can report a hook that never ran, so a project thread starts with a harmless command that the guard refuses (shared block of `AGENTS.md`).
- With several repositories, the protected paths of one apply to relative paths in the others, so a needless refusal is possible.
- `origin` proves the owner of a clone, not of a directory that arrives with a ready-made `.git`, such as an unpacked archive. Git itself runs programs that such a directory's configuration names, so this adds no new kind of risk, but the plugin runs it on the next call.
- A defect in the plugin's hook refuses the shell and file calls of every Claude Code session of the account until the plugin is disabled. In a session without a checkout of PA's, the hook ends before it runs any guard.

## Pros and cons of the options

### Option 2: setup script

- Pro: no plugin to release.
- Con: no documentation says that project threads read such settings, and it was not tested. It must be pasted into each environment, and it is cached (#259).

### Option 3: no project threads

- Pro: works today, without code.
- Con: gives up unattended project work, or needs the Mac.

### Option 4: exception

- Pro: no work.
- Con: leaves the private repositories without any barrier in project threads.

## Links

- Finding: [#390](https://github.com/folotp/pa-agent-kit/issues/390), under #262.
- Request to the vendor, which would make the plugin unnecessary: [anthropics/claude-code#119934](https://github.com/anthropics/claude-code/issues/119934).
- Root ADR [0003](../../../docs/adr/0003-same-behavior-in-every-client-and-session-kind.md).
