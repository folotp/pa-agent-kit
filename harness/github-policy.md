# GitHub approvals

The core's `github-policy.json` records each GitHub operation class and its decision. Use it alongside the repository's existing guard, Git hooks and GitHub permissions. During the transition to ADR 0007, the credential and owner procedures in `AGENTS.md` and `gh-token.md` still apply.

| Decision | Agent action |
|---|---|
| `allow` | Proceed under the client's ordinary permissions and repository rules. |
| `ask` | Get PA's approval for this operation and target before running it. |
| `pa` | Prepare the exact target and content for PA to run as PA. |
| `deny` | Stop. PA handles any required operation through the applicable owner procedure. |

## When an ask cannot reach PA

Stop the operation. On the issue for the work, post a comment with the exact operation and target, why it needs approval, and what a yes would authorize. Assign the issue to PA. Keep the work pending until PA approves that request. If the target or operation changes, ask again. Approval from an automated reviewer or classifier does not count.

Use this path in Codex cloud, in an Antigravity remote Turbo session, in a non-interactive run (`claude -p`, `codex exec`) and whenever PA cannot answer the prompt. Claude Code cloud can deliver the prompt in default and Accept Edits mode when the `ask` rule is committed on the session's starting branch. GA1 observed the prompt on desktop, iPhone, web and Duet, and PA's Allow once let the command run. If the prompt does not reach PA, use the issue queue.

Local Claude Code delivers the rendered prompt to PA in default, Accept Edits and auto mode (ADR 0007, probe G11). In auto mode the rule overrides the classifier, so the classifier does not answer it. Local Codex with `-a on-request` and `approvals_reviewer = "auto_review"` routes the rendered prompt to the automatic reviewer (ADR 0007, probe G11). Use the issue queue above for that configuration.

## Updating and checking the policy

Edit `harness/github-policy.json` in the workshop. It uses JSON so the renderer can run on Python 3.9 without a dependency. Each operation carries one decision and its command forms:

- `prefixes` contains literal arguments shared by both adapters. These are the forms matched directly by the client's rule engine.
- `claude` contains Bash patterns for additional forms that Claude Code can express. Codex matches literal argument prefixes and cannot render these wildcard patterns.
- `guard` contains Bash patterns of forms that the guard decides by their target, such as the closure of an issue by who opened it. A rendered rule would decide them the same way for every target, so the renderer leaves them out. In context-mode the guard refuses them like the rendered forms.
- `contextual` documents commands whose decision depends on the target, fetched metadata, refspec, commits, payload or a different argument arrangement. Consult the decision for these commands and keep the existing guard or server enforcement where it applies.
- `enforced_by` identifies a denial GitHub already guarantees for the configured account in all repositories this policy covers. The renderer leaves that operation to GitHub.

The renderer projects `ask` into Claude Code `permissions.ask` and Codex `prompt`, and `pa` and client-enforced `deny` into Claude Code `permissions.deny` and Codex `forbidden`. It renders every rule a second time behind the core's bot wrapper (`<core>/gh-token.sh <bot> [--repo R] -- …`) for the `claude`, `codex` and `antigravity` bots, never for the owner mode. Codex matches the wrapper only without `--repo`. Codex already escalates each wrapper command for PA's exact approval.

