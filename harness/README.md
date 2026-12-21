# The harness core in this repository

`.harness/` is the harness core, copied byte for byte from the workshop (`folotp/pa-agent-kit`, its `harness/` folder) at the tag named in `.harness/VERSION`. Never edit a file here: `./dev check` compares every file with `.harness/CHECKSUMS` and refuses any change. To update it, run `/dev-harness-sync` (it opens a sync PR as the bot); PA merges. Read the `commit` line in `.harness/VERSION`. In the workshop, run `git show <commit>:docs/harness-core.md` with that SHA to read the installed contract.

`/dev-help` lists every command for PA and for agents. Its waiting items come from local checks. The index also lists repository agent workflows and documented manual steps. `/dev-status` also asks GitHub. Each one ends with `done:`, `left for PA:` and `next:` lines.

Repository scripts can source `.harness/lib/ending.sh` to print the same three lines. Use `terminal_step "$repo_root" "./dev setup"` to format a terminal command for the primary checkout registered by Git, including from a linked worktree. Paths under the home directory use `$HOME`.

A repository can name its kept root files in a top-level `harness.toml` array such as `keep_root = ["CLAUDE.md"]`. `/dev-harness-sync` reports whether the corresponding core templates changed, and adds the core guard entry to a kept hook binding file that lacks it (or names the exact entry when it cannot). A unique previous-template guard in a retained binding is replaced in place. A conflicting group stops the sync and its JSON location is reported. Sync validates the migrated consumer with offline checks and full CI before publishing. The Terminal handoff reuses the named worktree and checks the expected candidate before continuing. A root file that is still the previous core's template needs no entry: the sync updates it.

## Verbs (`./dev`)

