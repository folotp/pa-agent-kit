# The harness core in this repository

`.harness/` is the harness core, copied byte for byte from the workshop (`folotp/pa-agent-kit`, its `harness/` folder) at the tag named in `.harness/VERSION`. Never edit a file here: `./dev check` compares every file with `.harness/CHECKSUMS` and refuses any change. To update it, run `/dev-harness-sync` (it opens a sync PR as the agent account); PA merges. Read the `commit` line in `.harness/VERSION`. In the workshop, run `git show <commit>:docs/harness-core.md` with that SHA to read the installed contract.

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
| `update-local-repo` | Brings the main checkout's `main` up to GitHub's (fetch, fast-forward only), runs `setup`, prunes merged branches (with the session's GitHub login), prints how long each step took, and says when the agent must restart. See 'How long an update takes'. Refuses, changing nothing, on uncommitted files or local commits GitHub lacks. When the agent sandbox refuses a path of the fast-forward, it restores the checkout and ends with the whole verb for PA's terminal (see below). `/dev-update-local-repo` runs it. |
| `gate`, `apply` / `deploy` | The release gate, in a repository with a `[gate]` table (`/dev-check-release-readiness`). |
| `commands dependabot` | Read-only queue of Dependabot PRs into `main`. Use `/dev-merge-dependabot-prs`. |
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
- **Remove.** No session can remove a worktree in the sandbox, not even the one that entered it: its agent paths and Git metadata are read-only, and Git can delete tracked files before it reaches a protected path (#203). The shared cleanup module refuses before removal there and restores tracked files after a failed removal outside the sandbox. Run `/dev-delete-merged-branches` or `/dev-delete-abandoned-branches` from the main checkout. For a merged-cleanup handoff, first ask PA in the chat, naming the exact `next:` command and what it changes. Only on a yes, run it unchanged as one call outside the sandbox (Claude Code: `dangerouslyDisableSandbox: true`; Codex: `sandbox_permissions="require_escalated"`). A permission prompt alone is not PA's chat approval. Relay the new output and ending; PA's terminal is the fallback if the call is refused. Abandoned cleanup retains the distinct per-branch approval and client paths in [Shared branch cleanup](#shared-branch-cleanup).
- **Update.** Run `./dev update-local-repo` from a session in the main checkout: in Claude Code, leave a worktree with `ExitWorktree` and `keep` first. From inside a linked worktree the main checkout is read-only, so the verb refuses before fetching, changing nothing, and ends with the whole verb (#195). In the main checkout, the sandbox still keeps some agent paths read-only (settings, skills, agent definitions). When the incoming commits change one, git stops part-way with `unable to unlink old '…': Operation not permitted`. The verb puts back the paths git had already written, leaves `main` at its old commit, and ends with the whole verb. A setup step the sandbox refuses (mise's directories, `.git/config`) ends the same way. In each case the agent runs that `next:` command itself with the sandbox off for one call, as for a removal, once PA has approved it in the chat. Trusting a checkout's `mise.toml` is PA's step: in a fresh clone the verb stops at setup, before the cleanup, until PA has run `mise trust PATH/mise.toml`, so prove the verb end to end in a checkout that PA already trusts.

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

Core CI validates the root agent instructions and the shipped GitHub access guide. Add repository operator Markdown files or directories to the top-level `operator_docs` array in `harness.toml` to check them too. Existing repositories can add directories as they migrate their operator handoffs. A one-time check accepts explicit repo-root paths.

Name the relevant `/dev-…` command in the same paragraph or list item as a raw command. For a handoff that PA performs manually, add a line starting with “No command, because ” and its reason in the same step. The index links to such markers in the root docs, `docs/` top-level subdirectory READMEs and configured paths.

## What the sync writes, and what it leaves to the repository

- Replaced as a whole: `.harness/`. Replaced between its markers: the shared block of `AGENTS.md`.
- Written only when absent, then the repository's own: `dev`, the three binding files, `CLAUDE.md` (first line `@AGENTS.md`), `AGENTS.md` (`.harness/templates/AGENTS.md`), `.github/dependabot.yml` (`.harness/templates/dependabot.yml`). A differing `dev`, binding or `CLAUDE.md` stops the sync unless kept on purpose.
- A first local sync can seed the missing mise-bump workflow. An agent pushes a branch that changes a workflow only after PA's yes to that push, which the pre-push hook asks for. Sync PRs leave workflows to that separate step. The CI workflow is always reported separately. `.harness/templates/ci.yml` is the skeleton (pinned mise, `./dev setup`, `./dev ci`); copying it is a workflow push, so it needs PA's yes too.
- Never touched: `harness.toml`, `mise.toml`, `mise.lock`.

## Guard and GitHub login

The guard (`.harness/guard`) refuses PA's actions (merge, ready, push to `main`, force push, published release, skipped hooks, `git branch -D`) and names the sanctioned way in the same line. A refusal is final. Run what it names or tell PA. `gh` and `git` act on GitHub as the agent account, with the session's own login; the guard refuses a command that prints that credential. No agent holds PA's credential. See `.harness/github-access.md`.

Set the top-level `secret_paths` array in `harness.toml` to protect paths named by the three clients. The helper uses system Python and works alongside each client's filesystem permissions. For a Codex permission profile, start Codex without `-s` and omit `sandbox_mode` from loaded configuration.

`/dev-status` reports merged branches, branches whose upstream is absent or gone and that have no open PR, and linked worktrees outside `~/Developer/Worktrees/<repo>/`. A detached one is reported with the preview `/dev-delete-merged-branches --dry-run --worktree <path>`, which also says when a session may still be using it. Use `/dev-delete-merged-branches` when a merged PR contains the local commits, including equivalent changes after a rebase, or when `origin/main` already does. Use `/dev-delete-abandoned-branches <branch>` for the separate approval workflow below.

## How long an update takes

`./dev update-local-repo` prints one line before its ending, for example `update-local-repo: timing: fetch and fast-forward 1s, setup 1s, cleanup 5s`. An up-to-date run takes seconds; a pull adds one run of the repository's own check. A step that grows over time is a regression to report (#355).

- **Setup.** Setup always verifies the tools, hooks and core checks. The verb skips only the `check` command of `harness.toml`, and only when it last passed on the same commit of a clean main checkout. It keeps that commit ID in `dev-check-passed` in the checkout's Git directory. A failed check, under any verb, removes the record, so the next run repeats it. Ignored files and the environment are not part of that state: if a `check` depends on them, run `./dev check` after changing them. `./dev check`, `./dev setup` and `./dev ci` never skip it.
- **Cleanup.** The merged prune reads pull requests in batches: one request for up to 20 local branches, then one per 100 merged pull requests, shared by all branches. `lib/branch-cleanup.sh` owns these reads. They do not change what counts as merged.

## Shared branch cleanup

`lib/branch-cleanup.sh` owns local branch records, NUL-delimited worktree discovery, protected-name checks, worktree eligibility, removal recovery and exact blocked-action commands. Both prune scripts call its `check_cleanup_worktree` for preview and execution, repeating it immediately before removal with the original status. `/dev-update-local-repo` uses its primary-checkout discovery and delegates cleanup to `git-prune-merged.sh`; `/dev-status` delegates to the same prunes. Names `main`, `master` and the repository's `harness.toml` `protected_branches` are always preserved; invalid configuration stops cleanup.

The module invokes `lib/worktree-artifacts.py`, the sole verified-artifact allowlist, using system Python and never the worktree's interpreter. Its existing rules accept ignored, untracked Finder metadata with its header, generated `.venv` environments whose layout and wheel inventories verify, `__pycache__` directories holding only regular `.pyc` files, and empty real `.claude/.cc-writes` directories at any depth. Links, tracked changes, untracked files and other ignored contents, including `.claude/settings.local.json`, keep the worktree. That file is always kept, and the KEEP line names it, because it can hold local permissions; PA reviews and deletes it, or keeps the worktree. Both previews list the verified artifacts they would remove. Revalidation inspects the contents again even if Git's ignored-directory status line has not changed.

The shared checks preserve in-use, primary, locked, foreign or branch-switched worktrees and indexes that hide changes. Abandoned cleanup also keeps missing worktrees; merged cleanup retains its existing stale-registration recovery. Sandbox detection and general handoff wording come from `lib/ending.sh`; cleanup command rendering and partial-removal recovery live in the cleanup module. A failed removal preserves the branch. Only Git's explicit filesystem-removal error permits restoring missing tracked files; a dirty-worktree refusal or unknown failure preserves deliberate deletions and existing edits. A file or symlink blocking a tracked parent directory also prevents recovery. It verifies the recovered worktree again. A missing directory, refused restoration or newly dirty worktree requires inspection before another deletion approval; merged cleanup and repository update relay that inspection step too. The KEEP reason preserves the recovery blocker, and inspection includes ignored files. An ambiguous registration produces a per-branch KEEP without aborting a merged-prune batch or losing its accumulated summary. Merged discovery requests names only; upstream divergence is computed only for abandoned eligibility.

Immediately before removal, execution rechecks the full tip, registration, symbolic branch and hidden index flags after artifact verification, compares Git status again after the scan, and verifies artifact contents again even when an ignored directory's status line is unchanged. Immediately before recovery and each restored path, the original Git file, Git directory, branch and registration must still identify the same checkout. Recovery addresses the original Git directory and worktree explicitly, so it cannot discover an enclosing repository instead. Physical-path comparisons preserve trailing newlines, and handoffs encode control characters on one output line so update can relay them. The shared GitHub-origin function retains each caller's existing grammar: standalone merged cleanup keeps its HTTPS userinfo and SSH-configured URL compatibility, while abandoned/status retain their stricter refusals. Failure output never echoes raw origin URLs. These are revalidation checks, not an atomic filesystem lock: a process writing after the final check can still race cleanup. Close active editors and sessions for a worktree being removed.

Eligibility and approval remain distinct. Merged cleanup requires proof that every commit landed: the complete merged-PR proof, including squash merges, or a tip that is an ancestor of `origin/main` with no open PR from the branch. Abandoned cleanup refreshes origin, requires no current upstream or open PR, previews the full tip, commits and artifacts, and asks PA separately for each branch. It revalidates the approved tip and all checks before deletion. In an attended Claude Code session, run only the preview's exact command with the sandbox off after PA chooses deletion; the guard then asks PA to approve that command. Codex, Antigravity, cloud sessions and modes without that prompt retain the denial: PA runs the preview's command in a terminal. A changed tip requires a fresh preview and a new decision. Never delete a kept branch by another route.

The module also holds the local evidence for merged work (#357):

- **A rebased commit.** `same_rebased_commit` is the fallback when a patch does not replay because the rebase changed the text around it. `lib/rebased-commit.py` holds the rule: the two commits have the same author and author date, which a rebase keeps, the same paths and file modes, and the same removed and added lines in each file, whitespace included. The text alone must also settle where each change is: the removed lines occur once in each parent's file, or an insertion touches the same line, which occurs once in each. Last, what separates the two parents' files must be exactly what separates the two commits' files. In a file with repeated sections the branch is therefore kept rather than matched to a change in another section. The merged prune still pairs every local commit with the merged PR's commits in order, so a local-only change followed by its revert has no counterpart and keeps the branch.
- **An ancestor of `origin/main`.** `in_origin_main` reads the tracking ref of the last fetch, which can miss a merge but not invent one, and ignores local replace refs. Because a protected branch is an ancestor of itself, a name must be an exact local branch name (a case-insensitive disk resolves others) and an alias (symbolic ref) is always kept. A worktree that has the branch checked out under another spelling counts as its worktree there, and keeps it. Because this proof also fits a branch that was reset, commits that only its reflog or its worktree's HEAD history still reaches keep it, with their review command; a branch with a merged PR skips that check, since its history is its amended and rebased versions.
- **A detached worktree.** The module identifies a checkout as `refs/heads/<branch>` or `detached:<commit>`, so a detached worktree passes the same eligibility, revalidation, sandbox refusal and recovery as a branch's worktree, and its commit is rechecked with its registration. When nothing accounts for the commit, the KEEP line gives PA the exact review and removal commands; the removal is withheld, with the reason, while the eligibility check refuses the worktree (ignored files such as `.claude/settings.local.json` included, which Git would delete) or for the first 24 hours. Commits that only the worktree's own HEAD history still reaches keep it too, because they go with its record; PA gets their review command as well. In `--all` that line does not fail the run, and neither does a KEEP for a checkout with no commits of its own that is in use (local files, a paused operation, a lock, the current directory or the primary checkout). A check that cannot be made still fails the run. When a proved worktree's directory is missing, only its own record is dropped, after the same checks of its lock, paused operation, age and HEAD history, and of staged changes in its index: a directory can be moved or on a drive that is away.
- **Recent checkouts.** A branch just created for a session is also an ancestor of `main`. In `--all`, and so in `/dev-update-local-repo`, a branch with no commits of its own, or a detached worktree, created or moved in the last 24 hours is skipped with one line that holds the command to check and remove it now; for a detached worktree this comes before the search through every merged PR. Naming the target skips this check, and its preview says so. The time is that of the branch's ref (its last reflog entry, or the pack, once `git gc` has packed it) and of the worktree's `HEAD`. In a clone with Git's reftable ref storage neither the age nor the history can be read from files, so `--all` skips these checkouts and naming one keeps it.

A paused rebase, merge, cherry-pick, revert or bisect keeps any worktree, because its status can be clean, and a branch that a paused rebase or bisect will return to is kept too, because Git lists that worktree as detached.

## Clients and session kinds

Everything a repository ships or runs (the core and its bindings, plugins, skills, commands, hooks, agents, MCP configuration, workflows, scripts, and the instructions about them) works the same in each client (Claude Code, Codex, Antigravity) and each session kind (local on PA's Mac, cloud: Claude Code cloud, Codex Cloud and Antigravity remote agents, which PA's plan does not include): the same result, or the same documented refusal with the same `next:` step.

- A client adapter (a binding, a `CLAUDE.md` note, a cloud setup script, a twin MCP tool prefix) is how parity is reached, not an exception, as long as the policy it adapts has one implementation.
- A difference is allowed only when PA approves it explicitly and the repository's decision log records it: what differs, where, why, and what an agent does there instead.
- Any other difference is a bug: open an issue with the component label rather than working around it. Review flags it as P1.

Decision and the workshop's own exceptions: [ADR 0003](https://github.com/folotp/pa-agent-kit/blob/main/docs/adr/0003-same-behavior-in-every-client-and-session-kind.md).

### Cloud sessions

A cloud session has no mise: `./dev` stops with `mise not found` and installs nothing. Install mise with its official installer (it lands in `~/.local/bin`, where `./dev` looks), then run `./dev setup`. An environment whose setup field holds the workshop's one-line setup (its `docs/harness-core.md`, 'The line to paste') has mise and the base tools already: run `./dev setup` only. Where the home folder is read-only (Codex Cloud), that setup puts mise in a tools folder: source its `env.sh` before `./dev` (same document, 'Where the home folder is read-only'). A `./dev` that finds that file beside the checkout without having been loaded says so instead of asking for an installation.

## CI lessons

- A workflow that calls the Claude action must fail its job when the action's result says `is_error: true`: the action itself can end green after an error (a credit or a permission failure), and the review is then silently missing.
- One required check per repository: with several jobs, a final job with `if: always()` and `needs:` every other job fails unless each succeeded (see the comment in `.harness/templates/ci.yml`).

## Harness review

The twice-yearly harness review (probes of the agents, pins, specs) runs in the workshop, not here. Report a workaround or a broken pointer to PA, who carries it there.


## Release lock

If a release lock survives a stopped process, suspend new releases and baseline changes in every worktree of the clone. Inspect the owner PID, the foreground release and any target-side job. Wait for each to finish. Verify the target SHA against the release record. With the clone quiescent, remove only the inspected stale PID symlink. If the target and record disagree, use the terminal baseline procedure with the verified target SHA before retrying. An unfamiliar lock object requires investigation.

## Runtime and adoption checks

Workflow inspection requires Ruby with its bundled Psych parser. The pin check reads block and flow YAML and rejects ambiguous declarations with a repair message. The CI advisory recognizes an unconditional standalone `./dev ci` run step using the default shell and directory. Review other arrangements manually. The Dependabot check requires workflow-root coverage as well as coverage for each local action using a remote action.

Setup checks the active hook directory and both regular executable Git hooks. It also checks the on-disk registration of each synchronous command hook. Client trust, restart and runtime activation are verified in the adopting client. The gate uses system Git and a trusted installation of `gh` in a system or Homebrew bin directory before invoking mise. It uses the session's own GitHub login and cannot establish that login's permissions.