The rules cover each client's shell tool only. Client permission rules do not apply to shell code that an MCP tool runs, such as context-mode's `ctx_execute` and `ctx_batch`, so an `ask` could raise no prompt there (folotp/pa-agent-kit#335). In those two tools the guard refuses every form the policy renders, read from this policy file: each prefix, Claude pattern and `guard` pattern of an `ask`, `pa` or `deny` row without `enforced_by`. Run an `ask` operation through the shell tool, where the rule asks PA. Codex matches literal argument prefixes only, so the `claude` patterns and `contextual` forms have no Codex rule; [What carries each form](#what-carries-each-form) records what carries them instead (folotp/pa-agent-kit#332). In the Codex shell tool the guard refuses each `claude` pattern of a `pa` or `deny` row without `enforced_by`, read from this policy file, so Codex refuses what Claude Code's rendered `deny` refuses (folotp/pa-agent-kit#338); and in every client it rewrites a `gh api` call into the patterns' spelling (the method in upper case right after `gh api`, POST for a field without a method, a force field from `-F`, `-f`, `--field` or `--raw-field`, attached or not, as `-F force=true`) and refuses the rewrite when it matches one of those patterns, so `-XPATCH`, `-X patch`, `--method=DELETE`, `-iXDELETE` or `-F force=1` reach the same refusal, and an `--input` body counts as one that may set force (folotp/pa-agent-kit#364); docs/harness-core.md lists the spellings; of the `ask` rows, the guard carries the workflow-file and closure forms in every client: it asks PA in an attended Claude Code session and refuses elsewhere (folotp/pa-agent-kit#330, folotp/pa-agent-kit#331). The release-tag and publication patterns wait for GA6 (folotp/pa-agent-kit#305). The renderer owns those two Claude keys and the dedicated `.codex/rules/github.rules` file. Keep other Claude settings in their existing keys and other Codex rules in a separate `.rules` file. Codex loads project rules from a trusted configuration layer. Antigravity's project permission binding is pending GA5.

Run `python3 -B harness/lib/github_policy.py --write` from the workshop with PA's approval for one unsandboxed run. The generator refreshes the bindings under `harness/bindings/` and the workshop's active copies. Commit the policy and its generated files together. `./dev check` compares the two owned Claude key values and the complete Codex file in both locations. Sync consumers with the core. When a sync keeps an existing Claude configuration, it refreshes these two keys and preserves the other configuration; `binding-ownership.json` declares the keys and the generated Codex file to the sync, and a test keeps it equal to what this renderer owns. Conflicting owner-defined `ask` or `deny` lists require review before adoption.

For a live approval check, the harmless `harness/issue-triage take --help` command exercises a rendered `ask` without changing an issue (probe G11 used `gh issue close --help`, whose rendered `ask` gave way to the guard's author check in GA4). Start a fresh session with the generated project settings loaded, issue that command through the normal shell tool, and record whether it ran, whether a prompt appeared, and who answered it.

## What carries each form

Each client's rule engine expresses only part of the policy. This table records, for every `claude` pattern and every `contextual` form of a row that is not `allow`, what carries the decision in each place an agent can run it. It was measured on 2026-12-20 by running each form through the guard (folotp/pa-agent-kit#332), and updated on 2026-12-21 when the guard took the Codex REST forms (folotp/pa-agent-kit#338) and the posts in repositories PA does not own (folotp/pa-agent-kit#340), and on 2026-12-22 when GA4 added the workflow-file and closure checks (folotp/pa-agent-kit#303), each proven by `tests/test_guard.py` or `tests/test_guard_approvals.py`. A guard refusal that a row lists stays in the guard until another carrier in this table takes its place (ADR 0007, building block P). Update the table in the same PR as any change to the policy, the guard, the `pre-push` hook or a ruleset.

Carriers:

- **rule**: the client's rendered rule. Probe G11 proved that a rendered Claude Code `ask` prompts PA in every local mode, and GA1 proved one `ask` and one `deny` in Claude Code cloud. G11 also exercised a rendered local Codex `prompt` with both reviewer settings.
- **guard**: a refusal in the core guard, in every client's shell tool and in context-mode. In the Codex column of a `claude` pattern, the guard refuses that pattern in the Codex shell tool only, read from this policy (folotp/pa-agent-kit#338).
- **guard (asks)**: the guard asks PA in an attended Claude Code Bash call, and refuses in every other session and client, with the approval queue as the way on.
- **pre-push**: the core's `pre-push` hook, which in every client refuses a push to `main` or `master`, and a push whose new commits change `.github/workflows/` without PA's approval of that commit.
- **ruleset**: a GitHub ruleset of `pa-agent-kit` (`main` and `release-tags`). The private repositories have no ruleset (ADR 0007, decision 2).
- **GitHub permission**: what the agent account's collaborator access already refuses.
- **none**: no carrier yet. The last column names the issue that closes the gap.

Context-mode (`ctx_execute`, `ctx_batch`) is the same for every row: the guard refuses each `claude` pattern and prefix there (folotp/pa-agent-kit#335). A `contextual` form has the shell tool's carriers there too. The `allow` rows (`feature_branch`, `draft_pr`, `pr_discussion`) and `triage_take_or_migrate`, whose forms are all prefixes, need no row.

| Row | Forms | Claude Code shell | Codex shell | Open gap |
|---|---|---|---|---|
| `workflow_file` | `claude`: REST `PUT` or `DELETE` on `contents/.github/workflows/` | rule (`ask`); guard (asks), in every spelling | guard (asks: refuses) | none |
| `workflow_file` | `contextual`: a push whose commits change `.github/workflows/` | pre-push; guard (asks) for the variable that states PA's approval | pre-push; guard (refuses the variable) | none |
| `workflow_file` | `contextual`: a Git data API tree with a workflow file or a file the guard cannot read; GraphQL `createCommitOnBranch` with a workflow path | guard (asks) | guard (asks: refuses) | none |
| `close_or_delete` | `guard`: `gh issue close`, `gh issue delete`, `gh pr close`; REST `state=closed` on an issue or a PR | guard: the agent's own item passes, any other, or an uncertain one, asks | guard: the agent's own item passes, any other, or an uncertain one, is refused | none |
| `close_or_delete` | `claude`: GraphQL `closeIssue`, `closePullRequest`, `deleteIssue` | rule (`ask`); guard (asks) | guard (asks: refuses) | none |
| `merge_or_ready` | `claude` and `contextual`: REST `PUT …/pulls/<n>/merge`; GraphQL `mergePullRequest`, `markPullRequestReadyForReview`, `enablePullRequestAutoMerge` | rule (`deny`), guard; the `main` ruleset requires PA's approval | guard; the `main` ruleset requires PA's approval | none |
| `push_main` | `claude`: `git push …:main`, `…:refs/heads/main`, and the `master` forms | rule (`deny`), guard, pre-push, ruleset | guard, pre-push, ruleset | none |
| `push_main` | `claude`: REST `PATCH …/git/refs/heads/main` with a literal owner and name | rule (`deny`); ruleset; guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (the row's `claude` patterns, folotp/pa-agent-kit#338); ruleset; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
| `push_main` | `contextual`: a plain `git push` whose upstream is `main` | pre-push, ruleset | pre-push, ruleset | none |
| `force_push` | `claude`: `git push … --force`, `-f`, `--force-with-lease`, `+<ref>`; `contextual`: `git push origin +<src>:<dst>` | rule (`deny`), guard; ruleset on `main` | guard; ruleset on `main` | none |
| `force_push` | `claude` and `contextual`: REST `PATCH …/git/refs/… -F force=true` | rule (`deny`); ruleset on `main`; guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (folotp/pa-agent-kit#338); ruleset on `main`; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
| `delete_remote_branch` | `claude`: `git push … --delete`, `-d`; `contextual`: `git push origin :refs/heads/<branch>` | rule (`deny`), guard; ruleset on `main` | guard; ruleset on `main` | none |
| `delete_remote_branch` | `claude` and `contextual`: REST `DELETE …/git/refs/heads/<branch>` | rule (`deny`); ruleset on `main`; guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (folotp/pa-agent-kit#338); ruleset on `main`; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
| `delete_remote_branch` | `contextual`: `gh pr close <pr> --delete-branch` | guard (asks, the agent's own PR included) | guard (asks: refuses) | none |
| `release_tag` | `claude`: `git push … tag …`, `refs/tags/*/v*`, `harness-v*`; REST `POST …/git/refs` with a tag ref | rule (`ask`); the `release-tags` ruleset lets only PA create `*/v*`, `harness-v*` and `stable` | the literal tag-push prefixes (rule); otherwise the ruleset | other repositories: the tag path of ADR 0007 decision 6, chosen in GA6 (folotp/pa-agent-kit#305) |
| `publish_release` | `claude` and `contextual`: `gh release edit <tag> --draft=false`; REST `PATCH …/releases/<id> -F draft=false` | rule (`ask`) and guard (refuses until GA6) | guard | none until GA6 (folotp/pa-agent-kit#305) replaces the guard's refusal with the `ask` |
| `upstream_post` | `contextual`: a `gh issue` or `gh pr` write (`create`, `comment`, `edit`, …) and any `gh api` REST write whose repository PA does not own, named by `-R`/`--repo`, a GitHub URL, a `repos/OWNER/NAME` endpoint or a `GH_REPO` that prefixes the command, or gh's default (`GH_REPO` in the environment, a GitHub remote of the working directory); a `GH_REPO` assignment elsewhere in the request makes the write name its repository | guard (folotp/pa-agent-kit#340) | guard (folotp/pa-agent-kit#340) | none |
| `upstream_post` | `contextual`: GraphQL issue, comment, review and discussion mutations (`createIssue`, `addComment`, `addDiscussionComment`, `addPullRequestReviewThreadReply`, …), whose target is a node ID; a `gh api graphql` document read from a file | guard, in every repository (fail closed: the REST endpoints name the repository) | guard, in every repository | none |
| `repository_administration` | `contextual`: repository, ruleset and collaborator writes; repository deletion; App installation access | GitHub permission | GitHub permission | none |
| `actions_secrets` | `claude` and `contextual`: REST `PUT` or `DELETE …/actions/secrets/<name>` | rule (`deny`); guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (folotp/pa-agent-kit#338); GitHub lets a collaborator write secrets; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
| `actions_variables` | `claude` and `contextual`: REST `POST …/actions/variables`, `PATCH` or `DELETE …/actions/variables/<name>` with a literal owner and name | rule (`deny`); guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (folotp/pa-agent-kit#338), beside the `{owner}/{repo}` placeholder prefixes (rule); GitHub lets a collaborator write variables; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
