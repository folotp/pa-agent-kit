# Marketplace automation and protected main

`main` is protected by a repository ruleset named `main`, not by classic branch protection ([ADR 0001](adr/0001-protect-main-with-a-ruleset.md), bypass amended by [ADR 0002](adr/0002-admin-pull-request-bypass-on-main.md)). It requires a pull request and the `Marketplace validation` check (the aggregate job of `validate.yml`) on an up-to-date branch; force pushes and deletion are blocked; squash is the only merge method. Its only bypass actor is the repository-admin role (PA) in `pull_request` mode: no account, PA's included, can push to, force-push or delete `main`, but PA can merge a pull request whose requirements are not met by choosing the bypass in the merge box, which GitHub records on the pull request. This is how PA merges PA's own pull requests. Agents never prepare a merge that uses the bypass (`gh pr merge --admin` or equivalent). There is no automation that writes to `main`: a human merges every change, and no workflow holds a credential that can bypass the protection. Release tags have their own ruleset, `release-tags` (see below). Any client can read the rules on `main`, without Administration access: `GET repos/folotp/pa-agent-kit/rules/branches/main`. `tools/new-repo/settings.py check` reads both rulesets back against the [settings baseline](../tools/new-repo/baseline.json) with `--required-check "Marketplace validation"`.

**Review conversations.** Every review thread must be resolved before merging (`required_review_thread_resolution`, on since 2026-12-06). Read Codex's review as well as the check results; after fixing a finding, reply with the fixing commit and resolve the thread. Any protection settings change is a separate PA action, on GitHub's settings page or in PA's own terminal (`/dev-github-settings-fix-drift`).

**Code owners.** `.github/CODEOWNERS` names PA (`* @folotp`) for every path. The ruleset requires code-owner review with one approval and dismisses stale approvals on push (session 25). Agents open their PRs as the agent account `folotp-agent`, which is not a code owner, so PA approves and merges every agent PR. GitHub refuses self-approval, so a PR that PA opens has no code-owner approval; PA merges it through the pull-request bypass.

**Dependabot.** `.github/dependabot.yml` updates the SHA-pinned GitHub Actions only: monthly, one grouped PR, releases at least 7 days old (report 2.8). Its PRs pass the same required check as any other. The file has the same settings as the core template `harness/templates/dependabot.yml` (a test keeps them equal), which `./dev sync` writes into a consumer that has none; the core check `harness/check-dependabot` (run by `./dev check` and `./dev ci`) requires a `github-actions` entry with a cooldown of 7 days or more that covers every local action calling a remote one. **Pins.** Every `uses:` in `.github/workflows/` names a full 40-character commit SHA (a local `./` action or a `docker://` image digest excepted), because a tag or branch can be moved to other code; the core check `harness/check-pins.rb` (run by `./dev check` and `./dev ci`; tested by `PinnedActionsTest` in `tests/test_workflows.py`) fails on any other reference, in workflows and in local actions (`.github/actions/**/action.yml`), with the version in a trailing comment (`# v7.0.1`) for Dependabot. The repository setting 'Require actions to be pinned to a full-length commit SHA' (Settings, Actions, General; PA sets it) makes GitHub refuse such a job at run time as well.