| Verb | What it does |
|---|---|
| `preflight` | Check `worktree DEST BRANCH`, `setup`, `check` or `ci` in the current execution context. A consumer can declare public HTTPS discovery URLs by check name in the optional `[check_endpoints]` table. |
| `setup` | Installs the pinned tools of `mise.toml` and the core's git hooks, each only when missing or different. Once per clone, in PA's own terminal (the agent sandbox can write neither mise's directories nor `.git/config`); with nothing to install it also passes in the sandbox. |
| `check` | Tools under mise, `.harness/` against its checksums, the git hooks, the core checks below, then the repository's own offline `check`. Before every commit. |
| `ci` | The same, then the core command index, operator documentation and every check of `harness.toml`'s `[checks]`, in order. Before every push; CI runs it too. |
| `update-local-repo` | Brings the main checkout's `main` up to GitHub's (fetch, fast-forward only), runs `setup`, prunes merged branches (with a bot token), and says when the agent must restart. Refuses, changing nothing, on uncommitted files or local commits GitHub lacks. When the agent sandbox refuses a path of the fast-forward, it restores the checkout and ends with the whole verb for PA's terminal (see below). `/dev-update-local-repo` runs it as your bot. |
| `gate`, `apply` / `deploy` | The release gate, in a repository with a `[gate]` table (`/dev-check-release-readiness`). |
| `commands dependabot` | Read-only queue of Dependabot PRs into `main`. Use `/dev-merge-dependabot-prs` with the bot wrapper. |
| `commands [args…]` | Opens the local command index. Use `commands list --check` to validate its commands or `commands check-docs [paths…]` to validate operator handoffs. |
| `x <command…>` | Any command under the pinned tools. |
| `<verb>` | The repository's own verbs, from `harness.toml`'s `[verbs]`. |

## Where worktrees live

The shared block of `AGENTS.md` (`templates/AGENTS.shared.md`) sets one rule for every client: each editing agent works on its own named feature branch in its own Git worktree, never sharing either with another agent. Where that worktree lives depends on the session:

| Session | Worktree location | Notes |
|---|---|---|
| Local | `~/Developer/Worktrees/<repo>/` | The only root `/dev-status`, `git-prune-abandoned.sh` and `harness-sync` know. The next section, on the agent sandbox, was probed here (Claude Code on macOS). |
| Cloud | The platform's managed worktree location | No Mac-local path is required or written. The local tools above do not manage it: ADR 0003 row X7 records that a cloud container has no lasting checkout to upkeep or prune. The sandbox section below was not probed in cloud. |

Cleanup: in both, remove the rehearsal worktrees a session made before it ends. Locally, the feature worktree and branch are removed after the merge with `/dev-delete-merged-branches`, at PA's request; a cloud session has nothing lasting to clean.

## Worktrees in the agent sandbox

Probed 2026-12-06 (Claude Code on macOS, issues #184, #191 and #195). Claude Code's sandbox puts `<repo>/.git/worktrees` on its write deny list, inside the allowed checkout, although its write list also names the path. It then re-allows one entry, `.git/worktrees/<name>`, for each worktree the session has entered with its `EnterWorktree` tool. The session's sandbox settings show those entries under `allowWithinDeny`: an entry appears when its worktree is entered, and stays after `ExitWorktree` and after entering another worktree. Everything else under `.git/worktrees` stays read-only: creating the directory, adding a sibling entry, and writing in the entry of a worktree the session never entered, whoever created it. Branch refs (`.git/refs`) stay writable.

The session's writable checkout (`.` in its write list) follows its working directory. While the session is in a linked worktree, the main checkout is read-only to it, entirely and not only its protected agent paths.

What follows for an agent:

- **Create.** `./dev preflight worktree DEST BRANCH` fails in the sandbox with `worktree metadata requires writes`, before anything changes; it still reports a taken destination or branch first. Create the worktree outside the sandbox. In the workshop, `.claude/settings.json` allows `./dev preflight worktree …` and `git worktree add …` and excludes both from the sandbox, so a Claude Code session runs them without a prompt; send each as its own plain command, not chained with `&&`, so that each one matches its rule. Elsewhere, disable the sandbox for that one call. Run the preflight first: `git worktree add -b` creates the branch before it fails on the metadata, and leaves it behind at the base. If that happened, attach the branch with `git worktree add DEST BRANCH` (no `-b`); the preflight names this when it finds the branch.
- **Enter (Claude Code).** Call `EnterWorktree` with `path` set to DEST. Claude Code asks PA once before a session enters a worktree outside `.claude/worktrees/` ("permission-root relocation"), as every worktree under `~/Developer/Worktrees/<repo>/` is. Per Claude Code's worktree documentation, neither an `EnterWorktree` permission rule nor "don't ask again" suppresses that prompt; only `bypassPermissions` mode skips it. So do not add such a rule; expect one approval per entered worktree. Creating the worktree (above) needs none. The sandbox then allows that worktree's metadata, so its git writes (`add`, `mv`, `commit`) run in the sandbox. A restarted session has not been probed: enter the worktree again with `path`. `ExitWorktree` with `keep` returns to the main checkout and leaves the worktree on disk; it never removes a worktree entered by `path`. Do not use `EnterWorktree` with `name`: that creates the worktree in a `worktrees` folder under the checkout's `.claude` directory, outside `~/Developer/Worktrees/<repo>/`.
- **Work.** In the entered worktree, git writes, reads, file edits and `./dev check` run in the sandbox. A worktree that is not entered (another agent's, or any worktree from a client without this rule) needs the sandbox disabled for each git write, one call at a time, because its `index.lock` lives under `.git/worktrees`.
- **Remove.** No session can remove a worktree in the sandbox, not even the one that entered it: the sandbox keeps the worktree's agent paths (`.claude/settings.json`, `.claude/hooks`, `.agents/skills`, `.claude/.cc-writes`, …) read-only, and `git worktree remove` deletes tracked files as it walks the tree before it stops at the first of them, leaving a half-deleted worktree (#203). So `git-prune-merged.sh` and `git-prune-abandoned.sh` refuse the removal up front when they run in an agent sandbox (Claude Code sets `SANDBOX_RUNTIME=1`, Codex `CODEX_SANDBOX`), change nothing, and end with the same command. Their `left for PA:` line then asks PA to approve the agent running it outside the sandbox: the agent runs the `next:` command itself, unchanged, as one call with the sandbox off (`dangerouslyDisableSandbox` in Claude Code), once PA has approved it in the chat. A permission prompt alone is not that approval: in auto mode a classifier may answer it. A removal that still fails part-way outside the sandbox restores the worktree's tracked files before it reports the failure. Run the cleanup from the main checkout, never from inside the worktree being removed. The prune script recognizes the empty `.claude/.cc-writes` folder that Claude Code leaves in an entered worktree as a disposable artifact (#198).
- **Update.** Run `./dev update-local-repo` from a session in the main checkout: in Claude Code, leave a worktree with `ExitWorktree` and `keep` first. From inside a linked worktree the main checkout is read-only, so the verb refuses before fetching, changing nothing, and ends with the whole verb (#195). In the main checkout, the sandbox still keeps some agent paths read-only (settings, skills, agent definitions). When the incoming commits change one, git stops part-way with `unable to unlink old '…': Operation not permitted`. The verb puts back the paths git had already written, leaves `main` at its old commit, and ends with the whole verb. A setup step the sandbox refuses (mise's directories, `.git/config`) ends the same way. In each case the agent runs that `next:` command itself with the sandbox off for one call, as for a removal, once PA has approved it in the chat.

The ending helper `handoff_note` in `lib/ending.sh` writes these `left for PA:` lines, and `agent_sandbox` there detects the sandbox. Decision records: the workshop's `harness/docs/adr/0004-branch-and-worktree-cleanup-without-pas-terminal.md`, whose decision 2 is amended by `harness/docs/adr/0005-chat-approval-before-an-unsandboxed-handoff.md` (PA's chat approval before an unsandboxed handoff; that record is the source of truth for the rule).

No core verb creates a worktree: the preflight already refuses before any change, and the creation itself must leave the sandbox either way.

## Core checks (`./dev check` and `./dev ci`)

Both commands check the generated GitHub approval bindings against the core policy. See [GitHub approvals](github-policy.md) for the decisions, PA's approval queue and how to regenerate the bindings.

- **Pins** (`check-pins.rb`; the `.rb` extension lets CodeQL's Ruby extractor find it, issue #193): every `uses:` in `.github/workflows/` and `.github/actions/**/action.yml` names a full 40-character commit SHA, with the version in a comment (`@<sha> # v7.0.1`); a local `./` action and a digest-pinned `docker://` image pass.
- **Dependabot** (`check-dependabot`): with workflows, `.github/dependabot.yml` has a `github-actions` entry with `cooldown: default-days:` of 7 or more, and lists every local action that calls a remote one under `directories` (for example `"/"` and `"/.github/actions/*"`). Schedule, groups and prefix are the repository's.
- **Skill links** (`skill-links`) verifies discovery links against the synced skill directories and reports missing, conflicting or retired links.
- **Guard bindings** (`check-bindings`): `.claude/settings.json`, `.codex/hooks.json` and `.agents/hooks.json` each call `.harness/guard`. A repository with its own file merges the `PreToolUse` entry of `.harness/bindings/<file>` into it, including the template's failure handling.
- **Shell scripts** (`check-shell`): no shell script of the core uses a here-document (`<<`) or a here-string (`<<<`). macOS bash 3.2 writes those to a temp file in `/tmp` or the current directory and ignores `TMPDIR`, so the agent sandbox refuses them in a linked worktree and `./dev` stops before any check. Feed the command with `< <(printf '%s\n' "$var")` instead, or a pipe in a `/bin/sh` script. Each `mktemp` also names its template on the same line, under `TMPDIR` (`mktemp -d "${TMPDIR:-/tmp}/name.XXXXXX"`): macOS `mktemp` without one (bare, `-d` or `-t prefix`) ignores `TMPDIR` and writes to the per-user `/var/folders` directory, which the sandbox refuses.

## Decision records

The core's architecture decisions, including issue triage, are in the workshop's [harness ADR log](https://github.com/folotp/pa-agent-kit/tree/main/harness/docs/adr). They do not sync: this folder holds only what a consumer's agents need to operate the core.

## Operator documentation

Core CI validates the root agent instructions and the shipped token guide. Add repository operator Markdown files or directories to the top-level `operator_docs` array in `harness.toml` to check them too. Existing repositories can add directories as they migrate their operator handoffs. A one-time check accepts explicit repo-root paths.

Name the relevant `/dev-…` command in the same paragraph or list item as a raw command. For a handoff that PA performs manually, add a line starting with “No command, because ” and its reason in the same step. The index links to such markers in the root docs, `docs/` top-level subdirectory READMEs and configured paths.

## What the sync writes, and what it leaves to the repository

- Replaced as a whole: `.harness/`. Replaced between its markers: the shared block of `AGENTS.md`.
- Written only when absent, then the repository's own: `dev`, the three binding files, `CLAUDE.md` (first line `@AGENTS.md`), `AGENTS.md` (`.harness/templates/AGENTS.md`), `.github/dependabot.yml` (`.harness/templates/dependabot.yml`). A differing `dev`, binding or `CLAUDE.md` stops the sync unless kept on purpose.
- A first local sync can seed the missing mise-bump workflow. PA pushes that branch through `/dev-run-with-owner-token`. Bot sync PRs leave workflows to a separate owner step. The CI workflow is always reported separately. `.harness/templates/ci.yml` is the skeleton (pinned mise, `./dev setup`, `./dev ci`); copying it is PA's push, because a bot cannot push a workflow file.
- Never touched: `harness.toml`, `mise.toml`, `mise.lock`.

## Guard and tokens

The guard (`.harness/guard`) refuses PA's actions (merge, ready, push to `main`, force push, published release, skipped hooks, `git branch -D`) and names the sanctioned way in the same line. A refusal is final. Run what it names or tell PA. Agents act on GitHub as their bot through `.harness/gh-token.sh <bot> -- …`. PA's own token is released one command at a time with `owner -- …`, documented in `.harness/gh-token.md`.

Set the top-level `secret_paths` array in `harness.toml` to protect paths named by the three clients. The helper uses system Python and works alongside each client's filesystem permissions. For a Codex permission profile, start Codex without `-s` and omit `sandbox_mode` from loaded configuration.

`/dev-status` reports merged branches, branches whose upstream is absent or gone and that have no open PR, and linked worktrees outside `~/Developer/Worktrees/<repo>/`. Use `/dev-delete-merged-branches` when a merged PR contains the local commits, including equivalent changes after a rebase. Use `/dev-delete-abandoned-branches <branch>` to review the exact tip, local commits and worktree of an abandoned branch, then get PA's decision for that branch. Agents only preview: PA runs the deletion command the preview prints in a terminal, and the guard refuses it to agents. Both commands preserve `main`, `master` and the repository's standing branches in `harness.toml` under `protected_branches`.

## Clients and session kinds

Everything a repository ships or runs (the core and its bindings, plugins, skills, commands, hooks, agents, MCP configuration, workflows, scripts, and the instructions about them) works the same in each client (Claude Code, Codex, Antigravity) and each session kind (local on PA's Mac, cloud): the same result, or the same documented refusal with the same `next:` step.

- A client adapter (a binding, a `CLAUDE.md` note, a cloud setup script, a twin MCP tool prefix) is how parity is reached, not an exception, as long as the policy it adapts has one implementation.
- A difference is allowed only when PA approves it explicitly and the repository's decision log records it: what differs, where, why, and what an agent does there instead.
- Any other difference is a bug: open an issue with the component label rather than working around it. Review flags it as P1.

Decision and the workshop's own exceptions: [ADR 0003](https://github.com/folotp/pa-agent-kit/blob/main/docs/adr/0003-same-behavior-in-every-client-and-session-kind.md).

### Cloud sessions

A cloud session has no mise: `./dev` stops with `mise not found` and installs nothing. Install mise with its official installer (it lands in `~/.local/bin`, where `./dev` looks), then run `./dev setup`.

## CI lessons

- A workflow that calls the Claude action must fail its job when the action's result says `is_error: true`: the action itself can end green after an error (a credit or a permission failure), and the review is then silently missing.
- One required check per repository: with several jobs, a final job with `if: always()` and `needs:` every other job fails unless each succeeded (see the comment in `.harness/templates/ci.yml`).

## Harness review

The twice-yearly harness review (probes of the agents, pins, specs) runs in the workshop, not here. Report a workaround or a broken pointer to PA, who carries it there.


## Release lock

If a release lock survives a stopped process, suspend new releases and baseline changes in every worktree of the clone. Inspect the owner PID, the foreground release and any target-side job. Wait for each to finish. Verify the target SHA against the release record. With the clone quiescent, remove only the inspected stale PID symlink. If the target and record disagree, use the terminal baseline procedure with the verified target SHA before retrying. An unfamiliar lock object requires investigation.

## Runtime and adoption checks

Workflow inspection requires Ruby with its bundled Psych parser. The pin check reads block and flow YAML and rejects ambiguous declarations with a repair message. The CI advisory recognizes an unconditional standalone `./dev ci` run step using the default shell and directory. Review other arrangements manually. The Dependabot check requires workflow-root coverage as well as coverage for each local action using a remote action.

Setup checks the active hook directory and both regular executable Git hooks. It also checks the on-disk registration of each synchronous command hook. Client trust, restart and runtime activation are verified in the adopting client. The gate uses system Git and a trusted installation of `gh` in a system or Homebrew bin directory before invoking mise. The normal wrapper requests a one-repository read-only token. The gate cannot establish the permissions of an arbitrary credential supplied by a caller.
