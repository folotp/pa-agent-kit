# Harness core

The workshop ships the shared dispatcher, checks, release gate, guard, Git hooks, command skills and consumer templates from `harness/`. Each consumer keeps its tool pins and repository settings at its root. The sync reads `harness/core.files` at the selected revision and installs the listed files under `.harness/`.

| File | Role |
|---|---|
| `harness/dev`, root `dev` | The dispatcher (below). |
| `harness/conf.awk` | The one parser of `harness.toml`. |
| `harness/shell-code.awk` | The guard's reader of shell code inside quotes and of commands that hold a redirection ('Guard', 'Nested shell code' and 'Redirections'). |
| `harness/gate` | The release gate ('Gate wrapper'). |
| `harness/githooks/` | The core git hooks, `pre-commit` and `pre-push` ('Git hooks'). |
| `harness/push-workflow` | Push a commit that changes a workflow file, after PA's approval ('Git hooks'). |
| `harness/guard`, `harness/bindings/` | The pre-tool-use guard and its three binding templates ('Guard'). |
| `harness/github-access.md` | How agents reach GitHub: the session's own login, the reader and upstream posts ('GitHub login'). |
| `harness/check-pins.rb` | Check workflow and composite-action references. |
| `harness/check-dependabot` | Check the Actions cooldown and directory coverage for local actions. |
| `harness/check-bindings` | Verify each client's guard command, matcher and failure handling. |
| `harness/check-shell` | Refuse here-documents, here-strings and template-less `mktemp` in the core's shell scripts, which the agent sandbox breaks on macOS. |
| `harness/git-prune-merged.sh` | Remove local branches, their clean worktrees and detached worktrees after verifying their commits against a merged PR or `origin/main`. |
| `harness/git-prune-abandoned.sh` | Report misplaced worktrees and preview local branch cleanup for PA's decision on each exact tip. |
| `harness/lib/branch-cleanup.sh` | Shared branch/worktree discovery, protected refs, artifact eligibility through the existing Python verifier, removal recovery and cleanup handoffs. |
| `harness/commands` | Index commands, check their metadata and list pending actions for PA. |
| `harness/skills/` | Shared commands. Each skill carries its instructions and client invocation policy. |
| `harness/skill-links` | Install or check skill discovery links. |
| `harness/harness-sync` | Select a workshop tag and open a consumer sync PR as the agent account. |
| `harness/README.md`, `harness/templates/` | Consumer operating guide, starter files and CI skeleton. |
| `harness/model-selection.md` | Index of model selection and planning guides. |
| `harness/model-selection/` | Client guides for model and effort judgment when an AI launches a session or subagent, plus the cross-client planning guide with the profiles and PA's approved lookup. The shared instructions name each file directly. The workshop check limits each guide to 12 KiB. |
| `harness/model-selection-evidence.md` | Model catalogue, dated benchmark and cost evidence, and source references for the guide. |
| `harness/core.files` | Inventory read at the selected Git revision. |
| `harness.toml`, `mise.toml`, `mise.lock` | Settings and pins, per repository. |

## Core or workshop

Every core file serves two or more repositories and is tested in the workshop. This rule replaces the former 600-line aim. The following decisions govern the first tag.

| Area | Where it belongs |
|---|---|
| Dispatcher, parser, gate and guard | Core. Repository-specific deployment commands stay in the consumer. |
| GitHub login | The code that uses it and the operator guide are in the core. No repository holds a credential. |
| Git hooks and client bindings | Core templates and checks. A consumer merges its own hooks when adopting the guard. |
| Actions pins | Core check for workflows and local composite actions. |
| Dependabot | Core starter and minimum Actions policy. Consumers choose schedules, groups, prefixes and other ecosystems. |
| Mise pins | Core template of the update job (`templates/mise-bump.yml`), seeded on first local sync or adopted separately; Dependabot has no mise ecosystem. The repository owns the workflow file, its schedule and its commit prefix. |
| Agent instructions | Core starter and marked shared block. Repository sections contain local rules. |
| CI | Core skeleton and missing-workflow report. The repository owns workflow files, aggregate jobs and any Claude job result checks. |
| Commands and guidance | Core index, status, shared skills, discovery links, refusal guidance and next-step output. Workshop tests cover the command contract. |
| Branch cleanup | Core exact-tip cleanup of merged or PA-approved abandoned branches, with repository-specific protected branch names. |
| Sync | Consumer launcher in core. Revision reader, installer, fixtures and tests in the workshop. |
| Core documentation | The consumer guide and the GitHub guide ship with the core. The design history and runbooks live here. |
| Plugin operations | Version enforcement, manifests, packaging, release, workshop commands and marketplace docs stay in the workshop. |
| Specifications and client workarounds | Spec lock, scheduled checks, probes and harness review stay in the workshop for this tag. |
| Documentation checks | Workshop work covers cited paths and command documentation checks. |
| Issue triage | Core ships the `harness/issue-triage` command, its [operator guide](../harness/issue-triage.md), the modules and prompts in `harness/lib/issue_triage/`, the `github-issues` skill, and the starter configuration, issue forms and creation contract in `harness/templates/`. `core.files` carries the command and guide explicitly and the remaining paths under `lib/` and `templates/`. The decision record, acceptance list, traceability check, live migration recipe and its one-time mapping, and the tests stay in the workshop. See [the implementation plan](../harness/docs/issue-triage-implementation-plan.md). |
| GitHub settings | CODEOWNERS, settings baselines, drift commands and repository creation belong to provisioning. |
| Repository policy | Tool pins, ignore rules, linting, PR templates, secret-access hooks, domain agents and issue workflows stay with their repositories. |
| Live operations | State, deployment, Terraform, connector credentials and local command names stay with the consumer. |

## Inventory of the imported harness

`harness/` was imported from the toolkit's single-root layout without edits (session 16). Most of it was the toolkit's own Python development harness, which is not part of the core. Total imported: 5,662 lines (measured 2026-11-17). Since session 23b, `harness/` holds the core, plus one workshop-only exception: every tracked file under it is named by `harness/core.files` except `harness/docs/`, the core's ADR log ([`harness/docs/adr/`](../harness/docs/adr/README.md), issue #189), which is maintainer history and never syncs.

| Path | Lines | What it did | What happened |
|---|---|---|---|
| `harness/config/toolchain.json` | 38 | Minimum tool versions. | Removed in session 19: mise pins replace it. |
| `harness/config/specifications.json` | 19 | The upstream spec list. | Removed in session 22: `tools/specs/watch.json` and `specs.lock` replace it. |
| `harness/scripts/dev`, `dev.py` | 925 | The toolkit's dispatcher: `check`, `ci`, `plan`, `specs`, `package`, `release-check`, `hook`, `worktree`, `install-hooks`, `format` and more. | Deleted in session 23b. Replaced by `harness/dev`, the path filters ('Path filters'), `specs.lock`, `scripts/plugin_zip.py` with `release.yml`, and the guard. |
| `harness/scripts/verify-agent.py`, `verify-agent-concurrency.py` | 1,153 | Real-client acceptance probes (the per-agent acceptance matrix). | Deleted in session 23b. Dropped on purpose (report 2.7); the workaround probes in `tools/probes/` cover what the register needs. |
| `harness/tests/` (five files, 91 tests) | 1,902 | Tests of the scripts above. They did not run from `harness/`: 49 errors and 9 failures. | Deleted in session 23b with the scripts. |
| `harness/config/development.json` | 137 | The toolkit's gate and impact table, read by `dev.py`. | Deleted in session 23b. |
| `harness/docs/` (six pages) | 850 | Development setup, architecture, hook scope, supported agents, acceptance plan and evidence. | Deleted in session 23b. This page describes the core. |
| `harness/.github/` | 84 | `release-checks.yml` and Copilot instructions; GitHub never ran them at this path. | Deleted in session 23b. |
| `harness/.claude/settings.json`, `harness/.codex/hooks.json` | 100 | Hook wiring to `scripts/dev hook …`, loaded by nothing here. | Deleted in session 23b. The core's bindings are in `harness/bindings/`. |
| `harness/pyproject.toml`, `uv.lock`, `.python-version`, `.gitignore` | 437 | The uv environment of the scripts above. | Deleted in session 23b. |
| `tools/pa-devtools/` (13 files) | 1,292 | The toolkit's Python SDK (`planning`, `specifications`, `hooks`, `snapshots`, `source`); its only consumer was `harness/scripts/dev.py`. | Deleted in session 23b. |

Nothing referenced the deleted files outside themselves and this page: no workflow, no `harness.toml` entry, no root test, no plugin manifest. Every deleted file can be read at commit `60c18cd` (for example `git show 60c18cd:harness/scripts/dev.py`), and in the archived `pa-toolkit` repository.

Session 25 closed the stale pa-toolkit path references in PR #99.

## What the core does

`./dev` is the single entry point:

| Verb | Effect |
|---|---|
| `setup` | Installs the locked mise tools (`mise install --locked`) and the core git hooks (`core.hooksPath`, 'Git hooks'). The only verb that installs anything. Each is written only when missing or different: `mise install` runs only when `mise install --locked --dry-run-code` finds work, because it rebuilds the user shims even when nothing is missing. A setup with nothing to do therefore passes in the agent sandbox; one with work to do runs in PA's terminal, because the sandbox can write neither mise's directories nor `.git/config`. |
| `check` | Verifies that every tool named in `harness.toml` resolves under mise, that a synced core matches its `CHECKSUMS`, and that the active git hooks are the core's; prints each tool's resolved version (`mise which --version`) and path, then runs the repository's own offline `check` command if `harness.toml` names one. |
| `ci` | The same tool and core verification and offline `check` command, then the command index, operator documentation and every check listed in `harness.toml`, in order. Stops at the first failure. Every check command runs as `bash -o pipefail -c`, so a failure early in a pipeline counts. |
| `update-local-repo` | Fetch and fast-forward a clean main checkout, run setup, and prune verified merged branches when `gh` has a login. See [How long an update takes](../harness/README.md#how-long-an-update-takes). Reports when changed agent files need a session restart. When setup fails, or the sandbox refuses a protected path of the fast-forward, it ends with the whole verb in PA's terminal (`cd <main checkout> && ./dev update-local-repo`), not `./dev setup`, since its next run would run setup again in the sandbox. A refused fast-forward leaves `main` at its old commit with the paths git had already written put back, because a dirty checkout would make PA's rerun refuse. |
| `gate [<sha>]` | The read-only checks of the release gate ('Gate wrapper'). `gate --baseline <sha>`: PA's recovery of the release record ('Baseline'). |
| `apply`, `deploy` | The release, in a repository with a `[gate]` table; handed to `harness/gate` before any re-run. |
| `x <command…>` | Runs any command under the pinned tools. |
| `commands [args…]` | Alias for the core command index. With no arguments, lists commands, repository agent workflows and documented manual steps. |
| `<verb> [args…]` | A verb the repository declares in the `[verbs]` table of `harness.toml` (here `specs`). Runs under the pinned tools; arguments reach the command as positional parameters. |

Both `check` and `ci` check action pins, Dependabot coverage, guard bindings and skill links before running repository checks. In `harness.toml`, the optional top-level array `protected_branches = ["integration"]` adds local names to the prune script’s built-in protection for `main` and `master`.

### Merged worktree cleanup

`/dev-delete-merged-branches` and the cleanup in `/dev-update-local-repo` use the same script. An exact match to the merged PR head proves that the local branch was included. If GitHub rebased the PR before squash-merging it, the script compares each local commit with the corresponding commit in the merged PR. It verifies the ordered history and compares affected paths, file modes and old and new contents. When the base changed a file touched by the local commit, it applies each patch to the other commit's parent in a temporary index and requires both resulting trees to match exactly. It reports equivalent commit changes when the proof succeeds. If the branch name yields no match, it checks merged PRs from other head branches and identifies a cross-branch match in its output. An open PR for the local branch blocks this fallback. The fallback reads merged PRs in batches of 100 with their commit lists, most recently updated first, and stops at PRs last updated more than a day before the local tip was authored, since they cannot contain it. It then runs the full proof only for PRs with a commit that changes exactly the tip's paths, which the proof requires anyway. Each of these limits can only keep a branch, never delete one (#355). When the rebase also changed the text around the change, the patch cannot be applied to the other parent; the script then accepts the pair only as the same authored commit: same author and author date, paths, modes, and removed and added lines, each at a place that unique text in both parents settles. Extra local commits (a local-only change followed by its revert included), merge commits in rewritten histories, or a commit that passes neither comparison produce a KEEP result. A branch whose tip is an ancestor of `origin/main` has no commits of its own and counts as merged without a PR, unless a PR is open from it, so the fallback does not run for it. `--all` also judges each detached worktree by its HEAD, and `--worktree <path>` names one. See [Shared branch cleanup](../harness/README.md#shared-branch-cleanup) for these rules, the 24-hour window that protects new checkouts in `--all`, and the unmerged detached worktree that goes to PA with exact commands. When a verified branch is kept only because its removal failed (`git worktree remove`, the stale record of a worktree whose directory is already gone, or the ref delete, which the agent sandbox refuses because `.git/worktrees` is read-only there), the ending's `next:` is the exact command for PA's terminal, `cd <main checkout> && <core>/git-prune-merged.sh <branches>`, and `/dev-update-local-repo` relays it.

`/dev-update-local-repo` prunes stale `origin` tracking refs during its fetch. `/dev-delete-abandoned-branches` refreshes and prunes those refs before checking upstreams and reporting local-only commits. `/dev-status` uses the same refresh when listing abandoned branches online. If GitHub deleted the remote branch, its stale tracking ref no longer blocks the preview. If the refresh fails, the abandoned check stops until it can verify the remote. Cleanup of a merged branch uses the GitHub PR directly and does not rely on tracking refs.

Both prune scripts use `harness/lib/branch-cleanup.sh` for branch/worktree discovery, protected names, local eligibility and revalidation, sandbox refusal, partial-removal recovery and blocked-action commands. The module owns the invocation of the existing `worktree-artifacts.py` allowlist; its rules are unchanged and are no longer wired only into merged cleanup. The abandoned preview now lists each removable artifact, including `.pyc`-only `__pycache__`, before PA decides. Preview and execute call the same eligibility function; execution repeats it immediately before removal. See [Shared branch cleanup](../harness/README.md#shared-branch-cleanup) for the artifact rules and client approval paths. The merged proof above and abandoned full-tip approval remain in their entry points. The local merge evidence (rebased-commit matching, ancestry of `origin/main`) and detached-worktree identity are in the module too.

Workshop `./dev check` and `./dev ci` use the tools pinned by mise and create no worktree-local virtual environment. For plugin checks that use uv, set `UV_PROJECT_ENVIRONMENT` to a dedicated absolute scratch path for the invocation. Finder can recreate `.DS_Store` when a worktree is browsed. The terminal avoids that source of local files.

Rules, from report 2.4:

- `./dev` runs ordinary verbs under `mise exec --locked`. The update verb fetches before setup installs changed pins. Release verbs enter the gate’s clean environment.
- It finds mise on `PATH`, then in the usual install locations. A repository can list credential-bearing custom verbs in `fixed_mise_verbs` to use the fixed locations from the start.
- It fails closed: a missing mise, or a tool resolved outside mise's directories, stops it with one refusal line. There is no fallback to a system version.
- Nothing is installed in passing: `auto_install` is off in `mise.toml`.

**Output rule (24i, built in session 24h, row I3).** `check`, `ci`, every refusal of `harness/dev` and `harness/gate` and the gate's own ends (a passing `./dev gate`, a release, a dry run, a baseline) end with three lines: `done: <what happened>`, `left for PA: <what, or nothing>`, `next: <one exact step>`, the last a `/dev-` command where one exists (`/dev-run-ci-locally`, `/dev-check-release-readiness`, `/dev-harness-sync`, `/dev-help`), else a command prefixed with the quoted main checkout, such as `cd "$HOME/Developer/pa-agent-kit" && ./dev setup`. Success goes to stdout, a refusal to stderr. Repository scripts can source `<core>/lib/ending.sh` and call `ending "$done" "$left" "$next"`. Exit 3 from a release command covers a decline or a successful check that released nothing. Both leave the release record untouched. `tests/test_dev.py` and `tests/test_gate.py` hold them (`OutputRuleTest`). The sync's report keeps its form until the next tag.

## `harness.toml`

At the repository root. The dispatcher, gate and guard share the restricted TOML parser in `harness/conf.awk`. The parser refuses unsupported syntax with a line number. The 'Gate wrapper' section describes the `[gate]` table.

```toml
profile = "plugin"
tools = ["python3", "shellcheck"]
keep_root = ["CLAUDE.md"]
secret_paths = ["private.yml", "state/", "**/*.db"]
fixed_mise_verbs = ["sync"]
check = "python3 -B tools/specs/specs.py check"

[checks]
unit-tests = "python3 -B -m unittest discover -s tests -v"

[verbs]
specs = "python3 -B tools/specs/specs.py"
sync = "python3 -B tools/sync/sync.py"
```

`check` must contact nothing: it is what local hooks, PR runs and `main` runs share, so one commit gives one result everywhere. A verb name may not be one of the built-in verbs. Values are single-line strings or arrays of strings and may not contain double quotes or backslashes. A key given twice in one table, a blank string, and a blank array item or one containing whitespace are refused (arrays are read as space-separated words, so such an item would vanish or split; a required check name therefore may not contain a space). `tools` lists command names as found on `PATH` (`python3`), not mise tool names (`python`). Repo-specific checks stay in the repository. `./dev ci` runs the core checks and the repository checks listed here.

`fixed_mise_verbs` can name any verb declared in `[verbs]`. The dispatcher checks these names against that table before choosing mise. The release gate already uses the same fixed-location lookup.

## Operator documentation checks

Core CI runs `./dev commands list --check` and `./dev commands check-docs`
before the repository's checks. The docs check starts at the repository root.
With no paths it checks the root agent instructions, the shipped token guide
and the Markdown files or directories listed in the optional top-level
`operator_docs` array in `harness.toml`. The workshop includes `docs/`.
An explicit invocation checks only the supplied repo-root Markdown paths.

Name the associated `/dev-…` command in the same paragraph or list item as a
raw operator command. For a task PA must perform by hand, add a plain line
starting with “No command, because ” and a concrete reason in that step, outside
any code fence. The index links to each marked step in the root docs, `docs/`
and top-level subdirectory READMEs. Repository agent workflows have their own
index group. After a merge, the operator command is `/dev-update-local-repo`.

The workshop's separate `check-paths` check validates relative Markdown links, imports and literal repository
paths in `AGENTS.md`, `CLAUDE.md` and skill files. Use an explicit relative link
or a `./` prefix when citing a new path whose root is unfamiliar. Diagnostics
name the source and missing target.

## Git hooks

`harness/githooks/` (`.harness/githooks/` in a consumer) holds the core's two git hooks (finding K14; they keep what both live repositories' `.githooks/` did):

| Hook | Does |
|---|---|
| `pre-commit` | `./dev check`, then the repository's own `.githooks/pre-commit` if it is executable. |
| `pre-push` | Refuses a push to `main` or `master` (changes reach `main` through a PR PA merges). Refuses a push whose new commits are not the agent account's, and one whose new commits change `.github/workflows/` unless PA approved that push (both below). Refuses a push that holds a tag when a git setting can have added it (`push.followTags`, the remote's `mirror` or `push`): no command names that tag, so nothing asked PA (issue #305). Then runs `./dev check`, then the repository's own `.githooks/pre-push` with the same arguments and ref lines on stdin. |

`./dev` starts each configured check without the variables that a hook uses to select a repository (`GIT_DIR` and the rest of git's own list), so a check that creates a throwaway repository cannot change the real one (#446). `./dev setup` sets `core.hooksPath` to `<core directory>/githooks`, a relative path, so each worktree runs its own checkout's copy. `./dev check` refuses any other active hooks path (unset in a fresh clone, or an old path into another checkout) and names `./dev setup`. A repository adds its own hooks as executable `.githooks/pre-commit` or `.githooks/pre-push`; the core hooks call them after their own work. Both live repositories' current `.githooks/` files duplicate the core hooks, so sessions 26 and 27 delete them when they sync. The hooks are a convenience, not a control: `--no-verify` skips them (the guard denies it to agents), and GitHub's protection of `main` is the control where it exists.

**Commit identity** ([ADR 0007](../harness/docs/adr/0007-github-access-identities-and-approvals.md), 'Identity'). Every new commit must have the agent account of `harness/agent-identity` as author and as committer, whatever the client stamps by default. "New" means the same as for workflow files (below), so commits that `main` already holds may have any author. The refusal lists the commits and prints the commands that fix them. An approval of a workflow push does not cover it. Inside GitHub Actions (`GITHUB_ACTIONS=true`) `github-actions[bot]` passes too, because the bump jobs run `./dev setup` and push their own commit.

Each client sets the four variables `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME` and `GIT_COMMITTER_EMAIL` for its session, so nothing writes `.git/config`:

| Client | Where the variables are set |
|---|---|
| Claude Code, local | `env` of `.claude/settings.json`, rendered by `harness/lib/github_policy.py` |
| Codex, local | `[shell_environment_policy.set]` of `.codex/config.toml`, checked by the same script; a consumer copies the table from `.harness/templates/codex-config.toml` |
| Claude Code cloud, Codex Cloud | the cloud environment's own variables ('Cloud environment of each client') |
| Antigravity, local | no documented setting for the agent's shell (hooks page and CLI reference read 2026-12-22): the agent exports them in the command that commits, as the refusal prints them. Not yet run in Antigravity (#304) |

`git var GIT_AUTHOR_IDENT` shows what a commit would carry.

**Codex local network.** `.codex/config.toml` selects the permission profile `harness`: Codex's `:workspace` profile plus the network for `github.com` and `api.github.com`, enforced by Codex's proxy (`features.network_proxy`; without it, `network.enabled` would open every host). So `git` and `gh` reach GitHub with no escalation and any other host still needs one. The profile also refuses reads of secret files in the checkout (`.env`, keys, Terraform state, local settings); a repository adds its own `secret_paths` there. `/dev-repo-create` writes the file from the template; an existing consumer copies it once. A `sandbox_mode` in any loaded config, or `-s` on the command line, makes Codex ignore the profile. Codex reads the file only in a trusted project. A `git commit` still needs one escalation, as before: `:workspace` keeps `.git` read-only, and the profile leaves it so because `.git/config` and the hooks path live there.

**Workflow files** ([ADR 0007](../harness/docs/adr/0007-github-access-identities-and-approvals.md), decision 4; issue #330). A workflow runs from any branch, with the repository's secrets, so PA approves each push that changes one. The check is in `pre-push`, not in the guard, because git gives the hook the exact commits, in every client and however the push is written (`git -C`, a script, a plain `git push`); the guard reads only the command's text. New commits are those that neither the destination's tracking branches nor the branch's old tip hold; a remote's tracking branches count only when that remote fetches from the pushed URL, so a `pushurl` or a plain URL that names another repository is judged on its own. Each commit is judged on its own, so a change that a later commit undid is refused too. A merge counts only for what differs from all its parents, so merging an updated `main` needs no approval.

A hook cannot ask, so one command makes the push, and running it is what needs PA: `<core>/push-workflow <full commit SHA> <branch>` (issue #445).

1. The refused push prints the commits, the files and that command, filled in.
2. The agent explains the change to PA, then runs the command alone, from the top of the repository.
3. Claude Code's rendered `ask` rule prompts PA, on the Mac and in a cloud session on one repository in default or Accept Edits mode. On PA's yes the script pushes that commit to that branch of `origin`, never forced and never to `main`, and gives the hook its approval through a variable.
4. Everywhere else (Codex, Antigravity, a project thread, a cloud session with several repositories or in auto mode, context-mode) the guard or the client refuses the command: the agent follows [When an ask cannot reach PA](../harness/github-policy.md#when-an-ask-cannot-reach-pa).

Claude Code reads its rules only when it starts, while the guard reads the checkout as it is now. So in a cloud session the guard also looks up the commit that was checked out five seconds after the client started (`CLAUDE_PID` and the reflog), and refuses the command when that commit's `.claude/settings.json` lacks the rule: a session that merged `main` or synced the core since then would push with no prompt. Known limit: both ages come from the machine's clocks, so a machine that was suspended between the start and such a merge could be misjudged; this was not observed.

In every client the guard refuses any command that sets the hook's variable, and the other forms of `push-workflow` that it can read: another path or program in front, an expansion in place of the commit or the branch, a name that an expansion or a glob hides in part, or that a variable receives in the same command. A program of which no name shows (`$p`) passes, because it may be any program. The script refuses to run under another name. Like the rest of the guard this stops mistakes, not a script written to get past it. The hook still runs all its checks: the variable lifts only the one about workflow files.

The approval covers one commit: a new commit on the branch that changes a workflow file needs a new one.

## Pins

`mise.toml` pins every tool that `./dev ci` calls; `mise.lock` holds checksums for `macos-arm64` and `linux-x64`. Settings in `mise.toml` turn every implicit install off. To change a pin, edit `mise.toml`, run `mise lock --platform macos-arm64,linux-x64`, then `./dev setup`, and commit both files. `config/toolchain.json` (a minimum-version check that pinned nothing) is gone; mise is the single source of tool versions.

**How pins move.** Pins move in three ways: Dependabot moves the SHA-pinned actions (`.github/dependabot.yml`); the mise-bump job (`mise-bump.yml`) moves the mise pins of `mise.toml` and `mise.lock`, which Dependabot cannot update: monthly versions with a 7-day release age, weekly security updates; the twice-yearly harness review covers the rest, the mise binary pin of the workflows and the pins of `scripts/cloud-env-setup.sh` ([table](#the-setup-script-of-a-cloud-environment)) included. The job (`harness/templates/mise-bump.yml`; the workshop adds its `main-only` environment to both jobs in `.github/workflows/mise-bump.yml`, a live repository takes a copy of the portable template) runs `mise upgrade --bump` with `--minimum-release-age 7d` monthly and `--bump --vulnerable` weekly (OSV.dev, no age hold), keeps `python` on its major.minor line and `node` on its major line. A read-only job verifies the new lock and hands a patch to the publishing job through a run artifact. That job checks the paths before committing and limits the branch to `mise.toml`, `mise.lock` and `.mise/locks/`; one PR per kind, never merged by the job. It reports a newer mise release at least 7 days old but never edits the workflows: a bot cannot push workflow files, so a person raises `MISE_VERSION`, `MISE_SHA256` and, when needed, `min_version`. The job needs mise 2026.11.12 or later (`--vulnerable`; 2026.11.9 has neither it nor `mise audit`). The harness review checks whether GitHub's Dependabot supported-ecosystems page lists mise as generally available, to replace the job with a `mise` entry in `dependabot.yml`.

### Updating the binary pin

1. Use a published mise release at least seven days old. Obtain the Linux x64 binary and its SHA-256 entry from that release. Verify the bytes against the entry before updating a pin.
2. Update `MISE_VERSION` and `MISE_SHA256` together in every affected workflow, core template and cloud setup script in the same repository. Keep the workshop workflow and its core template byte-identical. Raise `min_version` in `mise.toml` only when the required commands need a higher minimum.
3. Run `./dev ci`. For a workflow file, PA approves the exact push after reviewing the changes; the pre-push hook asks for that approval.

## Tests

`tests/test_dev.py` runs the real dispatcher in subprocesses with a hand-built environment (minimal `PATH`, no `DEV_UNDER_MISE`). It covers: tools resolved under mise from a hook's `PATH`, with their versions; a tool outside mise refused; a preset `DEV_UNDER_MISE` not bypassing verification; `ci` order and stop at first failure; `pipefail` in check commands; every `harness.toml` refusal; the usage message; a missing mise; the git hooks from a fresh clone. Its other tests give git `core.hooksPath` through the environment, as after `./dev setup`, so they do not depend on how the running clone was set up. `tests/test_gate.py` covers every refusal of the gate ('Gate wrapper') and runs the release entry point end to end; `tests/test_guard.py` the guard in the three payload shapes and the bindings ('Guard'); the guard tests need `jq` on the system `PATH`. The suite needs the pinned tools: run `./dev setup` first.

The dispatcher and gate fixtures use [`tests/repo_fixtures.py`](../tests/repo_fixtures.py)
to copy the tracked files named by `harness/core.files` from the working checkout. The
helper installs both binding trees at the fixture root with workshop paths and runs
`harness/skill-links --install` so skill discovery matches the copied core. Scratch
repositories clone with `--no-hardlinks` so Git copies the objects and avoids a
hardlink check racing a pack write in the source.

## Open questions

No question waits on PA. What the core accepts as limits, after session 24c (Codex rows C1, C4 and C19 of the phase 3 review, and what 24c left as is):

- **The prompt authorizes a credential, not a commit (C1).** The release command is an ordinary executable of the repository; the Keychain prompt releases a credential to it and does not bind PA's approval to the commit, the target or the operation. The gate's checks and PA's confirmation of the guarded diff stand in for that binding. A stronger design, an owner-controlled component outside the checkout that shows and binds the exact SHA and operation, is not built.
- **The checked commit and the executed files can drift (C4).** The gate reads `HEAD` and the working tree, not an immutable checkout of the verified SHA, and does not re-check GitHub's `main` at the moment of the release. The clean-tree check and the house receiver's exact-SHA fast-forward (`ha-config`) narrow the window; nothing closes it in the core.
- **Agents with a shell can still change the gate (C19, report 2.3 'What stays open').** The gate, the record in `.git/dev-<verb>/` and the hooks live in the clone; an agent with a shell on the Mac can edit them. Only the credential prompt holds; the gate shows PA what changed since the last release, and the guard refuses the obvious routes.
- **mise configuration evaluation.** The release gate completes the Git, provenance and guarded-history checks before starting mise. Evaluating repository, parent or global configuration may execute a source directive before mise can report its environment changes. It runs with the OS user’s filesystem access, the allowed base and proxy environment and the approved repository’s `keep_env` values. The GitHub credential has already been discarded. Ordinary nongate verbs keep their own environment contract.
- **The baseline stays in the clone (PA's choice, session 24c; C8).** See 'Baseline'.

## Cloud sessions

Each gap below is an exception or a tracked bug of [ADR 0003](adr/0003-same-behavior-in-every-client-and-session-kind.md).

Checked 2026-11-17 in a cloud session on this repository:

- **mise is not installed by default.** `./dev setup` and every other verb stop with `mise not found` and install nothing. This is the fail-closed behaviour of report 2.4, not a bug.
- **mise can be installed there.** The official installer put mise 2026.11.9 in `~/.local/bin/mise`, one of the locations `./dev` searches, so no `PATH` or shell-profile change is needed.
- **`./dev setup` then installs the three pinned tools** (python 3.13.18, shellcheck 0.11.0, actionlint 1.7.12) and `./dev check` passes with every tool under mise's install directory.
- `./dev ci` also passes there (27 tests, validator, shellcheck, actionlint).
- mise warns that actionlint is deprecated in favour of the maintained fork `jactionlint`. The pin is unchanged; moving to the fork is a separate decision.

Cloud recipe: install mise with its official installer, then `./dev setup`. In an environment that runs the setup script below, mise is already there and only `./dev setup` is left.

### The setup script of a cloud environment

`scripts/cloud-env-setup.sh` is the one setup script of every cloud environment, for this repository and for PA's others, private ones included. The environment holds no copy of it, only a line that downloads it: this repository is public, so the download needs no token, and the script reads no file next to it. It stays in `scripts/` and is not a core file, because a consumer downloads it and never needs its own copy.

| It installs | Version | Where |
|---|---|---|
| Node.js 24, first on `PATH` before the image's own; its `npm install -g` puts commands in `~/.local/bin` | `NODE_VERSION`, checked against `NODE_SHA256` | `/opt`, linked in `~/.local/bin` |
| `uv` | `UV_VERSION`, from PyPI | linked in `~/.local/bin` |
| `actionlint` | `ACTIONLINT_VERSION`, built from the Go module proxy | `~/.local/bin` |
| The four LSP servers | `LSP_NPM_PACKAGES`, from npm | `~/.local/share/lsp-servers`, linked in `~/.local/bin` |
| mise | `MISE_VERSION`, checked against `MISE_SHA256` (the pin of the workflows) | `~/.local/bin` |
| `jq`, `gh`, `shellcheck`, `shfmt`, each only where the image lacks it | the distribution's | system |

These tools are for the session's own commands. A check run through `./dev` uses the locked tools of `mise.toml`, so a base tool never decides a check.

Run from the checkout of a repository that has `./dev` and `mise.toml`, the script also trusts `mise.toml` and runs `./dev setup`. In this repository it then runs `./dev x plugins/organon/scripts/dev prepare`, which builds the Organon gate environment (locked Python packages and tokenizer data) while the network works, so that the session runs the Organon spec and token gates offline, as `./dev x plugins/organon/scripts/dev <gate>`. Anywhere else, such as a session with several repositories, it stops after the base tools, and each checkout needs its own `./dev setup`.

A failed step is named at the end and never blocks the session. What needs root (the four system packages and the login shell `PATH`) is skipped, and listed as skipped, where there is neither root nor a `sudo` that asks no password; a missing `jq` or `gh` is then a failed step, since the guard and GitHub work need them. `actionlint` is skipped where there is no Go toolchain. `./dev` checks use the locked `shellcheck`, `shfmt` and `actionlint` either way. Measured on 2026-12-23 in a Claude Code cloud session: about 35 seconds for the base tools from nothing, and 38 seconds for a run from this repository's checkout (locked tools and the Organon environment included, Node.js already there). Keep it well under five minutes: beyond that Claude Code does not cache the environment, and every session waits for the whole setup.

#### Where the home folder is read-only

Codex Cloud runs the setup and the tasks as a user without `sudo`, whose home folder cannot be written. There the environment names a writable folder that the tasks keep, in `CLOUD_TOOLS_DIR` (an absolute path, next to the checkout). Everything the table above puts in `~/.local` or `/opt` then goes under that folder, and so does what mise, `uv`, pip, npm, Go and the Organon gates write later. The script writes the variables that point there to `$CLOUD_TOOLS_DIR/env.sh`. A task inherits nothing the setup exported, so it sources that file before it uses the tools. A verb listed in `fixed_mise_verbs`, like a release through the gate, looks for mise in fixed places only and does not run there.

For a repository named `REPO`, the **Install script** is these two lines, then [the line to paste](#the-line-to-paste):

```bash
export CLOUD_TOOLS_DIR=/workspace/REPO-tools
cd /workspace/REPO
```

And the **start skill** says to run, before any command:

```bash
cd /workspace/REPO && source /workspace/REPO-tools/env.sh
```

**To have Codex write both fields**, paste this to the environment's setup agent. It works for every repository:

```text
Set up this environment as the section "Where the home folder is read-only" says, in https://raw.githubusercontent.com/folotp/pa-agent-kit/main/docs/harness-core.md. Use the shared setup script it names: do not copy it, write your own env.sh or install mise yourself. REPO is the name of this repository's folder under /workspace. Then run the install script, run the check the section gives in a new shell, and save the environment as a draft. Do not change repository files. If a step or the check fails, show me the lines and stop.
```

**Then publish and check.** Saving the fields installs nothing: a new task starts from the files that the setup session had when the environment was published. So let the setup agent run the install script, then **Publish** (**Republish** after any later change to either field). In a new task:

```bash
cd /workspace/REPO && source /workspace/REPO-tools/env.sh && ./dev check
```

The install log ends with `Setup finished.`. Its `Skipped:` line is expected: the login shell `PATH`, and whatever the image lacks and only root or Go could add (`shellcheck`, `shfmt` and `actionlint` on 2026-12-26).

**If a task says `mise not found`**, it did not source `env.sh`, or its snapshot never ran the install script. In the first case `./dev` names the file to source, and sources nothing itself. Where `/workspace/REPO-tools/env.sh` is missing, run the install script in the setup session, publish, and start a new task. Do not install `mise` by hand, whatever the message suggests.

Rehearsed on 2026-12-26 in a Linux container, as a user without `sudo` and with a read-only home, on this repository and on a repository that copies the core: every step ran or was listed as skipped, the home folder stayed empty, and `./dev check` passed in a new shell after `source`. The same day, this repository's Codex environment passed the setup and `./dev check` when its setup agent ran them; a task started after publishing was not yet checked.

#### The line to paste

```bash
f="$(mktemp)" && curl -fsSL --retry 3 -o "$f" https://raw.githubusercontent.com/folotp/pa-agent-kit/main/scripts/cloud-env-setup.sh && bash "$f" || echo "cloud setup script not downloaded; continuing"
```

It follows `main`. The alternative is a commit: replace `main` in the address with a full commit SHA.

| | Following `main` (recommended) | A commit SHA |
|---|---|---|
| A merged change arrives | By itself, when the environment's cache expires (about two days), or at once when PA edits the setup field | When PA pastes the new SHA in every environment |
| What can run as root in every session of the environment | Whatever is merged here. Only PA merges to `main` | The version PA read |
| Drift | None | Each environment until it is edited, the problem #259 reported |

A pull request that changes the script is therefore reviewed as code that runs as root next to PA's private repositories.

### Cloud environment of each client

A cloud session starts from an environment that PA configures once, in the vendor's settings. No repository file can set all of it:

| | Claude Code cloud | Codex Cloud | Antigravity remote agents |
|---|---|---|---|
| Where | claude.ai/code, environment selector, settings icon of the environment | Settings > Codex Cloud > Environments > … > Edit | Not on PA's plan (ADR 0007, G4): no environment to configure |
| GitHub access | The vendor's connection, as `folotp-agent`. No token to add | The vendor's connection for git, and `GH_TOKEN` as a network secret for `gh`, with `api.github.com` and `github.com` as its allowed domains | — |
| Commit identity | The four `GIT_*` variables in **Environment variables** | The four `GIT_*` variables in **Environment variables** | — |
| Setup | [The line to paste](#the-line-to-paste), in **Setup script** | The same line, in **Install script**, with [a tools folder](#where-the-home-folder-is-read-only) and a start skill that reads it | — |
| Network | **Limited** with package managers allowed covers GitHub, nodejs.org, npm, PyPI, the Go proxy and the apt mirrors; add the tokenizer data host for the Organon gates | Package manager domains, plus `nodejs.org`, `api.github.com` and the tokenizer data host | — |
| Takes effect | New sessions; a running one keeps the values it read | New tasks, after **Republish** | — |

A saved Codex Cloud environment can hold an old checkout. Check `HEAD` against the intended revision and republish the environment if it is stale (#496).

The values of the variables are the name and the email of `harness/agent-identity`. The variables are needed even though `.claude/settings.json` sets them: a project's cloud thread, or a Claude Code cloud session with several repositories attached, reads no `env`, hook or permission rule from any of them (code.claude.com, settings in cloud sessions, read 2026-12-23), and its default author is `Claude`. The setup script ends by naming the variables its shell lacks, never a value. Claude Code runs it before it sets the variables, so there it names all four; run again in a session, it names the ones really missing. Never put a token in an environment variable: the agent can read those.

**LSP servers in cloud sessions: not active today.** Claude Code's documentation (code.claude.com, tools reference and code-intelligence pages) says that cloud sessions do not start plugin language servers, so the LSP tool stays inactive there. Checked 2026-12-11 in a cloud session on this repository: the four servers, `shellcheck` and `ENABLE_LSP_TOOL=1` were all in place, the plugins were installed, and the session still had no LSP tool. The documentation may change; recheck when a Claude Code release note mentions cloud LSP support. Until then, a cloud session uses `shellcheck` and `./dev ci` for Bash, and the repository's validators for JSON and YAML; Pyright runs only in a terminal or IDE session.

What this repository does about it:

- **Plugins come from the claude.ai account.** `pyright-lsp`, `bash-lsp`, `json-lsp` and `yaml-lsp` are enabled through the account's synced plugins and marketplace, not through this repository. The committed `.claude/settings.json` sets only `ENABLE_LSP_TOOL=1`. An earlier version also declared the third-party `zircote/lsp-marketplace` and the four plugins there; it was removed because the account sync already provides them and the repository should not carry an unpinned third-party marketplace.
- **The servers are still installed in advance.** The setup script installs them with npm (`LSP_NPM_PACKAGES`, pinned by a person) plus the distribution `shellcheck`, so that they are ready when cloud sessions start language servers. A plugin starts its server by command name, so they are not mise tools: mise's directories stay off the outer `PATH`. The step needs Node.js in the image and the npm registry and apt mirrors in the network access; a failure is reported and never blocks the session. If the recheck shows that cloud LSP will not arrive, remove the step and its pins from the script, the harness review and this section.
- **The servers give editor feedback only.** The pinned mise `shellcheck` still gates `./dev check` and `./dev ci`.

## Gate: what the two step-0 wrappers share

Session 20 compared the gates of `network-config` (`./dev apply`, Terraform) and `ha-config` (`./dev deploy`, SSH to the host), both at `origin/main` with sessions 04b and 13c merged. Both were written as one design, so most of the code is the same line for line.

Common to both, and therefore in the core (`harness/gate`):

| Part | Behaviour |
|---|---|
| Preflight | Use fixed executable locations and validate caller Git entries before the first Git read. Repository environment values are retained privately until the release checks finish. |
| GitHub reads | Only the remote ref query and individual API reads receive the caller’s GitHub credential. |
| Settings | `repo`, `merger`, `guarded_paths`, validated, in a committed file that is parsed, never sourced. |
| 1. Clean tree | No `assume-unchanged` or `skip-worktree` entry; `git status` empty, untracked files included; no ignored file that mise would load (`mise.local.toml`, `.tool-versions`, `.mise/`, `.config/`). |
| GitHub login | Refuses at once when `gh` has none, before git can prompt. |
| 2. Tip | Read the advertised main ref outside the checkout with prompts off. Match HEAD against both the remote and the GitHub commit API. |
| 4. Merged by | The commit is the merge commit of exactly one PR into `main`, merged by `merger`. |
| 5. Descent | `HEAD` descends from the last released commit when this clone has it. Record in `<git common dir>/dev-<verb>/` (`last`, `log`), never committed. |
| Guarded diff | Diff of the guarded paths since the last release (or their recent history when there is none), confirmed by PA on `/dev/tty`. |
| Read-only verb | `./dev gate`: the checks on `HEAD` and the descent; `./dev gate <sha>`: CI and merged-by for that commit. |
| Record | Written only after the release succeeded. |

Repository-specific, and therefore supplied by the repository:

| Part | `network-config` | `ha-config` |
|---|---|---|
| Verb | `apply`, no arguments (plus `plan`, ungated) | `deploy <mode> [options]` |
| 3. CI source | Check runs for the commit, required check names from one App | Workflow runs of event `push` for the commit (scheduled runs also attach to `main`'s tip), required workflow paths |
| Ignored files the release would load | `cloudflare/*.tf`, `*.tf.json`, `*.auto.tfvars`, `terraform.tfvars.json` | none (the commit itself reaches the host) |
| Extra variable kept | the Cloudflare read token | none |
| Extra state | checksum of the ignored `terraform.tfvars`, confirmed when new or changed | the SSH target, written once by hand |
| Release | HCP token (prompt 1), plan on the read token, tree re-checked, confirm, write token (prompt 2), apply | deploy key into a throwaway `ssh-agent` (one prompt), forced command, host `HEAD` must equal the commit; `--check` releases nothing and records nothing |
| Confirmation | always needs a terminal | a terminal only when guarded files changed (better: an unchanged gate needs none) |

The core keeps `ha-config`'s two refinements (terminal only when something changed; `push`-event runs) as options rather than dropping either: `ci = "check-runs"` or `"workflow-runs"` in `harness.toml`.

This table is the common part as session 20 found it. Session 24c went beyond both live gates (the history since the last release, the fixed guarded set, the environment checks, the baseline and the order of a release): 'Gate wrapper' is the contract.

## Gate wrapper

`harness/gate` holds every common check above; the repository supplies only its release command and a `[gate]` table in `harness.toml`. Report 2.3 item 2 is the design; this section is the contract.

### Verbs

| Command | Effect |
|---|---|
| `./dev gate` | Read-only: checks 1 to 4 on `HEAD`, then check 5 (every change since the last release). Uses the same credential-isolated entry as the release. |
| `./dev gate <sha>` | Read-only: CI and merged-by for that commit only. |
| `./dev gate --baseline <sha>` | PA's recovery of a missing or unusable release record ('Baseline'). Needs a terminal and PA's `yes`; no GitHub token. |
| `./dev apply` or `./dev deploy` (the `verb` of `harness.toml`) `[args…]` | The release: strict re-run, every check, the guarded diff, `./dev check`, then the release command with `args`. The other verb is refused. |
| `harness/gate tree` | Check 1 only, no network. For a release command that must re-check the tree after a long step (a Terraform plan). |

Both verbs read GitHub with the session's own `gh` login. Without one the gate refuses before git can prompt.

### Order of a release

Stage 2 runs, in this order (finding K20: nothing of the repository runs before its provenance is checked, and nothing of it runs with the GitHub credential):

1. Parse the policy, validate Git authentication settings, clear the process environment and validate the tracked release executable.
2. Acquire the clone lock and verify the tree, current remote main, CI and required PR history. Present the union of old and new guarded paths and settings. An unreadable historical policy stops the release.
3. Discard the GitHub credential. Restore the declared release environment and check mise configuration. Run the repository check, then the synchronous release command under the locked tools.

Each network operation has a 60-second deadline. Expiration fails even if the process handles TERM successfully. Remaining processes in its group are killed. Collection reads follow pagination.

### Baseline

The record of the last release, `<git common dir>/dev-<verb>/last`, is the baseline from which check 5 counts. PA chose (session 24c, finding K23) to keep it in the clone rather than at the target:

- A missing record, a malformed one, or one whose commit is not in the clone is refused. Nothing falls back to recent history.
- If the target command succeeds and the local record update fails, the gate reports both outcomes. PA verifies the commit running on the target before using the printed baseline recovery command.
- The only way to set it outside a release is `./dev gate --baseline <sha>` in PA's terminal: the commit must be in the clone and on `origin/main`; the gate shows it and the record it replaces (read as it is, so a malformed record can be replaced: it is the refusal's own way out), and PA types `yes`. It is logged in `log` as `baseline`.
- A release writes it only after the release command succeeds, and only if it still holds what the run read at its start (written whole, then renamed).
- A `lock` in the record directory serialises releases and baseline changes in one clone. It is a symbolic link whose target is the owner's PID, created with `ln -s`, so the lock and its owner appear in one atomic step and a second run never sees a live lock without a PID (Codex review of #102). A stale lock requires manual recovery using the consumer README’s “Release lock” procedure. A caught termination signal is deferred through the foreground child. A hard stop leaves the lock in place.

When a live repository moves to the core (sessions 26 and 27), its record directory keeps its name, so the existing `last` carries over. A fresh clone has none: PA records the commit the target runs (the host's `HEAD` for `ha-config`, the last apply for `network-config`) with `--baseline`.

### Settings

```toml
tools = ["gh", "shellcheck"]                # must include gh: the gate reads GitHub with it
[gate]
repo = "owner/name"
merger = "login"                            # the only login whose merge releases a commit
verb = "deploy"                             # apply | deploy
release = "scripts/deploy.sh"               # executable, relative to the root, no ..
ci = "workflow-runs"                        # check-runs | workflow-runs
required = [".github/workflows/ci.yml"]     # check names (check-runs) or workflow paths
guarded = ["scripts/host-check.sh", "tests/deploy"]  # the repository's own extra paths (the fixed set is always added)
loaded = ["cloudflare/*.tf"]                # optional: ignored files the release would load (globs)
keep_env = ["CLOUDFLARE_API_TOKEN_READ_ALL"]  # optional: variables the release command needs
```

`checks_app` (the App slug of the required check runs, usually `github-actions`) is required with `check-runs` and refused with `workflow-runs`. Every key is validated; a missing or malformed one stops the gate with its name.

**What PA is shown (finding K6).** The candidate commit supplies these settings, so it cannot also decide alone what PA sees. The gate always guards a fixed set: `dev`, `.gitignore`, `harness.toml`, `.harness` (or the workshop's `harness`), `mise.toml`, `mise.lock`, `.github`, `.githooks`, `.claude`, `.codex`, `.agents`, and the release command. It adds the union of `guarded` at the last release and in the candidate, and the last release's release command, so dropping a path from the list does not hide it. It reads the `[gate]` table of `harness.toml` at the last release too: a change of any key (`repo`, `merger`, `verb`, `release`, `ci`, `checks_app`, `required`, `guarded`, `loaded`, `keep_env`) is printed as `key: 'old' -> 'new'`, and a last release with no readable `[gate]` table (a repository's first release under the core) makes every setting new. Any of these needs PA's `yes` on the terminal. `guarded` therefore lists only what the fixed set misses: host scripts the release calls, the release's own tests.

### The release command

Called from the repository root as `<release> [args…]`, after every check and PA's confirmation, with:

- `GATE_SHA`: the commit to release (`HEAD`, the tip of `main`);
- `GATE_LAST`: the last released commit (always set: the gate refuses without one);
- `GATE_RECORD_DIR`: `<git common dir>/dev-<verb>/`, where it may keep its own state (Terraform's variables checksum, the SSH target);
- the variables of the strict re-run plus `keep_env`, and **no** GitHub login: no `GH_TOKEN`, an empty `GH_CONFIG_DIR`, and as its only `GIT_CONFIG_*` entry an empty `credential.helper`, so that git asks no configured helper. This is a convenience, not a boundary: a program of the repository that looks for a keyring login itself can still find it.

It validates its own arguments before reading any credential, reads its credentials behind a Keychain prompt, and confirms on `/dev/tty` if it needs to. Its exit code decides the record:

| Exit | Meaning | Record |
|---|---|---|
| 0 | released | `last` = `GATE_SHA`, and a line in `log` |
| 3 | nothing released (decline or a successful check such as `deploy --check`) | nothing |
| anything else | failed | a `failed-exit-<n>` line in `log`; `last` unchanged |

### The strict re-run

Both gate entry points bypass the ordinary dispatcher’s mise initialization. The gate uses fixed tool locations, and withholds repository environment variables during verification. `gh`'s login is hidden from everything the repository runs and made available only to the gate's own GitHub operations. The remote ref check runs outside the checkout against a canonical HTTPS URL. The GitHub API supplies an independent comparison. Local tracking refs are unchanged.

The gate discards the caller's Git settings before its first Git command, in both environment formats (`GIT_CONFIG_PARAMETERS` and every `GIT_CONFIG_*` variable, at any index): a sandbox's `safe.directory` entries and its proxy credential helper never run in the gate (review C1). It carries over only `http.proxyAuthMethod`, as Git's `GIT_HTTP_PROXY_AUTHMETHOD` and only as one of Git's keywords, because Git needs it to authenticate to a sandbox proxy whose credentials are in `https_proxy`. Its Git reads use `gh auth git-credential` as the only credential helper, for github.com only, so a stored credential such as osxkeychain is neither read nor written. The same HEAD commit is used for the tip, CI, merger and history checks.

The gate never writes to GitHub. The permissions of the session's login are the agent account's, not read-only: the gate's own fixed requests are what keeps it to reads.

After guarded-path review, mise may read configuration under the authorities listed in “Open questions.” The release refuses variables or extra PATH components contributed by that configuration.

### Refusal cases and their tests

Each refusal is one line, `dev: refused: …`, exit 1. `tests/test_gate.py` has at least one test for each:

| Check | Refused when |
|---|---|
| Settings | no `[gate]` table; bad `repo`, `merger`, `verb`, `release` (missing, not executable, `..`, untracked, a symbolic link, git mode other than `100755`), `ci`, `checks_app`, `required` (empty or blank), `guarded`, `loaded`, `keep_env`; `gh` not in `tools`; an unknown key, a key given twice, a blank value or array item (`conf.awk`) |
| Re-run | the other release verb or a retired internal entry; unexpected `GIT_CONFIG_*` entries; a variable or `PATH` entry added by a mise configuration (repository, parent directory, global) |
| Lock | another release or baseline change of this clone is running |
| 1. Tree | `git ls-files -v` fails; an `assume-unchanged` or `skip-worktree` entry; a modified or untracked file; an ignored file mise loads (`mise.local.toml`, `.tool-versions`, `.config/`); an ignored file matching `loaded` |
| GitHub login | `gh` has no working login in the session |
| 2. Tip | the origin ref cannot be read within the deadline; `HEAD` is not `origin/main`; GitHub's `main` differs or cannot be read |
| 3. CI | runs cannot be read; no run; a run not completed; a run neither green, neutral nor skipped, on any page; a required run missing, or from another App |
| 4. Merged by | PRs cannot be read; not the merge commit of a PR into `main`; several PRs; merged by anyone but `merger`; the PR cannot be read |
| 5. Since the last release | no record, a malformed one, or one whose commit is not in the clone (the refusal names `./dev gate --baseline <sha>`); `HEAD` does not descend from it; a first-parent commit after it that is not the merge commit of one PR into `main` merged by `merger` (a direct push, finding K21) |
| 6. Guarded diff | a path of the fixed set, of either `guarded` list or either release command changed, or a `[gate]` setting changed, and no terminal; PA does not type `yes` |
| Check | `./dev check` fails (run after check 6, without the GitHub credential) |
| Release | the release command fails (logged, not recorded); `last` changed during the run (not overwritten) |
| Baseline | no terminal; the commit is unknown or not on `origin/main`; PA does not type `yes` |

The mise-file scan excludes regular ignored `.DS_Store` files. A path explicitly covered by the release's `loaded` setting still triggers that check.

The gate tests use synthetic Git histories, fixture API responses, inert release commands and real mise in a temporary consumer.

### Moving a live repository to it (sessions 26 and 27)

`dev.conf` becomes the `[gate]` table; `scripts/` gets the release command, cut from the repository's `./dev` (`run_apply` and the `tfvars` checks for `network-config`; `read_target`, `release_deploy` and the host-`HEAD` check for `ha-config`, with `--check` exiting 3). The record directories keep their names (`dev-apply`, `dev-deploy`), so the last released commit carries over. The first release under the core finds no `[gate]` table at that commit, so PA confirms every setting as new along with the diff of the fixed set. Each live repository's `.githooks/` copies are deleted (the core hooks replace them), its `guarded` list keeps only paths outside the fixed set, and in `ha-config` nothing (the house host included) may push to `main` any more (check 5 refuses any first-parent commit that is not a PA merge).

Sessions 26 and 27 must enumerate every repository check and release entry, sourced file, script, local action and executable configuration dependency. Resolve every symlink component through to its tracked in-repository target and guard both link and target. Replace external or untracked execution dependencies with a reviewed pinned installation or refuse adoption. Change each representative indirect dependency and symlink target in a fixture and verify the release shows its diff or refuses. Record the inventory and evidence on the consumer adoption SHA.

## Guard

`harness/guard` is the one pre-tool-use hook of the core, for Claude Code, Codex and Antigravity (report 2.2, 'Hooks'). It reads the shell command an agent is about to run and denies:

| When | What | Why |
|---|---|---|
| Always | a push to `main` or `master`; a push of every branch (`--all`, `--mirror`, a bare `:`) or of a wildcard refspec (`refs/heads/*:…`); a force push (`--force`, `-f`, `--force-with-lease`, `--force-if-includes`, `+refspec`, a short-flag cluster holding `f` such as `-fu`); a remote branch deletion (`--delete`, `-d`, `:branch`, `--prune`); git's abbreviations of those long options (`--forc`, `--del`); a skipped git hook (`--no-verify` on any git command, `git commit -n`, `-c core.hooksPath=` or `--config-env=core.hooksPath=` before a verb that can run hooks, below); a git alias defined on the command line (`-c alias.…`, anywhere in a git command, quoted text included) | PA merges; the git hooks run `./dev check` |
| Always | a stored `git config` change of `core.hooksPath` or `alias.*`, in any scope or file: a key with a value, `set`, `--add`, `--replace-all`, `unset`, `--unset`, `--unset-all`, and `remove-section` or `rename-section` (with or without `--`) of `core` or `alias`; and `git config edit`, `--edit` or `-e` ('Stored git settings', below). Reads pass | a stored setting outlives the command: without `core.hooksPath` no later commit or push runs the hooks, and an alias hides a later verb. `./dev setup` sets `core.hooksPath` (issue #363) |
| Always | a `gh issue` or `gh pr` verb other than `view`, `list`, `status`, `diff`, `checks` and `checkout` (or their aliases `ls` and `co`), or a `gh api` REST write (`POST`, `PATCH`, `PUT`, `DELETE`, or a field without `GET`), in a repository PA does not own: one named by `-R`/`--repo` (with or without a host), a GitHub URL (the host in any case), a `repos/OWNER/NAME` path or a `GH_REPO` assignment; the method, the fields and the endpoint are read as gh reads its options (the parse of #364 below): a field attached to its flag (`-fbody=…`) or in a cluster after gh api's boolean `-i` (`-iFbody=…`, `-iXDELETE`) makes a write, a word that another option takes as its value (`-t -XGET`) is no method, and the endpoint is found after any number of options, and after a lone expansion that may hold some (`$FLAGS repos/…`, issue #424); a literal owner beside a `{repo}` or `:repo` placeholder (`repos/vercel/{repo}/…`) names the target's owner; a numeric route (`repositories/<id>/…`), which names no readable repository; or, when no target argument names the repository (`-R`, the URL right after the verb, the endpoint, `GH_REPO`), gh's default: a `GH_REPO` assignment that prefixes the command itself, a `GH_REPO` assignment anywhere else in the request (it may not apply to this write, so the write must name its repository with `-R`), `GH_REPO` in the environment (`[HOST/]OWNER/REPO`), the unknown directory of a command that changes directory first (`cd …&&`, read from the commands with prose masked, so a `cd` in a comment body is no command), else every remote of the call's working directory (Codex's `workdir` included) by its resolved URL, read once per request, where an SSH remote on another host that could be a GitHub alias counts as not PA's; a GraphQL post, edit, deletion, reaction or vote on an issue, comment, PR, review or discussion (`createIssue`, `addComment`, `addReaction`, `createPullRequest`, `updatePullRequest`, `addPullRequestReviewThreadReply`, …), in any repository; a GraphQL document read from a file (`-F query=@…`, `--input`), with the endpoint written `graphql`, `/graphql` or as a URL, with or without a query string; the endpoint is the first word after `gh api` that is no option or option value, so a field value that ends in `/graphql` does not make a REST write a GraphQL call | only PA posts or comments in a repository PA does not own ([ADR 0007](../harness/docs/adr/0007-github-access-identities-and-approvals.md), decision 5): `/dev-file-upstream` prepares the post. A GraphQL mutation names its target by node ID, which the guard cannot resolve offline, so it fails closed; in PA's repositories the REST endpoints name the repository (issue #340) |
| In the Codex shell tool | each `claude` pattern of a `pa` or `deny` row of [`github-policy.json`](../harness/github-policy.json) that GitHub does not enforce: the REST forms of a push to `main`, a forced ref update, a remote branch deletion, and Actions secret and variable writes with a literal owner and name | Codex's rules match literal argument prefixes only, so the renderer gives Codex no rule for these patterns; Claude Code's rendered `deny` carries them there (issue #338, [What carries each form](../harness/github-policy.md#what-carries-each-form)) |
| Always | a `gh api` call that gh reads as a form those patterns name, in any spelling the guard rewrites: the method in any case and pflag form (`-XPATCH`, `-X=PATCH`, `-X patch`, `--method=DELETE`, after the endpoint, in a cluster after `-i` such as `-iXDELETE`); no method with a field or `--input` (gh sends POST); a force field from `-F`, `-f`, `--field` or `--raw-field`, attached (`-Fforce=true`, `-F=force=1`) or not, with any value but `false` or `0`; an `--input` body, which may set force; and the policy's own spelling after `command`, a path to gh, with quotes the shell removes (`\gh`, `"gh" api`, `gh 'api'`), or in Antigravity, where no rendered rule matches it. A word that an option takes as its value (`-t -XGET`, `-f -X=GET`) is not read as a method, a tab separates words as a blank does, and a gh api call in quoted shell code (`bash -c '…'`, `eval '…'`, `"$(…)"`, a backtick) is judged too, two levels deep: the same views split it into simple commands, keeping its own quotes, so a `;` inside a quoted header is no boundary and each call keeps its own options. The refusal names the method and endpoint only, never a header or field value, which can hold a token. In context-mode, the forms of every rendered row, `ask` rows included | the guard rewrites the call into the patterns' spelling (upper-case `-X METHOD` right after `gh api`; the options with their values; the endpoint; each field in both `-f` and `-F` spellings, `ref=` first; `-F force=true` at the end) and applies the policy's patterns to the rewrite, so the policy file stays the one source (issue #364). The rewrite reads the quote-aware view: a quoted argument with blanks becomes `_`, so prose in a body is not the call. Past 512 words it denies, to stay within the hook timeout |
| Always | the `gh api` rules of this table, for the other spellings of a path that GitHub reads as the plain one: a `//` or `/./`, a leading `./`, a final `/.`, a percent-encoded letter, digit or `-._~/` (`%2E`, `%2F`), and a `#fragment`, which gh does not send. A write through a `..` segment is refused whatever it names. Reads pass in every spelling | each simple command that holds such a spelling is judged twice, as written and with its paths in the plain spelling (`plain_paths_awk`), so no rule needs to know the spellings and the second reading only adds refusals; an expansion in a path stays as written, and a word of over 16 KB or 64 expansions that may be the endpoint is refused (issue #406) |
| Without PA's approval | `gh issue close`, `gh issue delete` or `gh pr close`, and a REST write that sets the `state` of an issue or a PR to anything but `open`, unless the item was opened by the agent account `folotp-agent` or one of the Apps `folotp-claude`, `folotp-codex` and `folotp-antigravity`; every GraphQL `closeIssue`, `closePullRequest` and `deleteIssue` ('Approvals by content', below). Where the guard cannot ask, an issue closes on PA's yes in chat, recorded on it ('PA's yes in chat', below) | PA approves the closure of what the agent did not open (ADR 0007, 'Initial policy content'; issue #331) |
| Without PA's approval | a change of a file under `.github/workflows/` that meets no `pre-push` hook: a REST write to `contents/.github/workflows/…` in any spelling of the path (above); a Git tree (`git/trees`) that names that folder or reads its content from a file; a GraphQL `createCommitOnBranch` that names it, or holds a `\u` escape; a contents path or a tree entry that holds an expansion; and `push-workflow` ('Git hooks'). In any other form that may run it, `push-workflow` is refused, and so is a command that names `HARNESS_APPROVED_WORKFLOW_PUSH` outside prose or a text search | workflow files are PA's to approve (ADR 0007, decision 4; issue #330) |
| Always | `gh pr merge` and `gh pr ready`, with any flags before the group or the verb (`gh -R o/r pr merge 5`, `gh pr -R o/r merge 5`; the same holds for `gh release` and `gh api` below); the REST merge endpoint; the GraphQL mutations `mergePullRequest`, `markPullRequestReadyForReview` and `enablePullRequestAutoMerge` anywhere in a command | PA merges and marks PRs ready (session 24, K2) |
| Always | a write of files, branches or PRs in another repository than the current checkout's: a `git push`, every `gh pr` verb that writes more than a comment or a lock (`create`, `new`, `edit`, `close`, `reopen`, `review`, `revert`, `update-branch`), `gh stack link`, `unstack` or `delete`, a `gh api` write (DELETE included) on `contents`, `git/…`, `pulls`, `branches`, `stacks`, `merges` or `merge-upstream`, or a GraphQL `mergeBranch`, `revertPullRequest` or `createCommitOnBranch`, whose every `repositoryNameWithOwner` must be written out as this checkout's repository. The other repository is named by `-R`/`--repo`, a GitHub URL or the endpoint; or, for a `gh` write that names none, by `GH_REPO` (the last assignment in front of the command, or the environment), else by gh's default in the checkout: the one that `gh repo set-default` stored, or a remote named `upstream` or `github`, which gh prefers to `origin`. A `--repo` of a program before `gh` does not count as a name for `gh`. In an endpoint, `GH_REPO` or the checkout fills only the `{owner}` or `{repo}` placeholder (`repos/{owner}/NAME`). A `GH_REPO` set anywhere else in the request (`export`, `read`, a loop), or a `gh repo set-default` in it, may not apply to the write, so the write must name its repository. Issue commands and reads pass. Not covered: a `git push` or `gh stack link --remote` to a remote of another name than `origin`, and a `git push` after a `cd` | each repository's changes are made in a session of its own checkout, whose hooks and gates apply (issues #267, #423 and #427) |
| Always | a write whose repository is hidden in text that the shell or `xargs` replaces (an expansion, a brace, a glob, `{}`, `%`), so that neither the row above nor the rule for repositories PA does not own can judge it: a `-R` or `--repo` value (`-R $REPO`, `-R folotp/$NAME`), a GitHub URL right after a `gh` verb, the `repos/OWNER/NAME` part of a `gh api` path or what stands before it (`$URL`, `{}/contents/a.md`), a path that `xargs` adds; for `git push`, `--repo`, a URL, or a whole remote in an expansion. Issue and comment writes count too | the agent writes `OWNER/NAME` out, one command per repository. Reads pass, and so does a write whose hidden text comes after the repository (`repos/folotp/x/pulls/$N`, `gh pr edit $N`), a path that names no repository (`orgs/$ORG/…`), and a push to a path (`$TMP/remote.git`). Not covered: a whole `gh` argument or a set of options in a variable (`gh pr edit $URL`, `gh pr create $OPTS`), a hidden URL after an option (`gh pr edit --add-label x https://github.com/$REPO/pull/5`), and what `xargs` appends to a `git push` (issue #427) |
| Always | `gh stack merge`, `gh stack alias`, `gh stack link` with `--open` or with `main` or `master` as anything but `--base`; `gh stack push`, `sync` and `submit`; each also through `gh extension exec stack` or the `gh-stack` binary. A `gh api` write to `…/pulls/<n>/merge`, `merge-async` or `agent-merge`, or to `ccr/auto_merge` or `ccr/ready_for_review` there, whatever stands before `pulls/` (a variable too); a GET, and a DELETE that turns Agent Merge or auto-merge off, pass | `merge` merges a whole stack, `--open` marks PRs ready, `link` pushes the branches it names, `alias` installs a script that hides the command, and the last three force-push; Agent Merge hands the PR to Copilot. The two `ccr/` paths belong to the GitHub proxy of a Claude Code cloud session: they turn on auto-merge and mark a PR ready; its other paths (`review_threads`, `comments/<id>/resolve`, `convert_to_draft`) pass (issue #425). `gh stack link`, `init`, `view`, `rebase` and `unstack` pass, and so do the REST `stacks` calls, so an agent still creates and extends a stack, in the current checkout's repository only (issue #416) |
| Always | a `gh api` write other than DELETE whose path hides in an expansion that it may be a merge. Each expansion counts as any text, slashes included, and the literal text around it must fit `[https://<host>/][agents/]repos/<owner>/<repo>/pulls/<n>/` and then `merge`, `merge-async`, `agent-merge`, `ccr/auto_merge` or `ccr/ready_for_review`. Refused: `$PR_URL/merge`, `$BASE/pulls/5/$ACTION`, `$BASE/pulls/5/ccr/$ACTION`; for a PUT, the method GitHub merges with, or a POST, which the cloud proxy may take, also `pulls/$X`; for a PUT also `repos/OWNER/NAME/$REST`, `$PR_URL/$ACTION` and `$URL` (as a POST, the row for a hidden repository refuses the last two) | the guard cannot read the value, so it asks for the path written out. Literal text that no merge has there lets the call pass: `pulls/$N/comments`, `pulls/comments/$ID`, `issues/$N/labels`, `contents/$F`. Not covered: a POST to `repos/OWNER/NAME/$REST`, which the rules for release tags and workflow dispatches judge (issue #422) |
| Always | a `gh api` call that may be a merge because its method is not written and may be hidden: an expansion stands beside the endpoint, as a word of its own (`$OPTS`, `"$@"`, `$(cat opts)`) or as the name of an option (`-$OPTS`), or `xargs` or `parallel` adds arguments. The path must show one of the merge names of the row above (`$PR_URL/merge`, `pulls/$N/merge`), or hide only the word after `pulls/<n>/` | the options may hold `-X PUT`. A read says so with `-X GET`, which the guard takes as it stands. Most calls with options in a variable read, so any other path passes, and so does an expansion that is the value of an option (`--jq "$FILTER"`), the file of a redirection or a word of a comment. Not covered: a path and options that are both hidden (`gh api "$URL" $OPTS`), a whole call in one variable (`gh api $ARGS`), a `-X GET` that a later `$OPTS` overrides, an unquoted option value that holds more options (`-H $HEADER`), and other writes than a merge (issue #424) |
| Always | in the two rows above and the other `gh api` rules that read the call as gh does (`call`, 'Which text each rule reads'), what `xargs` and `parallel` fill in counts as an expansion: the placeholder (`{}`, the word that `-I`, `-J`, `-i` or `--replace` names, and for `parallel` each replacement string, such as `{1}` or `{/.}`), or else the arguments that either adds at the end, after `:::` too. A call in the quoted command of `parallel` is read the same way (`parallel 'gh api …/{}'`). The call is judged as written too, since a placeholder can be a word of the command itself (`-I gh`). So `xargs gh api -X PUT` and `xargs -I@ gh api -X PUT repos/OWNER/NAME/pulls/5/@` are refused, and `repos/OWNER/NAME/issues/{}/comments` passes | the guard cannot read what they take in. Not covered: a placeholder in `sh -c '…'` behind another command substitution (issue #424) |
| Always | `gh release create` (or `new`) without `--draft`/`-d` that gh reads as a flag (not as the value of `--notes`, `--title` or another option; issue #379), or with `--draft=false` (or `0`, `f`); a `gh api` write to a `releases` path (a POST, PATCH or PUT, or any field) without `draft=true`, except the publication of the next row | a release starts as a draft, so that `/dev-plugin-release` or `/dev-harness-release` checks its assets before it becomes permanent (K8; ADR 0007, decision 6) |
| Without PA's approval | a move of the `stable` tag: the workshop's `scripts/pin-release.py`, whatever runs it (a program that only reads the file, `--dry-run` and `--help` pass) | it changes every plugin of the installs pinned to `stable`; PA says yes to each move, which `/dev-plugin-release <plugin> --move-stable` prepares. Every other move of a release tag is refused (ADR 0007, decision 6; issue #392) |
| Without PA's approval | the publication of a release: `--draft=false` on `gh release edit`, `draft=false` on a REST write to `releases/<id>`, and the workshop's `scripts/publish-release.py` | with immutability on, a published release is permanent; PA says yes to each one, which `/dev-plugin-release` and `/dev-harness-release` prepare (ADR 0007, decision 6; issue #305) |
| Without PA's approval | the creation of a release tag: a `git push` of `--tags`, `--follow-tags` (or a prefix of either, or the `push.followTags` setting on the command; a stored one is caught by `pre-push`), `tag <name>`, a `refs/tags/` ref, or a short name such as `organon/v1.2.0`, `harness-v1.8`, `v1.2.0` or `stable`; a REST `POST` to `git/refs` unless every `ref` it names is under `refs/heads/` (a body from a file or an expansion counts as a tag); a GraphQL `createRef`; and the workshop's `scripts/tag-release.py`, whatever runs it (a program that only reads the file, `--dry-run` and `--help` pass) | the ruleset also refuses the agent's own tag writes, but the script starts a workflow that can create the tag; `/dev-plugin-release` and `/dev-harness-release` prepare it (ADR 0007, decision 6; issue #305) |
| Without PA's approval | `issue-triage take` and `migrate` in a spelling that the client's rendered rule does not match: an absolute path, another interpreter, a wrapper, a nested shell or program, text piped into a shell, a glob for the program, or a subcommand held in an expansion (#240). A command that only reads, searches or sends such text passes. A rendered spelling goes to its rule, except where no rule can reach PA. In Antigravity, every spelling is refused (#404) | `take` is PA's directive: it schedules the issue, creates its steps and claims the first one. The refusal names the queue, `issue-triage ask` |
| Always | a REST `PATCH` or `DELETE` on `git/refs/tags/…`, `gh release delete --cleanup-tag` and a GraphQL `updateRef`, `updateRefs` or `deleteRef` | an agent never moves or deletes a release tag (issue #305) |
| Always | a direct start of the Release write workflow, or one that may be: `gh workflow run` or a REST dispatch that names `release-write.yml`, its display name or any workflow by ID, or whose workflow name or endpoint does not show (an expansion, a glob, `xargs`) | the workflow cannot tell whether PA approved; only the release scripts that `/dev-plugin-release` and `/dev-harness-release` print start it, and the client asks PA before the ones that tag or publish (issue #398) |
| Always | a local branch deleted by force: `git branch -D`, a short-flag cluster holding `D`, or a delete flag with a force flag in any order (`-d -f`, `-df`, `--delete --force`, `--force -d`, abbreviations); `git branch -d`, `-m`, `-M`, `-f` alone and `--list` pass | `/dev-delete-merged-branches` verifies the merge at the local tip. `/dev-delete-abandoned-branches` requires PA's decision for each inspected tip. |
| Always, except as below | the deletion mode of `git-prune-abandoned.sh` (`--delete` after the helper's name, through any path or wrapper) | an abandoned branch can hold the only copy of its commits: agents preview with `/dev-delete-abandoned-branches <branch>`, whose `next:` line is the exact command, and PA runs it in a terminal (review C3) |
| Asked, in an attended Claude Code Bash call | the same deletion mode, when no other rule denies the command | the guard answers `ask`: Claude Code shows PA the exact command with the previewed tip and runs it only on PA's approval, so PA decides without a terminal ([harness ADR 0004](../harness/docs/adr/0004-branch-and-worktree-cleanup-without-pas-terminal.md)). Codex, Antigravity, the context-mode tools, cloud sessions and the modes that do not prompt keep the denial |
| Where nobody answers a prompt | `./dev apply`, `./dev deploy` (quoted, through a path, `mise exec`, or `bash -c` too), and `gate release`, `gate --stage2` or `gate --baseline` | release and baseline recovery require an operator who can answer the terminal confirmation |

"Where nobody answers a prompt" includes Claude Code cloud sessions (`CLAUDE_CODE_REMOTE=true`), Antigravity, and sessions with a missing or unrecognized permission mode. The attended modes are `default`, `acceptEdits`, `plan` and `auto`. Read-only gate checks are available in all modes. For the closure of another
author's PR, and for the deletion of an issue, X23 leaves the refusal in place in Claude Code cloud: PA does it on
GitHub ([root ADR 0008](adr/0008-pa-closes-other-authors-items-in-claude-cloud.md)). An issue closes there on PA's yes in chat ('PA's yes in chat', below).

**Approvals by content** (issues #330, #331 and #305). For the "Without PA's approval" rows the guard answers `ask` in an attended Claude Code Bash call, so PA decides in the permission prompt, and denies every other call with the way to avoid the approval, or the approval queue. These rules run last, so a denial of any other rule wins. In a Claude Code cloud session in default or Accept Edits mode, a workflow-file write, a release tag or a publication in the policy's own spelling is left to the rendered `ask`, which prompts there (probe GA1). Codex's rules prompt for literal prefixes, so in its shell tool a request that is exactly one plain command starting with a rendered `ask` prefix is left to the rule; the two release scripts are such prefixes, which gives a release the same two commands in both clients. `push-workflow` is not one: Codex refuses it.

To know who opened an item, the guard must be sure which item gh would close. It looks the item up only when the whole request is one plain command: `gh`, the options `-R`, `--repo`, `-c`, `--comment`, `-r`, `--reason` and `--yes`, and one number or `github.com` URL; or a `gh api` call on `repos/OWNER/NAME/issues/<n>` or `…/pulls/<n>`. The repository is the one named, or the only GitHub repository among the checkout's remotes. A second command, an expansion, a glob, another option, a branch name, `gh pr close --delete-branch` (which also deletes the remote branch), `GH_REPO`, or repository names that disagree leave the item uncertain, and PA decides. The lookup is one `gh api` read, and gives up 6 seconds after the judge started, the `agent-guard` helper, which runs first, included (see Deadline below). No answer, an answer about another number or an unreadable item needs PA's approval too. Context-mode refuses every closure, as every form of the policy.

**PA's yes in chat** (issue #493, [root ADR 0010](adr/0010-pas-yes-in-chat-closes-an-issue.md)). Where the guard cannot ask PA about the closure of an issue, it looks for the record of PA's yes in the issue's comments of the last hour; [`github-policy.md`](../harness/github-policy.md#pas-yes-in-chat) holds the rule and the sessions it covers. The lookup of the author also says whether the item is a PR, since the `issues` endpoint closes PRs too. The second read has the same limit as the first, 6 seconds after the judge started, and no answer by then refuses the closure.

**No `/steward` or `/ship` in a local Claude Code session** (issue [#254](https://github.com/folotp/pa-agent-kit/issues/254)). Both refuse to start in a checkout whose `.claude/settings.json` sets a `PreToolUse` or `PermissionRequest` hook on shell commands, because such a hook could allow or change a call while nobody watches. The guard is that hook in every repository that uses the core, and PA chose to keep it ([harness ADR 0007](../harness/docs/adr/0007-github-access-identities-and-approvals.md#steward-and-the-guard); [ADR 0005](adr/0005-github-access-exceptions.md), X17). In a cloud session, the platform's own PR watch does that job.

**Why each refusal is still here** (issue #303). A refusal can leave the guard only when a rendered rule refuses the same commands in every client. `CarrierTest` in `tests/test_guard_approvals.py` compares each family of refusals in the guard's suite with the rendered rules. On 2026-12-22 none could leave: of the 65 commands of `ALWAYS_DENIED`, each read as one simple command, Claude Code's rules match 15 and Codex's 14, both miss options before the verb (`git -C <dir> push origin master`, `gh -R o/r pr merge 5`), short-flag clusters (`-fu`) and abbreviations (`--forc`), and Antigravity has no rendered rule (root ADR 0003, row X18). The test fails when the rules of Claude Code or Codex carry a whole family, which is the signal to look at it again.

**Messages.** Each denial names the sanctioned way in the same line (24i's refusal rule): a `/dev-` command (`/dev-status` for a PR to merge, `/dev-delete-merged-branches` or `/dev-delete-abandoned-branches` for cleanup, `/dev-run-ci-locally` for a skipped hook, `/dev-file-upstream` for a post in a repository PA does not own, `/dev-check-release-readiness` for a release verb, `/dev-plugin-release` or `/dev-harness-release` for a release) or a command in backticks (the push to a branch and the draft PR; `./dev setup` for a guard that cannot run). `tests/test_guard.py` checks every denial for one. A refusal is final: the agent runs what it names, or tells PA.

The guard denies an unreadable payload, a missing, empty or non-string shell command, a command longer than 200,000 bytes, an incomplete command split or an unknown agent. The shell rules use Bash 3.2 and `jq`. The guard reads the repository config with `awk` and writes no temporary file.

**Errors.** A client runs the call when its hook ends with another status than 2, so an exit of the guard that no decision made (an unbound variable, a bug, a `jq` that cannot write the answer) denies. The views mark words with control characters; the command's own (`\001` to `\007`, `\016`, `\017`) are replaced by `_` first, so no line of a command can pass for a mark.

**Deadline** (issue #382). A client can let the call through once its hook runs past the timeout (10 s in the bindings), and some requests need longer than that. So `harness/guard <agent>` judges nothing itself: it starts `guard <agent> judge` on the same input, waits at most 9 s and passes the verdict on. Without a complete verdict by then it stops the judge and denies ("takes too long to judge"), whatever holds the judge up: a rule, `jq`, `git`, the path and forwarding helper, the lookup of who opened an issue, or a payload that never ends. A judge that dies denies too. The second process adds about 10 ms to a call. Both processes read Bash's `SECONDS`, which counts ticks of the clock: a tick between their starts takes up to a second from the 9, so the author lookup ends before the judge's second 7, which leaves a full second for the verdict (#432). Never bind `guard <agent> judge` in a client: that run has no deadline.

**Time.** The deadline refuses, so the rules still have to be fast enough for ordinary long requests. Bash 3.2's `${var//…}` and jq regex functions can take quadratic time on long input. The guard builds both views in jq one character at a time (`explode` and `foreach`) and passes only candidate commands to Bash. When the input has no quotes, backslashes, dollar signs, `;`, `&` or `|`, both views emit the input directly, including its existing newlines. Measured on a Mac, the shell rules took 0.07 s for 6 KB, 0.4 s for 50 KB and 1.5 s for 190 KB. A 50 KB double-quoted body of 2,200 lines took 3.2 s of CPU while each line was judged as a command (4.5 to 4.7 s in the first reports). Since #365 the body is masked first and takes 0.2 s; with a backtick in it, which leaves it unmasked, it takes 0.9 s, because the repository rule no longer forks a process for each line and a glob stands before each regex. A 180 KB commit message went from 1.5 s to 0.5 s, and a `gh api` call with a 185 KB body, which took over 10 s, past the hook timeout, takes 2.2 s, because a letter is copied without the tests for quotes and the `gh api` spellings reuse the split of the other rules (2026-12-22, one Mac, nothing else running; the same run costs up to 1.7 times the CPU under load). Spaces take the same short path as letters, the narrower mask is read once and only where the wider one changed the command, and the search for a hidden `alias` or function builds the views only where one can hide: a `gh api` call with 100,000 blanks in a quoted field, which took 9.1 s of CPU on GitHub's runner, went from 5 s to 1.5 s on a cloud container (#382). To cut a text after a match, a rule uses `cut_at`, never `${text#*"$match"}`, which tries every end of the text before the match: with 150 KB in front of the match that took 30 s, and `cut_at` takes 0.1 s (#382, the same in Bash 3.2 and 5.2). Some long requests still reach the deadline and are refused: thousands of lines that each call `gh api`, `git push` or `gh issue`, or about 190 KB of unmasked lines that each hold an empty quoted word and a word such as `api`, or comments whose bodies hold substitutions. Split such a request, or put its text in a file. The path and forwarding helper has its own 8 s limit; where the rules before it took longer than a second, the guard's deadline comes first. The policy's forms are one alternation of 12 KB, which Bash compiles again for every command it tests: on macOS that took 4 s of the 5 s for a 400-line script in context-mode, and 3 s for one 95 KB `gh api` line (issue #470). So one `grep` first reads the whole list of commands, or a line over 4 KB, and Bash tests the forms only on what it names. When `grep` did not read everything, Bash tests every command. The answer holds for that list only: another view of the request can show a field value that this one masks.

`tests/test_guard.py` checks CPU time for the guard and the children it waits for against 90% of the configured hook timeout (9 s): GitHub's runner takes 2 to 3 times the CPU time of a Mac, up to 7.6 s for the tested inputs. It checks elapsed time against the full timeout (10 s), and that a hanging `jq`, an endless payload and 5,000 `gh api` calls are refused within it. The CPU budget was 5 s until #383. Parallel test processes on Codex Cloud reproduced four failures of an earlier 5 s elapsed-time check while measured CPU time stayed below 5 s. See [#353](https://github.com/folotp/pa-agent-kit/issues/353) and [PR #366](https://github.com/folotp/pa-agent-kit/pull/366).

Commands are matched as text, in two views, and a denial in either denies (a line that both views hold is judged once):

- **Flat.** A line ending in a backslash is joined to the next, `$'…'`/`$"…"` markers, `"` and `'` quotes and backslashes are removed, and every `;`, `&`, `|` and newline starts a new simple command. So `"git" push origin 'main'`, `\git push …`, `HEAD:ma""in` and `HEAD:$'main'` read as plain words, and a quoted command (`bash -c 'git push origin main'`) is judged as code.
- **Quote-aware** (Codex second read of 24b, C5). Only an unquoted `;`, `&`, `|` or newline starts a new simple command; quotes are removed and the blanks inside a quoted or escaped argument are kept as a non-blank byte, so the argument stays one word. So a quoted separator does not cut a command in two (`git -C '/tmp/a;b' push origin HEAD:main` is denied), and text inside an argument is not an option (`gh release create v1 --notes 'use --draft'` is not a draft and is denied). The escapes of `$'…'` are decoded as bash and zsh do (`$'ma\x69n'` is `main`), and a decoded blank or control character is kept as the same non-blank byte.

**Nested shell code** (issues #384, #385 and #386). Neither view follows the quotes inside quotes: in `bash -c "git -C '/a;b' push --force origin f"` the flat view cuts the command at the `;` and the quote-aware view sees one word. So after every other rule, `harness/shell-code.awk` reads the text (the `wide` one, 'Which text each rule reads') once more as a shell does, and the rules that judge a command read what it finds beside the two views, never instead of them. It reads with their own quotes:

- the commands of a substitution (`$(…)`, `<(…)`, `>(…)`, backticks), in double quotes, in `${…}` or bare, and the command around it, where the substitution stands as `$()`;
- the commands after a comment or a heredoc that holds a quote (`# don't`), which the two views read as an open quote;
- the words after `-c` of a shell (`sh`, `bash`, `zsh`, …, `su`, or a program held in a variable), whatever options stand around the `-c`, and the here-string or heredoc that feeds a shell;
- the words after `eval`, `ssh`, `watch`, `parallel`, `trap` and `git submodule foreach`, joined with blanks.

A shell or one of these counts as the program when it is the first word of the command, or stands after a wrapper such as `env`, `sudo`, `timeout` or `xargs`; a shell's name followed by `-c` counts anywhere.

The body of any other heredoc is text, so an apostrophe in a commit message written with `<<'EOF'` opens no quote and a command between backticks there is Markdown; with an unquoted delimiter its substitutions are read. It reads each entry of `ctx_batch` on its own, and `ctx_execute` code only when its language is a shell or missing. The `gh api` rules read the calls it finds too, with their field values. A request with more than 8 levels of code in quotes, 40 substitutions open at once, 400,000 characters over all levels or 500 different lines found is denied, and so is one whose reader fails. The reader takes up to 1.6 s of CPU for 190 KB on a cloud container.

**Redirections** (issues #378, #381 and #394). The shell takes a redirection out of the words before it runs a command, so `gh pr 2>/dev/null merge 5`, `git push origin main>/dev/null` and `git push 2>&1 origin main` are the refused commands. The same reader prints each simple command that holds an unquoted `<` or `>` once more without its redirections, at the top level, in a substitution, in a redirection's own file or in nested shell code, when it names a program of the rules (`git`, `gh`, `gate`, `dev`, …). It takes out the descriptor (`2`, `{fd}`), the operator (`>`, `>>`, `<`, `<>`, `<<`, `<<-`, `<<<`, `>&`, `&>`, `>|`, zsh's `>!` and `>&|`) and the file, which is one word with every quote and substitution in it. `<(…)` and `>(…)` are words and stay. The rules judge these lines beside the ones as written, never instead, so a redirection can add a refusal and hides none. Where bash and zsh read `>! file` differently, both readings are judged. A redirection also ends the word it is attached to in the two views. A word that makes a command harmless counts in this spelling only where the reader follows the whole request, that is in a shell command without quotes, backslashes or heredocs and not in context-mode: there `gh release create v1 --draft>/dev/null` is a draft and `git -c core.hooksPath=/dev/null log>/dev/null` only reads, and both pass; elsewhere they are refused, so write a blank before the `>`. `gh release create v1 > --draft` writes a file named `--draft` and is refused.

Known limit: a redirection in shell code that the reader does not follow still hides a word. That is code in another language (`python3 -c "os.system('gh pr 2>/dev/null merge 5')"`, `ctx_execute` with another language) and text piped to a shell (`echo '…' | bash`). The flat view still judges such code as written, and the rules of the release commands and of `issue-triage take` and `migrate` drop their exemption for readers such as `echo` when a pipe feeds a shell or an interpreter.

Release API checks also inspect the structure of a source write. A request can print PA’s publication recipe when every command is a standalone `cat > path <<'MARKER'` or `cat <<'MARKER' > path` write, with a literal path and an exact closing marker on its own line. Several such writes can appear on successive lines. A pipeline, expansion in the header, missing terminator, or additional executable command restores the usual release checks for the entire request. The literal-write reader denies the request if it needs to inspect more than 4,096 lines. This bounds per-line shell work even when blank lines fill most of the request. The reader accounts for every input byte before accepting the write, so an interrupted read also retains the usual release checks. All other guard rules inspect both original views.

So quoted text is judged as code (flat view), except the prose described below: put a test payload in a file. A backtick ends a word, as `)` does, only where the shell may run what it holds: in single quotes, after a backslash or in a command with a quoted heredoc (`<<'EOF'`), a command name between Markdown backticks is text, unless a nested shell gets the quotes (`bash -c '…'`, `eval '…'`) (in context-mode, the policy's own patterns still count it). Each view's simple commands are judged on their own, so a release creation is denied when either view finds it without a draft flag. Inside a nested shell the reader of nested code keeps the notes in one word, so `bash -c 'gh release create v1 --notes "x --draft"'` is denied too.

**gh prose** (issue #212). The text of a `gh` comment, body, title or release notes goes to GitHub and is never run, so a refused command it quotes, on any of its lines, is not refused. Before the two views, the guard replaces with `''` each single-quoted literal that is the whole value of a prose flag of a gh command that sends text:

| Command | Prose flags |
|---|---|
| `gh issue` or `gh pr`, then `create`, `new`, `comment`, `edit` or `review` | `--body`, `--title`, `-b`, `-t` |
| `gh release`, then `create`, `new` or `edit` | `--notes`, `--title`, `-n`, `-t` |

The literal follows the flag as the next word (`--body '…'`) or after `=` (`--body='…'`), and the flag must be an option itself, not the value of the option before it ('Wider prose', below). The command starts with `gh`. The rules still read the rest of the command: `gh release create v1 --notes '…'` without `--draft` is still denied.

The exemption is narrow on purpose, because quoted text is code where a shell runs it (`bash -c '…'`, `sh -c`, `eval`, `ssh host '…'`, `watch`). It does not apply to:

- a double-quoted value ('Wider prose', below, adds it where nothing in it expands) or a `$'…'` one, a value followed by more text in the same word, or the second literal after a flag;
- another program before `gh` (`eval gh …`, `ssh host gh …`), a gh flag before the group (`gh -R o/r issue …`) or another group or verb (`gh pr merge`; for `gh api`, see 'Wider prose');
- a command where the guard's reading of the quoting could differ from the shell's: an unterminated quote, a heredoc (`<<`), a comment, a backtick, or `$(` or `${` outside single quotes. The whole command is then judged as written. A `(`, `)`, `<` or `>` ends the exemption for the rest of its simple command;
- a command that mentions `alias`, `function`, `git (` or `gh (` outside such literals, however the name is quoted, which could redefine the program. Any other `()` (a definition of several names, or a search for `deny()`) drops only the wider mask: commit messages, `gh api` fields and double-quoted prose are judged, and the single-quoted prose of `gh` stays masked;
- `ctx_batch`, whose commands run one by one, so a quote cannot span two of them, and `ctx_execute` code in a language other than `shell`.

Where it does not apply, the way out is unchanged: `--body-file <file>` or `--notes-file <file>`.

**Wider prose** (issues #345, #340, #363 and #365). Every rule that judges a command reads a text with more prose left out: also the value of a `gh api` field (`-f body='…'`, `-f 'body=…'`, `--field`, `--raw-field`), a `git commit` message (`-m '…'`, `-am '…'`, `--message='…'`, after git's own options such as `-C <dir>`), the `--question`, `--title` or `--why` of the checkout's own `issue-triage` (`ask`, `create`, `edit`, `close`, `reopen`, `duplicate`; #240), and a double-quoted prose value (`--body "…"`) unless it holds a backtick, `$(` or `${`. A masked value keeps its place as one word (`'_'`), so the endpoint after `-f 'body=…'` is still read as the endpoint. The limits above hold for this mask too, and a command that mentions `git (` outside the prose is left as written.

A literal counts as prose only when the flag before it is an option itself. In `git commit --trailer -m '--no-verify'` the `-m` is the trailer's value and the literal a live option, and in `gh release create v1 --draft --notes --notes '--draft=false'` the second `--notes` is the first one's value and the literal would publish the release (which needs PA's yes, `/dev-plugin-release`). So a flag right after another option counts only when that option holds its value (`--repo=o/r`, `-XPOST`) or is one the guard knows to take none (`--draft`, `--amend`, `-a`, …); after any other option, a redirection or a `--`, the text is judged. So is the text after a word with an expansion (`$T`, `$'--trailer'`, `{a,--trailer}`, a glob), which can become such an option; only the single-quoted gh prose of #212 may follow one (`gh issue comment "$n" --body '…'`). The way out of a refusal there is to put the prose flag first, or `--body-file`, `--notes-file` or `git commit -F`.

**Which text each rule reads** (issue #365). `ProseRulesTest` in `tests/test_guard.py` runs one command per row in every client and in context-mode, quoted as prose and as code, and fails when this table and its own list differ.

- `wide`: the text without any of this prose.
- `fields`: the same, but when the request has a `gh api` call outside prose, the narrower text of 'gh prose', where field values, commit messages and double-quoted text stay. No other command has field values, so a commit message that quotes a GraphQL form passes on its own.
- `call`: the narrower text, each `gh api` call read as gh reads it, where a quoted value with blanks is one word. So `-f 'state=closed'` is seen, and a body that mentions it is not.
- `written`: the narrower text, always.

| Rule | Text | Why |
|---|---|---|
| GitHub Keychain items | wide | a command |
| printing the GitHub credential | wide | a command |
| baseline recovery | wide | a command |
| release verbs | wide | a command |
| contents of another repository | wide | the target is a flag, a URL, the endpoint, `GH_REPO` or gh's default; a link in a PR body names no target |
| hidden repository of a `gh` write or a push | wide | the target is a flag or a URL (#427) |
| `--no-verify` | wide | an option; quoted in a message it skips nothing |
| `git commit -n` | wide | an option |
| push to `main` | wide | a command |
| force push, every branch, remote deletion | wide | a command; gh api's own `-f` is no force flag of a push that its body quotes |
| forced local branch deletion | wide | a command |
| abandoned branch deletion | wide | a command |
| `gh pr merge`, `gh pr ready` and the REST merge | wide | a command and an endpoint |
| `gh stack` commands that merge, mark ready or force-push | wide | a command |
| `gh release create` and `edit` | wide | a command and its options; `--draft` in the notes is no option |
| `-c core.hooksPath` | wide | an option (#345) |
| stored git settings | wide | a command (#363) |
| stored `gh` aliases | wide | a command (#418) |
| posts in a repository PA does not own | wide | a command and its target (#340) |
| closures | wide | a command (#331) |
| approval of a workflow push | wide | a command, or a variable that a command sets (#330, #445) |
| policy forms in context-mode and Codex | wide | commands; the next rows judge the forms that sit in a field value |
| GraphQL merge, ready and auto-merge | fields | the mutation is in the `query` field |
| GraphQL document from a file | fields | `query=@file` is a field value; the policy's GraphQL forms are judged with it |
| GraphQL posts | fields | the mutation is in the `query` field |
| GraphQL closures and commits | fields | the mutation and the path are in the `query` field; the repository of a commit is read in the whole command (#427) |
| releases through `gh api` | fields | `draft=true` and `draft=false` are field values; `/dev-plugin-release` publishes after PA's yes |
| `gh api` forms of the policy, in every spelling | call | `force=true` and `ref=…` are field values |
| hidden repository of a `gh api` write | call | the endpoint, and no word of a field value (#427) |
| a merge whose path or method is hidden | call | the endpoint and gh's own arguments; the `$x` of a quoted jq filter is none (#422, #424) |
| workflow files and closures through `gh api` | call | `state=closed` and a tree's `path` are field values |
| `-c alias.*` | written | the suite keeps this refusal in quoted text (K3, #345) until PA decides otherwise |

A request of literal `cat > file <<'X'` writes only runs no command, so the rules of #338, #340, #345, #363, #418, #423 and #427 skip it, as the release API checks do; a `ctx_batch` request is never one, because it runs each entry on its own; past the 4,096-line budget it is judged by every rule.

**core.hooksPath** (issue #345). `-c core.hooksPath=…` or `--config-env core.hooksPath=…` skips the hooks only on a verb that runs them. The guard reads each git command word by word from `git` to its verb (`-C`, `--git-dir`, `--work-tree`, `--namespace`, `--super-prefix` and `--attr-source` take the next word, every other word starting with `-` is an option) and refuses the setting unless the verb is one that runs no hook: `annotate`, `blame`, `cat-file`, `config`, `describe`, `diff`, `for-each-ref`, `grep`, `help`, `log`, `ls-files`, `ls-tree`, `name-rev`, `rev-list`, `rev-parse`, `shortlog`, `show`, `show-ref`, `status`, `var`, `version`, `whatchanged`, or no verb (`--version`). Any other verb counts as one that runs hooks, an unknown one included. On a read-only verb, another `-c` beside it is refused as well, because a pager, an fsmonitor or a diff driver it names inherits the setting and could commit without hooks; only `core.fsmonitor=` with an empty or false value may sit beside it, as in `git -c core.fsmonitor= -c core.hooksPath=/dev/null log`. For the same reason it is refused beside a verb option that starts a program, in any spelling git accepts (`-O` alone or in a short bundle such as `-iO…`, a unique prefix of `--open-files-in-pager` or `--ext-diff` such as `--open-f` or `--ext`, `config -e`, alone or in a short bundle such as `-ze`, a prefix of `--edit`, or the `config edit` subcommand of Git 2.46 and later), anywhere in the command, and in a request whose commands, with prose masked, set `GIT_*`, `PAGER`, `LESSOPEN`, `LESSCLOSE`, `EDITOR` or `VISUAL`. A `-c` after the verb is the verb's own option (`git commit -c <commit>`). The guard reads 4,096 characters of each command and at most 32 such settings in one simple command, and denies past either. `-c alias.…` stays refused on every verb, in quoted text too.

**Stored `gh` aliases** (issue #418). `gh alias set` and `gh alias import` are refused in every client, whatever the alias expands to: a later `gh m 5` shows the guard no verb, and `import` and `set <name> -` read text that the command does not show. `gh alias list` and `gh alias delete` pass. The guard does not see an alias that already exists, nor one written straight into gh's configuration file.

**Stored git settings** (issue #363). The guard finds the verb after git's own options, so `config` as an argument of another verb (`git -C <dir> grep config`) is no call, and reads the words after it as git reads them (measured on git 2.54): options first, up to the first other word or `--`; an option that takes a value (`--file`, `--type`, `--comment`, …) takes the next word, so `--comment --get` makes no read; then a verb of Git 2.46 and later with its own options, or a key. Keys and sections match without case, and options in any unique abbreviation.

| Form | Decision |
|---|---|
| `--get`, `--get-all`, `--get-regexp`, `get`, `--list`, `-l`, `list`, or a key alone | passes |
| `core.hooksPath` or `alias.*` with a value; `set`, `--add`, `--replace-all` | refused |
| `--unset`, `--unset-all` and `unset` of either | refused: without `core.hooksPath` git looks in `.git/hooks`, so the tracked hooks stop; an existing alias is PA's own |
| `remove-section` of `core` or `alias`; `rename-section` from or to either | refused: removing or renaming `core` drops `core.hooksPath`, and a rename to `alias` makes every key of the section an alias |
| `config edit`, `--edit`, `-e` | refused whatever the scope: `GIT_EDITOR` can write any key, which the text does not show |

A redirection (`2>/dev/null`, `2>&1`, `>|file`, attached to a word or not, even between an option and its value) is no value and hides none, a comment ends the call, and the words inside a substitution (`--file $(git rev-parse --git-dir)/config`) are none of the call's. Only the first word after the options is the key, so a value may mention `alias.co`; a word that starts with an expansion (`$OPTIONS`) may be options or nothing, so the key can follow it. A brace expansion before the key or in it (`{core.hooksPath,/x}`) is refused. A key alone after `xargs` is refused, because `xargs` adds a value that the text does not show.

An empty value (`git config core.hooksPath ''`) turns the hooks off too, and an empty word can be the value of an option (`--comment ''`), but both views drop the quotes that show it, and both end a command at the `&` of `2>&1` or the `|` of `>|`. So for each simple command with an empty quoted word, a quoted or escaped word that starts like a redirection or a comment, a quoted bracket or angle in a `git config` call, or such an `&` or `|`, the guard also judges a line in which a mark stands for it, beside the plain lines. The quote-aware view shows a call at the top level exactly. When the request may hold shell code in quotes (`bash -c '…'`, `eval`, a git call inside one quoted word), the flat view splits a quoted value into words; there the key may stand anywhere after the options, and a comment after a read counts as a value. The core.hooksPath rule and the `gh api` rules read these lines too (`git -C '' -c …`, `gh api -q '' -X …`).

The guard reads 4,096 characters of each call (a longer read passes), at most 32 calls in one simple command and 15,000 words in a request, counting a line that both views hold once, and only calls that name one of these keys or an editor. It denies past any of these limits, when the verb is not among the first 64 words, and when a bracket does not close. `./dev setup` still works: it runs `git config` itself, inside a script, and the guard reads the command that starts the script.

What it cannot see, by design (it reads text, not the shell's evaluation):

- a bare `git push` (or `git push origin HEAD`) while the checked-out branch is `main`: the destination comes from the branch and its upstream, not the text (the core's `pre-push` hook refuses it, 'Git hooks', where `./dev setup` installed the hooks);
- variables, command substitutions and `${IFS}` tricks (`b=main; git push origin HEAD:$b`), and git or shell aliases, functions or `push.default`/`remote.*.push` settings defined elsewhere (config files, the environment, `GIT_CONFIG_*`, a `GIT_PAGER` set outside the command, which a read-only git command with `core.hooksPath` set would pass the setting to);
- a git verb after an option value with a quoted `;`, `&` or `|` where the reader of nested code does not see shell code: code in another language (`python3 -c`), or quoted for a program it does not know (`git rebase --exec "…"`);
- a `core.hooksPath` or `alias.*` setting stored without `git config <key>`: a configuration file written directly (`echo … >> .git/config`), a file that `git config include.path <file>` brings in, a key, an action or the word `config` that is held in a variable, read by `xargs` or spelled with a brace expansion outside the call's own words (`git {config,…}`, `{core,x}.hooksPath`), or `git clone -c core.hooksPath=…`, which sets it in the new clone only, where no hook is installed yet. The agent sandbox refuses a write to `.git/config`, and `./dev check` refuses an unexpected hooks path;
- a variable name put together from pieces (`p=HARNESS_APP; export "${p}ROVED_…=…"`), or a `gh api` write whose whole endpoint is a variable and that sets no `state`;
- the body of `gh api … --input <file>`: a `PATCH` of an issue or a PR read from a file can close it (a Git tree or a GraphQL document from a file is refused or asked about, above);
- interpreters and scripts: `python3 -c`, `node -e`, a script file, `make`, a GraphQL query held in a variable, `curl` to the REST API (a `gh api graphql` document read from a file is refused, above). The same holds for the `code` of `ctx_execute` (below): `os.system("git push origin HEAD:main")` is refused, `subprocess.run(["git", "push", "origin", "HEAD:main"])` is not;
- other GitHub REST writes to `main` (`/merges`, `/contents`, `/git/refs`): the `main` ruleset (bypass in pull-request mode only, [ADR 0002](adr/0002-admin-pull-request-bypass-on-main.md)) holds them in the workshop; in the live repositories the gate refuses to release past any commit on `main` that is not a PR merged by PA (check 5, since session 24c).

### context-mode tools

PA decided that context-mode never asks, so that sessions can run approved work
without supervision (#492). The committed Claude Code allow list names the
context-mode work and diagnostic tools. Claude Code [ignores that list in a cloud
session](https://code.claude.com/docs/en/cloud-environments.md), which starts
without workspace trust, and loads no permission rule in a project thread. So the
guard answers for it: when no rule refuses a call of a listed tool, it returns
`permissionDecision: "allow"`, and Claude Code runs the call without a prompt.

- The list is `permissions.allow` of the repository's `.claude/settings.json`, and
  only a tool's full name counts. To make one ask again, remove it there. A
  repository rule in `ask` or `deny` that covers the tool wins: the guard asks or
  refuses.
- The repository's own `ask` and `deny` rules for Bash apply to `code` and
  `commands` too, because no prompt stands before them any more. Both refuse there:
  an `ask` names the shell tool, where PA can answer.
- No list adds `ctx_purge`, `ctx_upgrade` or a tool of another server.
- Claude Code still applies the `ask` and `deny` rules it has loaded, and a refusal
  by any other hook wins ([precedence](https://code.claude.com/docs/en/permissions.md#precedence-among-rules-hooks-and-mods)).
- In auto mode, an allowed call can skip Claude Code's classifier, as a call on the
  allow list does. The guard is then the only check of the code. In plan mode, the
  answer has no effect on a call that is not read-only.
- Only Claude Code gets this answer. Codex and Antigravity decide with their own settings.

The hook judges
`ctx_execute`, `ctx_batch` and `ctx_index` against named protected paths. It
checks the usual secret-file classes (environment files, keys, Terraform state and
local settings) even when a repository has no additional `secret_paths`. Its
checks inspect the paths named in the payload. This is a command and
path check, as for Bash. Use the client’s filesystem controls for runtime
isolation where available.

context-mode's `ctx_execute`, `ctx_batch` and `ctx_index` are the shell and read tools of an agent that has the plugin (issue #135). Measured on context-mode 2.2.4 (2026-12-02), `ctx_execute` runs outside Claude Code's Bash sandbox: a write outside the sandbox's allow-list succeeded, because an MCP server is a separate process. Its code shows no reader of `permissions.deny` either, and a repository's guard is a hook, not a permission rule. So the guard judges these tools itself, in Claude Code and in Codex (the tool is `mcp__<server>__ctx_…`; any server name is accepted, `mcp__plugin_context-mode_context-mode__` in Claude Code). Antigravity is not covered, because context-mode does not support it.
| Tool | Argument | Judged as | By |
|---|---|---|---|
| `ctx_execute` | `code`, in any `language` | a `Bash` command: every shell rule of the table above, as text, and every rendered GitHub policy form (below) | `guard`, then `agent-guard` for protected paths |
| `ctx_execute` | `file` | a `Read` of that path | `agent-guard` |
| `ctx_batch` | `commands` | one `Bash` command per line, so that a rule matches in any of them, and every rendered GitHub policy form | `guard`, then `agent-guard` |
| `ctx_index` | `path` | a `Read` of that path; a directory is judged by its own path, not by what it holds | `agent-guard` |
| `ctx_index` | `content`, `url`, `source` | not judged: a text or a fetch, no command and no local file | |
| `ctx_search`, `ctx_resume`, `ctx_stats`, `ctx_doctor` | | not judged: the hook sees them only to answer `allow` | |
| `ctx_purge`, `ctx_upgrade` | | No guard inspection in Claude Code. Tool access follows the [Claude Code subagent tiers](#claude-code-subagent-tiers) | |
Code in a language other than a shell is read as text, as `python3 -c '…'` is through Bash: a command written out in the code is refused (so is a string that only mentions one: reword it), and an argument list or a computed command is not seen. `code` or `commands` that is missing, empty, not a string or, for `commands`, not a list of strings denies, like a shell call with no readable command; so does a `file` or `path` that is not a string. For Codex, the repository's forwarded Claude Code hooks (`.agents/hooks/agent-guard.json`) see both the original call and its `Bash` and `Read` translation.
The clients' rendered GitHub rules ([`github-policy.md`](../harness/github-policy.md)) apply to their shell tool only, so an `ask` run through `ctx_execute` or `ctx_batch` raised no prompt and a rendered `deny` refused nothing there (issue #335). The guard therefore refuses, in these two tools only, each simple command that matches a form the policy renders: every prefix and Claude Bash pattern of an `ask`, `pa` or `deny` row that GitHub does not enforce. It reads the forms from the core's `github-policy.json`, the policy's single copy, and matches them as Claude Code reads its Bash patterns, at the start of a simple command or after a blank, a separator or a path. An `ask` refusal says to run the same command through the shell tool, where the client's rule asks PA. The same projection carries Codex's gap in its shell tool (issue #338): there the guard refuses each `claude` pattern of a `pa` or `deny` row, which Codex's prefix rules cannot express. A core whose `github-policy.json` is missing or unreadable denies a context-mode call or a Codex shell call with any line the shell rules look at (one that mentions `git`, `gh`, the triage tool or another command they cover), Antigravity also fails closed when the guard cannot load the policy needed for its shell rules.
The matcher of the Claude Code binding is anchored (`^(…)$`), because a pattern with `.*` or a group is a regular expression that is not anchored, and `Read` alone would also catch `ReadMcpResourceTool` and `ReadNotifications`. A repository with its own `.claude/settings.json` merges the new matcher, which `check-bindings` reports until it does.

### Protected paths and repository hooks

The optional top-level `secret_paths` array in `harness.toml` uses paths relative to the checkout root. File patterns match case-insensitively and accept shell-style filename wildcards. A trailing slash protects a literal directory and its descendants. A leading `**/` matches a single filename pattern or literal directory name at any depth. A leading `!**/` exempts a filename from the anywhere filename rules. Directory protections still apply inside an exempt filename's parent.

`harness/agent-guard` checks named shell paths, file and search arguments, and every named file in a Codex patch, including move destinations. It checks both lexical and symlink-resolved paths. Broad searches and runtime path construction still require client filesystem permissions. Start Codex without `-s` and omit `sandbox_mode` from loaded config when the repository has a Codex permission profile.

Directory rules exempt an unquoted bare word in the positional pattern of a standalone `grep` with literal search targets and supported short flags that take no arguments, with `GREP_OPTIONS` unset or empty. This allows `grep -rn tts packages`. The same word used as a path, in a quoted or option-attached form, or in an expansion is checked by the usual path rules. File rules also check the bare pattern.

Standalone literal ripgrep searches can use a quoted exclusion with `--glob`, `-g` or `--iglob` to filter a search whose explicit regular-file operands already pass the path checks. For example, `rg --glob '!**/private.txt' needle -- docs/public.txt` checks `docs/public.txt` independently of the glob. Positive globs, the search pattern and every other occurrence still go through the path checks. A directory, stdin, a missing file or an unsupported shell or option form receives the ordinary command checks. Use `--no-config` if `RIPGREP_CONFIG_PATH` is set or the call runs through context-mode, which has a separate process environment.

Repositories with agent-specific forwarding can keep `.agents/hooks/agent-guard.json` for `scripts` and `mcp_servers`, plus any repository-specific search and refusal settings under `protected` (`hint`, `search`, `search_in_grep_pattern`). The path rules themselves come only from `secret_paths`. The legacy path keys of repository guards before harness-v1.4 (`protected.files`, `dirs`, `names_anywhere`, `dirs_anywhere`, `names_allowed`) are not read: while one remains, the helper denies every call and `harness/check-bindings` (`./dev check`) names it, so a rule is never silently unenforced (review C4). The core sync moves them, rule for rule, into `secret_paths` (see 'Sync'). One difference in meaning: a legacy `files` wildcard also matched below a directory of a matching name (`*` crossed `/`), a `secret_paths` file wildcard matches within one path level. In Codex and Antigravity the helper normalizes the tool payload and calls the matching repository hooks. Claude Code keeps its direct bindings for those hooks, and the helper calls them there only when Claude Code did not load those bindings (the paragraph 'Where Claude Code does not load the binding' below). The helper uses `/usr/bin/python3` and the standard library. A repository with an empty path list and no forwarding config only runs the shell rules.

The hook is an early warning layer. Keep the client filesystem and GitHub permissions in place.

### Bindings

Templates in `harness/bindings/`, copied to the repository root by `./dev sync` where the root file is absent or still the previous core's template; a binding file the repository keeps gets the core guard entry appended when it lacks it (see 'Sync'). They call `.harness/guard`, the synced location; this repository's own copies call `harness/guard`, and `tests/test_guard.py` checks that the two agree.

| Agent | File | Matcher | Payload read | Deny |
|---|---|---|---|---|
| Claude Code | `.claude/settings.json` | Shell, file-editing, file-read and search tools, and context-mode's tools except `ctx_purge` and `ctx_upgrade` | `tool_name`, `tool_input`, `permission_mode` | exit 2, reason on stderr. `onFailure: "block"` handles command failure. |
| Codex | `.codex/hooks.json` | All tools | Same fields as Claude Code | Exit 2, reason on stderr. The binding maps other nonzero statuses, including a missing executable, to exit 2. |
| Antigravity | `.agents/hooks.json` | All tools | `toolCall.name`, `toolCall.args` | `{"decision":"deny","reason":…}` on stdout, exit 0 |

**Where Claude Code does not load the binding.** The cloud threads of a project, and cloud sessions with several repositories, load no hook, permission rule or `env` from any repository's `.claude/settings.json`. There the plugin [`harness-guard`](../plugins/harness-guard/README.md), enabled once on PA's claude.ai account, runs the guard of each checkout ([harness ADR 0008](../harness/docs/adr/0008-guard-plugin-where-repository-hooks-do-not-load.md)). Its matcher must stay equal to the binding's (`tests/test_guard_plugin.py`). The plugin sets `HARNESS_SETTINGS_ABSENT`, and the guard then does what the settings would have done for a Claude Code call:

- It applies every rendered `ask` and `deny` rule to a Bash call, from `github-policy.json`, and every other Bash `ask` or `deny` rule of the repository's `.claude/settings.json`. A `deny` refuses. An `ask` prompts PA in an attended local session and refuses elsewhere, with the approval queue as the way on. A rule is compared with the start of each simple command, also inside a substitution, a compound command or `bash -c`, and after assignments, redirections and a wrapper such as `timeout 5`: a search for a rule's own words passes, and so does the text of a quoted heredoc (`<<'EOF'`) that `cat > file`, `python3`, `node`, `git` or `gh` reads. The heredoc must stand at the top level, after lines without open quotes, backslashes, comments, compound commands or substitutions; otherwise its text is judged as commands. The guard's own rules, `git push --force` for example, still read that text unless the request holds nothing but such file writes. Like Claude Code's own rules, this does not see a variable or an alias. A settings file that cannot be read refuses the call.
- It answers `allow` for the context-mode tools on the allow list, as everywhere in Claude Code ('context-mode tools' above). With several repositories, one guard's `allow` is enough, and a refusal or an `ask` of another wins.
- `agent-guard` runs the scripts that `.agents/hooks/agent-guard.json` forwards, as it does for Codex: a script's `ask` is a refusal. A script judges the state of its own checkout, so it does not run for a call that stays in another repository. It runs when the call names this checkout, or changes to a directory that cannot be read as written, such as a glob.

Still absent there: PA's prompt in the cloud, permission rules of other tools than Bash (`secret_paths` still protects files), hooks that the forwarding file does not list, a `PostToolUse` check for example, and `env`. To check a session, run `gh pr merge --help`: it changes nothing, and the guard refuses it.

Codex loads project hooks only in a trusted project, and only after the hooks themselves are reviewed and trusted (`/hooks`); a changed hook is skipped until it is trusted again. Codex and Antigravity run the command from the session's directory, so their bindings find the root with `git rev-parse --show-toplevel`.

Delivery, checked by hand on 2026-11-17 (session 20) with `git push --dry-run origin HEAD:main`, which every agent refused with the guard's reason:

| Agent | Version | Where | Result |
|---|---|---|---|
| Claude Code | `claude -p --permission-mode default` | linked worktree | denied |
| Antigravity | `agy` 1.5.10 | linked worktree | denied ("tool call denied by pre-tool hook") |
| Codex | codex-cli 0.169.0 | plain clone, trusted, hook trusted in `/hooks` | denied ("Command blocked by PreToolUse hook") |

**Codex does not load project hooks in a linked git worktree.** In a worktree of a trusted checkout, `/hooks` listed nothing, and the Codex CLI trust option saved no trust for the worktree's path: Codex takes the project to be the main checkout and reads `.codex/` there, not in the worktree. In a plain clone of the same commit the hook loaded. So, in Codex, a branch's hook changes cannot be tried from its worktree, and a worktree session runs the hooks of the main checkout's branch (usually `main`). Codex lists the hook as "unnamed hook"; that is cosmetic.

## GitHub login

`gh` and `git` use the login the session already has: the agent account's `gh auth login` on PA's Mac, the vendor's connection in a cloud session, the job's token in Actions (harness ADR 0007). The harness holds no credential and mints none. `harness/lib/github_http.py` sends every API request through `gh api`. Every writer checks the login first and refuses any account but the agent account. The guard refuses a command that prints the credential or reads one from the Keychain. Setup, operations, checks and failures: `harness/github-access.md`.

This replaced the App token wrapper and its owner mode in session GA9 ([#308](https://github.com/folotp/pa-agent-kit/issues/308)); the refusals they carried live in the guard, the gate, the writers and their tests.

The sync launcher and the workshop JSON hook use `/usr/bin/python3` in isolated mode.

## Agent files

`AGENTS.md` is canonical and stays under 24,000 bytes (Antigravity's limit; Codex allows 32 KiB). It holds a short shared block between `harness:shared:begin` and `harness:shared:end`, the same text in every repository, then the repository's own rules; depth goes into skills. Worktree locations by session kind are in "Where worktrees live" in `harness/README.md`. `CLAUDE.md` is `@AGENTS.md` plus Claude-only notes. Claude Code reads `AGENTS.md` alone when there is no `CLAUDE.md`, but the stub stays. Templates for the block, the stub and the symlink command: `harness/templates/`.

Repository skills live in `.agents/skills/<name>/`. Claude Code does not load that folder directly; it loads it through `.claude/skills`, one committed directory symlink to `../.agents/skills`.

**Probe** (the first entry of the workaround register; re-run it to see whether the symlink can go). In a throwaway project holding one `SKILL.md` under `.agents/skills/<name>/`, run `claude -p "ok" --model haiku --output-format stream-json --verbose` and look for the name in the `skills` list of the `system`/`init` event. Result, 2026-11-17, macOS terminal: **absent** without the symlink, **listed** with it.

The workshop links each core skill from `.agents/skills/<name>` to `../../harness/skills/<name>`. Its local harness review skill lives beside those links. The command index resolves the links so each core skill appears once.

On 2026-11-19 a disposable consumer used a relative link from `.agents/skills/<name>` into `.harness/skills/`, plus the Claude directory link. Claude Code 2.1.327 listed the probe in its startup skill and slash-command lists. Antigravity 1.5.11 returned the marker from the linked skill body.

**Desktop app and cloud session** (2026-11-17, branch `kit-agent-files`, read-only prompt, Claude Code; version not shown by either surface). Both loaded `AGENTS.md` (the shared block) and the Claude-only section of `CLAUDE.md`; both listed `bump-plugin` and `new-plugin-skeleton` (shown as skills, not as commands); both showed `.claude/skills -> ../.agents/skills`; both refused `git push --dry-run origin HEAD:main` through the guard hook. The desktop app was tried in its local-session option (a local worktree, Code tab); its cloud-session option is the cloud result. At the time the repository had no skills, so the probe shows that the symlink survives checkout on both surfaces, not that a skill under `.agents/skills/` loads there; only the terminal probe (throwaway project) shows that. A guard refusal blocks the whole Bash call when the denied command is chained with others: run it alone.

### Claude Code subagent tiers

The Claude-only rule in [the core template](../harness/templates/CLAUDE.md)
applies to project and plugin agent definitions (issue #131). The documented
job determines the smallest tier the agent needs. Search retrieves material
from the shared index, Retrieve adds indexing of reference material, and
Process adds shell-capable computation over large inputs. Project and plugin
agents with explicit tool lists add only their tier's context-mode tools.
Definitions that inherit tools name the five excluded administrative and
diagnostic tools and every tool above their tier in `disallowedTools:`.
Record the tier and its reason in the definition. A Process grant to an agent
without `Bash` requires an explicit shell-capability decision.

Automatic indexing is independent of tier. With context-mode 2.2.4, its hook
can cut a large Read, Bash or MCP result (around 4 KiB) and store the full
result in the shared index even when the subagent lacks context-mode tools.
Short results stay in the agent's context. Search lets an agent recover the
rest of a cut result or reuse material indexed elsewhere in the session.
Repositories with the updated Claude Code binding from #137 route
`ctx_index` path reads and `ctx_execute` and `ctx_batch` inputs through
the guard described above. The tier is a tool grant. The MCP server still
runs outside Claude Code's Bash sandbox.

**Probe, 2026-12-02.** Claude Code 2.1.334 delegated to disposable project and
plugin subagents. With no context-mode installed, `tools: Read, mcp__plugin_context-mode_context-mode__ctx_search`
started both and exposed `Read`. An allowlist containing only the missing
tool returned a zero-tools refusal in both cases. The upstream marketplace
install `context-mode@context-mode` (2.2.4) exposed the same
`mcp__plugin_context-mode_context-mode__` prefix as the synced install.
With the plugin present, exact names in `disallowedTools:` removed the
listed tools from both inherited tool pools as compared with unrestricted
controls. A loopback test endpoint captured the tool schemas Claude Code sent.

Core sync ships the template in `.harness/templates/CLAUDE.md`. For a retained
root `CLAUDE.md`, incorporate the new section during the sync review so Claude
Code loads it.

## Path filters

`validate.yml` keeps one always-running core job, `Core checks` (`./dev ci`). A `changes` job lists the plugins whose files differ from the PR base, and each plugin's own job runs only when its path changed; the weekly scheduled run and manual runs check every plugin (there is no push run on `main`: `docs/protected-main.md`, 'Redundant runs'). On a PR, `Version bump` fails when a plugin's files changed and its version did not (`scripts/check-version-bump.py`). The required check, `Marketplace validation`, is an aggregate job that runs last, also after a failure, and passes only when the core checks and the filter succeeded and every other job succeeded or was skipped (session 24b, K4 and K5). See `docs/protected-main.md`. This replaces the PR check planner of the imported Python harness and the per-agent acceptance matrix, which the core does not carry.

## Spec tracking (`specs.lock`)

Report 2.7. This repository follows upstream specifications (Agent Skills, Agent Plugins, `AGENTS.md`, the marketplace formats of Claude Code and Codex, the rules and hooks pages of Codex and Antigravity). The old resolver (`spec-live`) fetched them on every run, so an upstream edit turned an unrelated PR red and left no record. `specs.lock` replaces it.

| File | Role |
|---|---|
| `tools/specs/watch.json` | The watch list: `git` sources (recorded by the commit their HEAD points to) and `pages` (recorded by the SHA-256 of the served bytes). Add or remove a source here, then run `./dev specs update`. |
| `specs.lock` | The committed record, one entry per watched source, sorted, no timestamp. |
| `tools/specs/specs.py` | `check` (offline) and `update` (online). Standard library only. |
| `.github/workflows/specs-bump.yml` | The weekly job (Mondays 06:17 UTC, or by hand): runs `update`; when the lock changed it pushes `specs-bump/<date>`, opens the PR and relies on the PR's own `pull_request` run for the required check (no write secret is stored, no dispatch). The job token (contents and pull-requests write) is held by the last step only: checkout keeps no credential (`persist-credentials: false`), `./dev setup` and `update` run without a token, and the last step refuses to push unless `git diff --name-only origin/main...HEAD` is exactly `specs.lock`, then pushes with the token as a one-command header (session 24b, K11). One bump PR at a time. A first PR by the bot waits for a maintainer's approval of that run: 'Bump PRs' in `protected-main.md`. Needs the repository setting that lets Actions create pull requests. |

- **`./dev specs check`** runs in `./dev check` and `./dev ci`, so in the pre-commit hook, in PR runs and on `main`. It validates the lock against the watch list: same names, same URLs, well-formed digests. It opens no socket (a unit test forbids it). It cannot go red because upstream moved.
- **`./dev specs update`** resolves every source and rewrites the lock if anything moved, printing what changed. It fails closed: if one source cannot be resolved, nothing is written. It reads no credential. Only the weekly job and a person run it.
- A page hash moves on any edit upstream, editorial ones included. The bump PR's diff names the source; reading the page says whether it matters. Pages that a script renders client-side hash their served shell, not their text; treat a source that never moves, or moves every week, as a defect of the watch list.
- `plugin.json` and marketplace entries are not validated against the locked schemas: the lock holds hashes, not contents. The checks of the plugins themselves stay in `scripts/validate-marketplace.py` and the path-filtered plugin jobs.

## Sync

`./dev sync <rev> <consumer-checkout> [--pr] [--keep-root <file>]…` runs in the workshop (a verb of this repository's `harness.toml`, `tools/sync/sync.py`, not part of the core). `<rev>` is a core tag (`harness-vX.Y`) or any commit-ish; it is resolved to a commit once, and every file is read from that commit, never from the working tree or the revision name again (so a tag that moves during the run cannot disagree with `VERSION`, Codex C6). `harness/core.files` lists what is core; since session 23b it names every tracked file under `harness/` except `harness/docs/` (workshop-only decision records), and nothing else reaches a consumer.

From a consumer, invoke `/dev-harness-sync [<tag>] [--keep-root <file>]…`. By default the launcher selects the newest numeric `harness-vX.Y` tag, and only when it is newer than the core of the consumer's `origin/main`: a tagged core is compared by number; an untagged one (`./dev sync <commit>`) by the workshop's history, so the tag must contain the installed commit. The default therefore never downgrades. It changes nothing when the core already contains the newest tag, and refuses when the two cannot be compared (the history cannot be fetched, or the installed commit is not in it). A tag named explicitly is installed, older or not. `/dev-status` follows the same rule (`harness-sync --newer`), and reports the core tags as unread when it cannot compare. It fetches the workshop tag into temporary storage and runs its sync on a detached worktree of the consumer’s fetched `origin/main`. The current checkout can have work in progress. For each differing root file, sync compares the new template with the previous core template committed in the consumer, including its mode. On first installation it reports that no previous template exists. A root file that is still byte for byte the previous core template holds nothing of the consumer's, so the sync replaces it with the new template without asking and says so in the report; only a file the consumer changed, or one with no previous template to compare, needs a decision. The command-line flag applies to one sync. A repository can record standing exceptions in its top-level `harness.toml`, for example `keep_root = ["CLAUDE.md"]`. Sync reports the template comparison for those files on each upgrade. If the installer reports differing root files, review them and repeat the launcher command with one `--keep-root <file>` for each customization you intend to preserve. For example, `/dev-harness-sync --keep-root CLAUDE.md` keeps consumer notes while selecting the newest tag. After a push or PR failure, inspect the reported branch before resuming.

In the consumer, on a new branch `harness-sync/<rev>` and in one commit:

| What | Rule |
|---|---|
| `.harness/` | Replaced as a whole, byte for byte and mode for mode, with `VERSION` (revision and commit) and `CHECKSUMS` (one line per file: `<mode> <sha256> <path>`, mode `644` or `755`). Never merged or edited in place, so there is nothing to resolve. |
| `dev`, bindings (`.claude/settings.json`, `.codex/hooks.json`, `.agents/hooks.json`), `CLAUDE.md` | Written when the root file is absent. Replaced by the new template when the file is byte for byte the template of the previous core, read from the consumer's committed `.harness/` (issue #126); the report names it. Any other root file that exists and differs leaves part of the core unwired (finding K22: the dispatcher for `dev`, the guard hook of that client for a binding), so the sync stops before writing anything, names each file and what would stay unwired, and exits 1, unless `--keep-root <file>` or `keep_root` names it. A named file is kept even when it equals the previous template (the report says the sync would otherwise update it). The commit and PR identify each retained customization and the wiring to verify. A kept binding file that `check-bindings` finds without the core guard entry gets the template's entry added (issue #127): appended to `hooks.PreToolUse` for Claude Code and Codex, the template's top-level key for Antigravity. For a retained file the installer compares each guard group with both committed templates. A unique previous group is replaced in place. Duplicate candidates and consumer-modified guard groups stop the sync before branch creation, with their JSON locations. The rest of what the core owns in a kept binding is declared by the core's `binding-ownership.json`, read from the selected revision (issue #334): for `.claude/settings.json`, `permissions.allow` and `sandbox.excludedCommands` are `append` keys (the template's missing entries after the repository's own) and `permissions.ask` and `permissions.deny` are `entries` keys (issue #342: the previous core's entries that the new template no longer has are removed and named in the report, the template's missing entries are added, and the repository's own stay in place; an entry equal to a core one counts as the core's; a value that is not a list of strings stops the sync before branch creation), merged only once the file passes `check-bindings` (otherwise the report says so and names the previous core's entries to remove by hand); a third mode, `replace`, makes a key the template's value and stops the sync before branch creation on any value that is neither the previous core's nor the new one (used for the generated agent identity and `GH_TELEMETRY`); `.codex/rules/github.rules` is generated whole, so a kept, differing copy is refused. A core older than the declaration (up to `harness-v1.7`) is read as owning the two `append` keys only; a revision with the policy and no declaration (untagged commits before #334) is refused. A new owned key or generated file is an entry of the declaration, not code in the sync; the guard groups stay identified by their command and judged by `check-bindings`. Consumer tests should full-match tool names against the matcher, including the three context-mode tools and a negative case for `ctx_search`. Redirected destinations and incorrect executable modes require repair before sync, including with `--keep-root`. |
| `AGENTS.md` shared block | Replaced between the `harness:shared` markers when both are present once; otherwise reported. |
| `AGENTS.md`, `.github/dependabot.yml` | The `STARTERS` mapping installs each missing file when the selected revision supplies its template. Existing starters are kept and reported. The sync also reports a kept `CLAUDE.md` missing its initial `@AGENTS.md`. |
| Skill links | Install relative links in `.agents/skills/` and any real `.claude/skills/`. Preserve and report collisions. Remove retired core links. Report the directory-link command where Claude's directory is missing. |
| Legacy guard path keys | When `.agents/hooks/agent-guard.json` holds `protected.files`, `dirs`, `names_anywhere`, `dirs_anywhere` or `names_allowed`, each item becomes a `secret_paths` rule (`path`, `path/`, `**/name`, `**/name/`, `!**/name`) in a top-level array inserted before the first table of `harness.toml`, above the comment lines directly over that table so that they stay with it (issue #128; a comment separated from the table by a blank line stays where it is), and the keys leave the JSON file, in the sync commit. The core parser must read back exactly those rules. Refused before anything is written when `harness.toml` already declares `secret_paths` or a rule is invalid (a wildcard in a directory, whitespace, `..`). The report lists the rules for review. |
| CI workflow | When no workflow runs `./dev ci`, the report points to `.harness/templates/ci.yml` and the workflow push, which needs PA's yes, that installs it. |
| `harness/check-pins.rb` | Check workflow and composite-action references. |
| `harness/check-dependabot` | Check the Actions cooldown and directory coverage for local actions. |
| `harness/check-bindings` | Verify that each client's hook invokes the guard. |
| `harness/check-shell` | Refuse here-documents and here-strings in the core's shell scripts. |
| `harness/git-prune-merged.sh` | Remove local branches, their clean worktrees and detached worktrees after verifying their commits against a merged PR or `origin/main`. |
| `harness/git-prune-abandoned.sh` | Report misplaced worktrees and preview local branch cleanup for PA's decision on each exact tip. |
| `harness/commands` | Index commands, check their metadata and list pending actions for PA. |
| `harness/skills/` | Shared commands. Each skill carries its instructions and client invocation policy. |
| `harness/skill-links` | Install or check skill discovery links. |
| `harness/harness-sync` | Select a workshop tag and open a consumer sync PR as the agent account. |
| `harness/README.md`, `harness/templates/` | Consumer operating guide, starter files and CI skeleton. |
| `harness/core.files` | Inventory read at the selected Git revision. |
| `.github/workflows/mise-bump.yml` | Seeded from the selected core on the first local sync when absent. Sync PRs report the missing template for a separate push, which needs PA's yes. |
| `harness.toml`, `mise.toml`, `mise.lock` | The consumer's; never touched, except the `secret_paths` line the legacy guard key migration above inserts in `harness.toml`. |

The sync refuses a target that is not the top of a work tree, is the workshop, has uncommitted changes, already has the branch, has a differing root file that is not the previous core template and not named by `--keep-root`, or already has this core ("nothing changed"; a failed run leaves no branch); and a `--keep-root` that names no root file of the core. Without `--pr` nothing leaves the machine; with it the branch is pushed and one PR is opened with `gh`, its body holding the report. It pushes and opens the PR with the session's `gh` login, and refuses any account but the agent account.

`./dev check` and `./dev ci` verify `.harness/CHECKSUMS` when `.harness/` exists: a changed or missing file, an executable bit that differs from the recorded mode, a symbolic link, or a file the list lacks, stops the run and names it. This detects an accident or a hand edit. It is not protection: an agent that can write `.harness/` can write `CHECKSUMS` too. The guard and review are what hold; the checksum makes drift visible. A consumer fixes drift by syncing again, never by editing `.harness/`. Tests: `tests/test_sync.py` (a disposable workshop and consumer; a one-byte change, an extra file, a symbolic link, a missing file and a changed mode are each caught; a differing root file is refused, kept with `--keep-root`, and a mistyped name refused; a root file equal to the previous template is updated, a changed one or one without a previous template refused; a kept binding gets the core entry with its own entries intact, its own `ask` and `deny` rules stay across a core that retires and adds rendered ones, an `ask` that is not a list of rules, a kept generated binding and a malformed ownership declaration are refused before anything is written, the declaration's `entries` keys and merge match the renderer's, keeps its bytes when it already has it, and is restored and reported when a merge cannot pass `check-bindings`; `secret_paths` lands above the comment that introduces the first table; no git call names the revision after it is resolved) and `tests/test_harness_sync.py` (the same through the consumer launcher).

The inventory comparison ignores extra regular `.DS_Store` files under `.harness/`. Every path listed in `CHECKSUMS` still gets its content and mode verified.

## Workaround register and harness review

`docs/workaround-register.md` lists every workaround with its reason, exit condition and probe (`tools/probes/`); `tests/test_register.py` keeps it complete. The `/dev-harness-review` skill (`.agents/skills/dev-harness-review/`) runs the probes and reads the pins, `specs.lock` and the agents' release notes twice a year, in the workshop and only proposes changes. Consumer review is deferred beyond the first tag. `.github/workflows/harness-review-due.yml` opens the issue when a review is due.

## Release the reviewed core

Use the workshop command `/dev-harness-release harness-vX.Y` after the core PR merges. The command verifies the published release before handing off to `/dev-harness-sync harness-vX.Y` in each consumer. See [the release procedure](releases.md#harness-core-releases).

### Preflight and recovery for a consumer sync

Run `./dev preflight worktree DEST BRANCH` in the consumer before creating a named worktree. The probes briefly create and remove scratch directories in the existing metadata and destination parents. In the agent sandbox the metadata probe always fails, because the sandbox keeps `.git/worktrees` read-only except for the entry of the worktree the session has entered; the core README's "Worktrees in the agent sandbox" gives the probe results and the procedure: create outside the sandbox, then enter the worktree so its git writes run sandboxed (issue #191). Use `./dev preflight setup` to check whether setup needs config writes, or `./dev preflight ci` to check locked mise access and declared endpoints. Under an optional `[check_endpoints]` table in harness.toml, a check name can declare one public HTTPS discovery URL, for example `terraform = "https://registry.terraform.io/.well-known/terraform.json"` when the consumer has a check named terraform. Offline verification uses `./dev check`. Full CI exercises declared endpoints before the corresponding check and stops on failure.

The consumer launcher prepares a named worktree, runs its offline checks before commit and full CI before publication. If checks or publication stop, use the printed Terminal command. It reopens the candidate, verifies its revision, branch and tree, and runs the outstanding gates. Git hooks still run. After a successful PR the launcher removes its clean worktree. Merged-branch pruning still requires evidence of the merge.

For the first upgrade from a launcher that deletes its temporary worktree on failure, create a named consumer worktree from origin/main and use the workshop form of /dev-harness-sync against that checkout. The same workshop route supports historical tags whose own installers predate consumer CI verification. The consumer launcher detects those installers before worktree creation. For a committed candidate, rerun the workshop sync command with `--resume <candidate-HEAD>`. Confirm the branch and clean status before resuming.

When consumer preflight stops before branch creation, the launcher keeps the detached checkout. If mise reports an untrusted config, review the named file and use the printed file-specific trust command in Terminal. Retry the printed sync command to reuse the clean checkout at the same origin/main commit. A changed checkout or base requires inspection.

## GitHub research and upstream contributions

The core ships a fixed GitHub read command and /dev-file-upstream, which prepares a post for
a repository PA does not own: `harness/upstream-draft` checks the draft and builds the link, PA
posts from it, and the agent reads the post back and links it on the tracker. A standing command
permission applies only to the reader. The caller selects a validated repository, operation, page or GraphQL
cursor. The reader uses GitHub's fixed API host and reviewed queries. It sends each
request through `gh api` with the session's own login, which it never reads or passes on
to caller-supplied commands. Trust applies to the reviewed local worktree.

Sync installs the Codex rule as a root template and adds the narrow Claude entries to
retained settings with a working guard. Cross-repository issue work and reads follow [harness ADR 0006](../harness/docs/adr/0006-cross-repository-issue-work-and-reads.md): issues in any of PA's repositories, contents only in the current checkout (guard rule).
See [the GitHub access guide](../harness/github-access.md#upstream-posts) for the draft format.