**Code scanning.** CodeQL default setup (Settings, Code security; PA sets it, the agent account has no administration access) scans `actions`, `python` and `ruby`, weekly and on every push and pull request. Every language GitHub detects in the repository must be in that list and must have files CodeQL can extract, or the tool status page reports "CodeQL detected code written in <language> but could not process any of it" (issue #193). CodeQL's Ruby extractor selects files by extension (`.rb`, `Gemfile`, …) and ignores a `#!/usr/bin/env ruby` shebang, while GitHub's language detection reads the shebang: the core's one Ruby script is therefore `harness/check-pins.rb`, not an extensionless name. Give any new script in another language the extension of that language, and add the language to default setup in the same change.

## Component labels

When opening or triaging an issue or PR, apply the labels for the components it affects. The repository’s `.github/issue-triage.json` is the source for areas when installed. Keep existing automation labels and use native issue types and Priority. The [triage guide](../harness/issue-triage.md#52-adopt-triage-in-a-repository) covers legacy-label migration.

- Use `area: marketplace` for catalog listings, installation and shared marketplace validation, packaging and plugin release tooling.
- Use `area: harness` for the core, its client bindings and its workshop release and sync tooling. Add it to scheduled harness review issues alongside `harness-review`, which the workflow uses to find an existing review.
- Use `area: plugin/<name>` for work on a plugin. A plugin bump may update the README version table as part of the same change. Apply the marketplace label as well if the PR changes the catalog itself.
- Apply multiple component labels for cross-component work. Use the scope of the issue or diff to choose labels. Release notes may mention unrelated work from the same commit range.

When adding a plugin, create its component label and add its Issues, Pull requests and Releases links to the [component index](../README.md#browse-by-component). Record significant catalog changes in the [marketplace changelog](marketplace-changelog.md).

## Source map and contracts

| Source | Responsibility |
|---|---|
| `scripts/validate-marketplace.py` | Read-only structural check of both manifests against the plugin trees and the README table. No network. |
| `.github/workflows/validate.yml` | Runs on pull requests, weekly and by hand ([Redundant runs](#redundant-runs)). Five jobs and an aggregate. `Core checks` installs the pinned mise and tools, then runs `./dev ci` (unit tests, validator, shellcheck, actionlint: the checks listed in `harness.toml`). `Changed plugins` compares the PR with its base (`git diff`, no third-party action), and a plugin's own job (`Plugin checks (<name>)`) runs only when files under `plugins/<name>/` changed; scheduled and manual runs check every plugin. `Version bump` (PRs only) runs `scripts/check-version-bump.py`: a PR that changes files under `plugins/<name>/` without changing that plugin's version fails, naming the plugin (see below). `Marketplace validation`, the required check on `main`, is the aggregate: it `needs:` every other job, runs also when one failed (`if: always()`), and passes only when `Core checks` and `Changed plugins` succeeded and every other job succeeded or was skipped. Without `if: always()` GitHub would skip the aggregate after a failed plugin job, and the ruleset counts a skipped required check as passing. Keep its display name aligned with the required check of the `main` ruleset, and add each new job to its `needs:` (`tests/test_workflows.py` fails otherwise; the same file runs the aggregate's jq rule on failed, cancelled and skipped results of every job it waits on). To add a plugin's checks, add an output to `changes`, a job gated on it, and the job to the aggregate's `needs:`. Organon's unit suite runs through `uv` (a dependency, locked by the plugin's `uv.lock`; `astral-sh/setup-uv` pinned by SHA, Linux only). Its own `scripts/dev check` assumes the plugin is the repository root and fails inside this repository, so it is not run; making it root-independent is a plugin change (session 25 decides). projectionlab and session-telemetry have no job: they hold a manifest and skill Markdown only, no code and no tests, and `./dev ci` already validates their manifests and README rows. Give them a job when one gains code or tests. harness-guard has no job either: its one script is tested by `tests/test_guard_plugin.py` and read by shellcheck, both in `Core checks`. |
| `scripts/check-version-bump.py` | The version-bump check (session 24, K5): merging a version bump is the release and PA's installs follow `main`, so a plugin change under an old number ships unreleased content. Compares each changed plugin's version at the merge base and at the head, reading the manifest the way `release-plugins.py` does (root `plugin.json` first). A new or removed plugin passes. No escape hatch: documentation and test changes inside a plugin carry a bump too. Locally: `python3 scripts/check-version-bump.py --base origin/main`. |
| `scripts/release-plugins.py` | `--tag`: checks a pushed version tag against its commit, opens (or reuses) the draft release on it, builds the `.plugin` zip and the per-skill zips with `scripts/plugin_zip.py` and uploads them. `--base`: lists the tags a change calls for. It never creates a tag and never publishes. |
| `scripts/tag-release.py` | Creates the reviewed version tag on the exact bump commit, through the Release write workflow, after PA's yes. Use `/dev-plugin-release` for the dry run and the exact command. |
| `scripts/pin-release.py` | Moves the `stable` tag to the commit of a published immutable plugin release, through the same workflow, after PA's yes each time. Use `/dev-plugin-release <plugin> --move-stable` for the exact command. |
| `.github/workflows/release.yml` | Job `release`: runs `release-plugins.py --tag` when a `<plugin>/v<version>` tag is created on a commit of `main` (by the agent after PA's yes, or by PA). Job `preview`: by hand from `main`, lists the tags a change calls for, with no write token (see `releases.md`). |
| `tests/` | Disposable-repository tests for the release planning. They never touch real tags. `./dev ci` runs them, with `tools/new-repo/`, through `tools/workshop/run_tests.py`, which splits each module into shards run in parallel processes (contract in its docstring): a test must use its own temporary directory, never a fixed shared path. |
| `.github/workflows/claude-code-review.yml` | An LLM review when a PR is opened, reopened or marked ready; not on each later push, which Codex reviews. |
| `.github/workflows/claude.yml` | Runs Claude on an `@claude` mention in an issue or a PR conversation comment. Review comments do not trigger it. |
| `AGENTS.md`, `CLAUDE.md` | Agent policy and project rules. |

The release procedure and the `stable` pin are in [releases.md](releases.md).

### Workflow secrets and identities

`GITHUB_TOKEN` is issued by GitHub for each job and is available as
`github.token` and `secrets.GITHUB_TOKEN`. The inventory includes explicit
bindings and default tokens used by actions. GitHub also supplies runner
credentials for artifacts, caches and OIDC at run time. The current workflows read
two stored secrets: `CLAUDE_CODE_OAUTH_TOKEN`, and `RELEASE_TAGS_DEPLOY_KEY` in the
`release-tags` environment.

| Workflow | Job | Triggers that reach the job | Credentials and use |
|---|---|---|---|
| `.github/workflows/claude-code-review.yml` | `claude-review` | `pull_request` opened, ready for review or reopened | `CLAUDE_CODE_OAUTH_TOKEN` for Claude, `GITHUB_TOKEN` for checkout and the Claude action, GitHub OIDC exchanged for the Claude App token |
| `.github/workflows/claude.yml` | `claude` | `issue_comment` created or `issues` opened or assigned, with the `@claude` filter. GitHub uses the default branch for both events. | `CLAUDE_CODE_OAUTH_TOKEN` for Claude, `GITHUB_TOKEN` for checkout and the Claude action, GitHub OIDC exchanged for the Claude App token |
| `.github/workflows/harness-review-due.yml` | `open-issue` | Schedule or manual dispatch from `main` | `GITHUB_TOKEN` as `GH_TOKEN` for the issue and label |
| `.github/workflows/issue-triage.yml` | `judge` | Issue events, an owner comment, or a dispatch by the owner, the agent account or the retry, on the default branch | `GITHUB_TOKEN` for checkout and read-only triage, repository `CLAUDE_CODE_OAUTH_TOKEN` for Claude |
| `.github/workflows/issue-triage.yml` | `reconcile` | The same events after judge, plus the weekly schedule | `GITHUB_TOKEN` for checkout and the deterministic writer |
| `.github/workflows/issue-triage-retry.yml` | `retry` | Daily schedule or manual dispatch on the default branch | `GITHUB_TOKEN` for checkout, reading comments and starting `issue-triage.yml` (`actions: write`) |
| `.github/workflows/mise-bump.yml` | `prepare` | Version or security schedule, or manual dispatch from the default branch (`main`) | `GITHUB_TOKEN` for checkout, runner artifact credential for uploading the patch |
| `.github/workflows/mise-bump.yml` | `publish` | Same triggers as `prepare`, after it succeeds and finds changes | `GITHUB_TOKEN` for checkout and as `GH_TOKEN` for the bump branch and PR, runner artifact credential for downloading the patch |
| `.github/workflows/release.yml` | `preview` | Manual dispatch from `main` | Read-only `GITHUB_TOKEN` for checkout |
| `.github/workflows/release.yml` | `release` | Push of a `*/v*` tag or manual dispatch on a tag. Requires the tagged commit on `main`. | `GITHUB_TOKEN` for checkout and as `GH_TOKEN` for the draft and assets |
| `.github/workflows/release-write.yml` | `tag` | Dispatch on `main` by the tag script of `/dev-plugin-release` or `/dev-harness-release`, or by the pin script of `/dev-plugin-release <plugin> --move-stable`, after PA's yes in the client | `RELEASE_TAGS_DEPLOY_KEY`, from the `release-tags` environment, for checkout and the tag push; `GITHUB_TOKEN` as `GH_TOKEN` to read the release when it moves `stable` |
| `.github/workflows/release-write.yml` | `release` | Dispatch on `main` by the draft script of `/dev-harness-release`, without approval, or by the publish script of `/dev-plugin-release` or `/dev-harness-release`, after PA's yes in the client | `GITHUB_TOKEN` for checkout and as `GH_TOKEN` for the draft or the publication |
| `.github/workflows/specs-bump.yml` | `bump` | Schedule or manual dispatch from `main` | `GITHUB_TOKEN` for checkout and as `GH_TOKEN` for the bump branch and PR |
| `.github/workflows/validate.yml` | `validate` | `pull_request`, schedule or manual dispatch | `GITHUB_TOKEN` for checkout, tool setup and `./dev ci` |
| `.github/workflows/validate.yml` | `version-bump` | `pull_request` | `GITHUB_TOKEN` for checkout |
| `.github/workflows/validate.yml` | `changes` | `pull_request`, schedule or manual dispatch | `GITHUB_TOKEN` for checkout |
| `.github/workflows/validate.yml` | `plugin-organon` | Same triggers as `changes`, when its Organon output is true | `GITHUB_TOKEN` for checkout and available to `setup-uv` for downloads, runner cache credential for uv |
| `.github/workflows/validate.yml` | `plugin-pa-toolkit` | Same triggers as `changes`, when its pa-toolkit output is true | `GITHUB_TOKEN` for checkout |
| `.github/workflows/validate.yml` | `gate` | `pull_request`, schedule or manual dispatch, after its dependencies finish | No secret or token read |
| `harness/templates/issue-triage.yml` | `judge` | Issue events, an owner comment, or a dispatch by the owner, the agent account or the retry, on the default branch | `GITHUB_TOKEN` for checkout and read-only triage, repository `CLAUDE_CODE_OAUTH_TOKEN` for Claude |
| `harness/templates/issue-triage.yml` | `reconcile` | The same events after judge, plus the weekly schedule | `GITHUB_TOKEN` for checkout and the deterministic writer |
| `harness/templates/issue-triage-retry.yml` | `retry` | Daily schedule or manual dispatch on the default branch | `GITHUB_TOKEN` for checkout, reading comments and starting `issue-triage.yml` (`actions: write`) |
| `harness/templates/ci.yml` | `checks` | `pull_request`, push to `main` or manual dispatch | `GITHUB_TOKEN` for checkout and tool setup |
| `harness/templates/mise-bump.yml` | `prepare` | Version or security schedule, or manual dispatch from the consumer's default branch | `GITHUB_TOKEN` for checkout, runner artifact credential for uploading the patch |
| `harness/templates/mise-bump.yml` | `publish` | Same triggers as `prepare`, after it succeeds and finds changes | `GITHUB_TOKEN` for checkout and as `GH_TOKEN` for the bump branch and PR, runner artifact credential for downloading the patch |

In the workshop, `main-only` covers `claude`, `open-issue`, both mise
bump jobs, the release preview, the draft of a core release, the publication of a release and the specs bump.
The `release-tags` environment, also restricted to `main`, holds the deploy key
that creates release tags ([setup](releases.md#how-a-release-happens)). The tag
release keeps its tag ref and ancestry check. Validation and Claude PR review still run on PR
refs. The portable templates require no environment and can run in private
GitHub Free consumer repositories. The workshop's `issue-triage.yml` and
`issue-triage-retry.yml` are copies of their templates, so their jobs use no
environment either: their `if:` conditions limit them to the default branch.

The future [#268 acceptor](https://github.com/folotp/pa-agent-kit/issues/268)
will read `secrets.ISSUE_ACCEPTOR_APP_PRIVATE_KEY` in `issue-acceptor` to mint
the distinct App's installation token. Its workflow and App permissions belong
to #268. Triage's writer uses the per-run `GITHUB_TOKEN` as
`github-actions[bot]` under [harness ADR 0007, decision 11](../harness/docs/adr/0007-github-access-identities-and-approvals.md#pas-decisions-of-2026-12-14).

#### PA's environment and secret checklist

- [ ] Before merging GA8, create `main-only` under
  [Settings → Environments](https://github.com/folotp/pa-agent-kit/settings/environments).
  Set **Selected branches and tags**, add one **Branch** rule named `main` and
  leave tag rules empty. Preconfigure it before the first run because GitHub
  can [auto-create an environment without protection rules](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).
- [ ] Keep `CLAUDE_CODE_OAUTH_TOKEN` under
  [repository Actions secrets](https://github.com/folotp/pa-agent-kit/settings/secrets/actions),
  for eligible PR reviews. The `pull_request` runs from forks or initiated by
  Dependabot receive no repository Actions secrets. An eligible maintainer's
  `@claude` comment runs `claude.yml` on the base repository's default branch
  and can use the secret. [GitHub secret restrictions](https://docs.github.com/en/code-security/reference/secret-security/secret-types)
  and [issue comment events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#issue_comment)
  describe the two paths. Repository-scoped secrets remain accessible to
  eligible workflows on other branches. There are no stored secrets to move to
  `main-only`, and GitHub supplies `GITHUB_TOKEN` automatically.
- [ ] Before enabling #268's acceptor, create `issue-acceptor` with the same
  branch-only `main` rule and add `ISSUE_ACCEPTOR_APP_PRIVATE_KEY` as an
  environment secret there.

### Redundant runs

Measured over ten merged PRs in [#257](https://github.com/folotp/pa-agent-kit/issues/257): the serial unit suite was about 95 % of `./dev ci`, and the run on push to `main` repeated the PR run on the same tree (about a third of all runner minutes). Measured again on 2026-12-21 over ten later PRs, the parallel suite was bounded by single modules (`test_guard.py` on the runner, `test_sync.py` locally), so the runner now also splits each module into shards: locally (10 cores) the suite dropped from about 194 s to about 107 s. On GitHub's 4-core runner it changed nothing measurable (88 s before, 98 s with 11 more tests, in [#359](https://github.com/folotp/pa-agent-kit/pull/359)): both are CPU-bound, so what is left is the tests' own work.

"Prose-only" has one definition, the [Prose test](#the-prose-test): it decides the review tier, and it excludes every document a validator or test reads. CI does not use it: a prose-only PR runs the full suite like any other, because skipping the suite safely needs to know which documents the tests read, which was judged not worth the complexity. What runs where now, and why each run is not a repeat:

| Where | What | Why it is not a repeat |
|---|---|---|
| `git commit` (pre-commit hook) | `./dev check`, about 5 s | The only check of each commit. |
| `git push` (pre-push hook) | `./dev check` again | Covers trees no commit hook saw (a rebase, a merge, a cherry-pick); 5 s. |
| Agent, before a push | `./dev ci` (`AGENTS.md`) | The same suite as CI, run so that a red result costs no push and no review round. |
| PR run | `validate.yml`, CodeQL, `claude-review` once, Codex on each push | The required check; the only run with GitHub's runner and the online validator. |
| `main` | `validate.yml` weekly, CodeQL (default setup, not configurable by path) | The ruleset merges only an up-to-date branch whose run passed, by squash, so the merged tree is the tested one. The weekly run covers a merge through PA's bypass and drift in the runner image or the tools. |

Architecture decision records: one log per independently released component. A plugin's ADRs go in `plugins/<name>/docs/adr/`, created with its first ADR (`/dev-plugin-create` does not scaffold it); the plugin cache carries them but never loads them into a session. Scope rules and the index of every log: [adr/README.md](adr/README.md).

## Reviews

How much review a change gets, and what counts as evidence that it had it. The tiers are client-neutral: every client meets the same evidence, with its own commands ([Client bindings](#client-bindings)). The PR workflows are in the [source map](#source-map-and-contracts) and [Redundant runs](#redundant-runs). The tiers are new and unproven, and are the first candidate for the harness core ([#282](https://github.com/folotp/pa-agent-kit/issues/282), feeding [#218](https://github.com/folotp/pa-agent-kit/issues/218)).

### Tiers

Pick the highest tier any changed file falls in.

| Tier | Changes | Evidence before the PR is called ready |
|---|---|---|
| Prose | Every changed file is Markdown and none is excluded by the [Prose test](#the-prose-test) | `./dev check`; the PR review |
| Normal | Everything else | `./dev ci`; one independent review of the final diff with each finding fixed or answered; the PR review |
| Sensitive | Any path the "Harness review guidelines" or "Workshop review guidelines" in `AGENTS.md` protect | Everything for Normal, with a deeper local review, repeated after each later push that changes code, because the PR review does not run on a push |

- A cleanup pass (simplification, duplication) comes before the review, so the review sees the final code. It is optional for Prose and for manifest-only edits.
- The deepest review levels (on Claude Code, `max` and `ultra`) are billed and start many reviewers. They are PA's alone: an agent never runs them, never launches them through a script, wrapper or subagent, and never works around a refusal (the guard rule in `AGENTS.md` applies). An agent may suggest one when the change warrants it (typically Sensitive), naming the exact command; PA types it. This holds even when PA asked for a "thorough" or "deep" review: that is a request for `high`, not for `max` or `ultra`.
- A reviewer's absence or inability to run is reported as unverified in the PR text and is never silently counted as a pass. `AGENTS.md` makes an absent review unverified; whether that blocks a merge is PA's call at merge.

#### The Prose test

A change is Prose only when every changed file is Markdown and none of these applies. When unsure, the change is Normal.

1. **It steers an agent:** `AGENTS.md`, `CLAUDE.md`, any `SKILL.md`, and anything under `.agents/`, `.claude/` or a plugin's `agents/`, `commands/` or `skills/`. A wrong sentence there changes what agents do.
2. **It records a decision:** any `adr/` directory. A decision record is read as authority.
3. **A validator or test reads it:** the README plugin table, the changelogs and any document named by a path in `tests/`, `scripts/`, `tools/` or `harness/`. Check with `git diff --name-only main...HEAD > "$TMPDIR/changed" && grep -rlF -f "$TMPDIR/changed" tests scripts tools harness`; any hit means Normal.
4. **It states a command, path or setting a reader will run or copy** and the PR changes that command, path or setting. The text is then a contract, not prose.

### What reviews the PR

| Reviewer | When it runs | Notes |
|---|---|---|
| `claude-review` | Once per PR, the agent account's included (#159); triggers in the [source map](#source-map-and-contracts) | No level setting, so depth comes from the local review. |
| Codex | Each push, within the free plan's limited monthly use | The expected independent review. Once the monthly use is exhausted Codex no longer reviews, so nothing reviews a push after the first: the local reviews above carry that gap, and the PR text says "unverified by Codex". Do not add `synchronize` to `claude-review` to cover it ([Redundant runs](#redundant-runs)). |
| Greptile Base | By hand, one credit a review, 50 credits a month | Whole-codebase context. Spend credits on Sensitive changes that cross files; do not enable it on every PR (Dependabot and prose PRs would use the credits). |

### Client bindings

The commands that give the evidence above. A missing command never lowers the tier: a client that cannot meet a tier's evidence follows [ADR 0003](adr/0003-same-behavior-in-every-client-and-session-kind.md).

| Step | Claude Code | Codex | Antigravity |
|---|---|---|---|
| Cleanup before review | `/simplify` | `$dev-clean-up-diff` in the implementation session, then apply the cleanup before running the independent review | `dev-clean-up-diff` skill |
| Independent review, Normal | `/code-review medium` | Use a [fresh Codex subagent](#codex-normal-tier-review) in local and Cloud sessions. | to fill |
| Local review, Sensitive | `/code-review high` | In an authenticated local Codex session, run `codex review -c model_reasoning_effort=high '…'` with custom instructions identifying the full final diff against the PR base. Have the reviewer apply the Normal checks, then trace affected protections and failure paths through their callers, client bindings and regression tests using the review guidelines in `AGENTS.md`. Fix or answer each finding and repeat after every code-changing push. The deepest review levels remain PA’s alone. If the required reviewer is unavailable, record the review as unverified. | to fill |
| Task-shaped review | `pr-review-toolkit:silent-failure-hunter` or `pr-test-analyzer` when the diff is mostly error handling or tests | `$dev-review-focused failures` or `tests`: it passes the instructions to `codex review` or runs them in the session. Keep the required tier coverage. If the required reviewer is unavailable, record the review as unverified. | `dev-review-focused` skill |

Claude Code has built-ins for the cleanup and the task-shaped reviews; Codex and Antigravity have none. [`dev-clean-up-diff`](../.agents/skills/dev-clean-up-diff/SKILL.md) and [`dev-review-focused`](../.agents/skills/dev-review-focused/SKILL.md) (instructions in its `references/`) are a stopgap for those two clients: they hold the instructions once, and the cells above name them without restating them. Claude Code does not use them (they set `disable-model-invocation`), so they never compete with its built-ins. They change neither the tiers' evidence nor the PA-only review levels ([#296](https://github.com/folotp/pa-agent-kit/issues/296)). **Exit condition:** delete both skills, and name the client's own command in its cells, when Codex (or Antigravity) ships a built-in cleanup and a focused review that cover the same concerns. Until then they are workshop-local, like the tiers ([#282](https://github.com/folotp/pa-agent-kit/issues/282)). The [review sample](../tests/fixtures/review-sample/README.md) is one diff with a planted defect per concern; it compares Claude Code's built-ins with these skills.

#### Codex Normal-tier review

[ADR 0004](adr/0004-independent-review-with-codex-subagents.md)
uses the same binding in local and Cloud Codex sessions. After cleanup and
validation, start a fresh read-only subagent without the implementation
conversation. Give it the full PR base and final head SHAs, the location of
a clean worktree pinned to the head, and the applicable `AGENTS.md` review
guidelines. Ask it to verify the clean checkout and both SHAs, review
`git diff <pr-base-sha>...<head-sha>` from the merge base to the head, and return
actionable findings with file and line references or an explicit zero-findings
verdict.

Record both reviewed SHAs and the verdict in the PR. Fix or answer every
finding and repeat the independent review against the final diff if it
changes. Complete the GitHub PR review separately.

If delegation is unavailable, use authenticated standalone
`codex review --base <pr-base-ref>` in the clean worktree after verifying the
base ref resolves to the recorded SHA. A separate authenticated reviewer may
also run that command or Claude Code `/code-review medium` on the same pinned
diff. If no qualifying reviewer completes the review, keep the PR in draft
and report the independent review as unverified. Sensitive and specialist
reviews follow their stated coverage.

## Stacked pull requests

PRs that depend on each other use a [GitHub stack](https://docs.github.com/en/pull-requests/reference/stacked-pull-requests) (PA, 2026-12-23). An independent PR stays out of a stack, because a stack merges from the bottom up and would make it wait.

- **Create.** Open each PR on the branch of the PR below it, then link them, bottom first. This works in a Claude Code cloud session (tried on #412 and #414, 2026-12-23). It only links the PRs: their branches, bases and commits stay as they are.

  ```sh
  gh api -X POST repos/folotp/pa-agent-kit/stacks -F 'pull_requests[]=<bottom>' -F 'pull_requests[]=<next>'
  ```

- **Undo.** `gh api -X POST repos/folotp/pa-agent-kit/stacks/<stack number>/unstack`. Each PR keeps its base.
- **Merge.** PA merges, on GitHub: the bottom PR alone, or it and the PRs above it in one go. Merging a PR also merges every PR below it, so check that none of those must wait.
- **Update.** After the bottom PR merges, GitHub points the next PR at `main`. It may also rebase the rest and force-push their branches, so fetch before the next commit, and take GitHub's version of a branch that was rewritten. It did not rebase #414 after #412 was squash-merged (2026-12-26): #414 showed conflicts. When `git diff <merged PR's head> origin/main` prints nothing and the upper branch already holds that head, `git merge -s ours origin/main` settles it and leaves the branch's content as it was; otherwise merge `main` as usual. The approval carried over to the new head. An agent updates its own branch by merging, never by a rebase.
- **Not tested yet.** Which author and committer GitHub's rebase leaves on a commit. Check it on the first one (`git log --format='%an %cn'`): `pre-push` accepts commits that the remote branch already has, but every agent commit should name `folotp-agent`.

## Plugin and marketplace metadata

`scripts/validate-marketplace.py` checks both catalogs, the portable packages,
and version cells in the workshop README. It runs offline with the Python
standard library.

- **Claude catalog** requires an install ID, description, owner name and
  HTTPS profile URL, and local entries with a name, source, description,
  category and tags.
- **Codex catalog** requires an install ID and `interface.displayName`, plus
  local entries with a matching Claude source, category, and installation
  and authentication policies. A listed plugin also needs the OpenAI
  interface title, subtitle, details, developer name, category and HTTPS
  website. Set these under `extensions.com.openai.interface` in its
  portable manifest.
- **Each plugin** carries the Agent Plugins 1.0.0 schema identifier in its
  root `plugin.json`, plus the name, one authoritative version, description,
  author name and HTTPS profile URL, homepage, repository, license, and
  keywords. Its directory contains a landing README, a changelog, and the
  Claude manifest. The Claude manifest normally links to the portable one.
  The release packager writes the link target as a regular file into the
  archive. To check the individual manifests with Claude Code, validate
  copies that contain regular manifest files.
- **Public directory submissions** use `plugins[].metadata.public` on the
  Claude catalog entry. It accepts a JSON boolean and defaults to `false`.
  Setting it to `true` requires HTTPS `supportUrl` and `privacyPolicyUrl`
  in the Claude manifest, plus `supportURL` and `privacyPolicyURL` in the
  OpenAI interface for Codex-listed plugins. Use a separate Claude manifest
  for those Claude directory fields and keep the portable root free of
  Claude-only keys. GitHub visibility, client installation and MIT licensing
  are independent of the directory flag.

Use `/dev-plugin-create` to collect metadata and prepare a valid scaffold.
Add concrete environment requirements to each skill's `compatibility` field.
Give Markdown reference files over 100 lines a contents list near the top.
Preserve client-specific invocation controls.

## Bump PRs (specs.lock, mise pins)

`specs-bump.yml` opens the weekly PR with the job token, so GitHub treats `github-actions[bot]` as its author. `mise-bump.yml` does the same for the mise pins (`mise.toml`, `mise.lock`, `.mise/locks/`): a monthly PR from `mise-bump/<date>` and a weekly security PR from `mise-security/<date>`, at most one open per kind. A manual run (the workflow's `kind` input: `version` or `security`) uses the same path. For mise, preparation and the pin install use a read-only job. A separate publication job validates the artifact's paths and opens the PR. The required check is the PR's own `pull_request` run of `Marketplace validation`; nothing dispatches it by hand.

- **First PR:** the repository's approval policy ('Require approval for first-time contributors') holds that run until a maintainer clicks 'Approve and run'; the merge box says 'Some checks are waiting for approval'. Seen on the first bump PR (session 22). A `workflow_dispatch` run on the branch does not clear it: a held run counts as unfinished.
- **Later PRs:** by the wording of that setting the hold ends once the bot has a PR merged here. The first bump PR was merged on 2026-11-17; the next one shows whether that holds. If it is held again, approving stays a weekly click.
- **Who merges:** a person, as for every PR. The job never merges.

## Why the release workflow is shaped this way

- **Trigger on a pushed version tag.** The workflow builds the plugin from the tagged commit, which must already be on `main`.
- **A draft release, never a published one.** Release immutability, once enabled, makes a published release and its tag permanent, so the `.plugin` zips must be attached first. The workflow therefore attaches the zips to a draft and stops there; use `/dev-plugin-release` to prepare publication once the assets are attached.
- **`contents: write` only in the release job.** The validation workflow stays read-only.
- **The agent tags after PA's yes, the job drafts (session 25, changed by harness ADR 0007, decision 6).** The `release-tags` ruleset lets only PA and the repository's deploy key create `*/v*`, `harness-v*` and `stable` tags, and GitHub refuses the GitHub Actions App as a bypass actor on a personal repository, so the job's own token cannot tag. A tag is also a deliberate act: a merge alone releases nothing. The agent creates it with `scripts/tag-release.py`, and publishes the checked draft with `scripts/publish-release.py`. Both start the Release write workflow, which does the write (issue #398), and both are prepared by `/dev-plugin-release` or `/dev-harness-release`; each command waits for PA's yes in the client. Neither the ruleset nor the workflow can ask, so that yes rests on the client's rule and the guard. The agent moves `stable`, and no other tag, the same way with `scripts/pin-release.py` (#392). The scripts check again inside the workflow, and the release job is one more check: it refuses a tag off `main` or with a mismatched version.
- **Reruns reuse the draft.** The release script finds the existing draft in the releases list and replaces its assets.

## Maintenance and recovery

Change the script, its tests, this page and `releases.md` in one PR. For a workflow change run `./dev ci`, which includes `actionlint`. Tools come from `mise.toml`, never from the shell; see [harness-core.md](harness-core.md). An agent pushes a workflow file only after PA's yes to that push, which the pre-push hook asks for.

If a release run fails halfway, use `/dev-read-github-actions-log` to find the cause. After fixing it, PA reruns the failed job from the run's page on GitHub: the draft is reused and its assets replaced. For an incorrect tag with a draft, PA deletes the draft, then the remote tag, on GitHub. For a published immutable release, ship a new version. Do not force-push `main` or remove protection to recover.
