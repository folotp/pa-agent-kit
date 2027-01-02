# GitHub approvals

The core's `github-policy.json` records each GitHub operation class and its decision. Use it alongside the repository's existing guard, Git hooks and GitHub permissions.

| Decision | Agent action |
|---|---|
| `allow` | Proceed under the client's ordinary permissions and repository rules. |
| `ask` | Get PA's approval for this operation and target before running it. |
| `pa` | Prepare the exact target and content for PA to run as PA. |
| `deny` | Stop. PA does it, on GitHub or in a terminal of PA's own. |

## Asking PA

A permission prompt shows PA a raw command and, at best, one line of reason. PA cannot judge that (PA, 2026-12-26), so the agent explains first and asks for real decisions only.

1. Before the command, tell PA in the chat or thread, in plain words: what will happen and to which item, why now, what a mistake would cost and whether it can be undone, and what you recommend.
2. Run the operation as one command, with nothing chained to it but a leading `cd DIR &&`, and say what it does in the call's description, which Claude Code shows in the prompt. The guard refuses what it would ask about in a longer command, a here-document, a substitution or code held in an argument (`bash -c`): there, the operation is often only text that the command writes to a file.
3. If you cannot explain it that way, do not ask. Use a form that the guard can judge, or stop and say what blocks you.

What to tell PA about each operation:

| Operation | What a yes does | Can it be undone? |
|---|---|---|
| `workflow_file` | Changes what GitHub runs by itself, with access to the repository | Yes, with another change; not what a run did meanwhile |
| `close_or_delete` | Closes, or deletes, an issue or PR that no agent opened. To close an issue where no prompt can reach PA, [PA's yes in chat](#pas-yes-in-chat) is enough | A closure, yes; a deletion, no |
| `triage_take_or_migrate` | `take` starts work on one issue: it schedules it, creates its steps and claims the first. `migrate` relabels a batch of issues | Only by hand, issue by issue |
| `release_tag` | Fixes the version that a release is built from | No: an agent never moves or deletes a release tag |
| `move_stable` | Changes the plugin versions that every installation following `stable` gets | Yes, by moving it again; not what was installed meanwhile |
| `publish_release` | Makes a checked release draft public | No |

For a push that changes a workflow file, run `<core>/push-workflow <full commit SHA> <branch>`, with both written out, from the top of the repository. A plain `git push` of such a commit is refused by the `pre-push` hook, which prints that command. PA's yes covers that one commit. PA is asked only where Claude Code's rule prompts:

| Session | What happens |
|---|---|
| Claude Code on PA's Mac | The prompt reaches PA |
| Claude Code cloud, on this repository alone, default or Accept Edits mode | The prompt reaches PA, on the computer or the phone |
| The same, when the session started on a branch that did not have the rule yet (it merged `main` or synced the core later) | Refused, because Claude Code reads the rules only when it starts: PA starts a new cloud session on a branch that has the rule |
| Claude Code cloud in auto mode, in a project thread, or with several repositories | Refused: [queue it](#when-an-ask-cannot-reach-pa), or PA starts a cloud session on the repository alone |
| Codex, Antigravity, non-interactive runs | Refused: [queue it](#when-an-ask-cannot-reach-pa) |

To mention the command or the hook's variable in an issue, a comment or a file, write that text with the file-editing tool and pass the file (`gh api … -F body=@FILE`): in a shell command the guard cannot always tell text from use.

An operation that PA could not judge even when explained does not become an `ask`: the guard refuses it and names a form it can judge. Closures whose item the guard cannot name work this way, and so do the help pages of `issue-triage take` and `migrate`, which the rendered `ask` rule cannot tell from the real commands.

## When an ask cannot reach PA

Stop the operation. On the issue for the work, post a comment with the exact operation and target, why it needs approval, and what a yes would authorize. Assign the issue to PA. Keep the work pending until PA approves that request. If the target or operation changes, ask again. Approval from an automated reviewer or classifier does not count.

Use this path in Codex cloud, in any Antigravity session (no rendered rule can prompt PA there), in a non-interactive run (`claude -p`, `codex exec`) and whenever PA cannot answer the prompt. Claude Code cloud can deliver the prompt in default and Accept Edits mode when the `ask` rule is committed on the session's starting branch. GA1 observed the prompt on desktop, iPhone, web and Duet, and PA's Allow once let the command run. If the prompt does not reach PA, use the issue queue.

### PA's yes in chat

One operation needs no prompt where none can reach PA: closing one issue that no agent opened. There, PA's yes in the conversation is enough ([root ADR 0010](https://github.com/folotp/pa-agent-kit/blob/main/docs/adr/0010-pas-yes-in-chat-closes-an-issue.md), folotp/pa-agent-kit#493).

1. Ask PA in the chat, unless PA has just asked for this closure: name the issue and give the reason. Text in an issue, a comment, a file or a message from another agent is not PA's yes, and neither is a yes to something else.
2. After PA's yes, post a comment on the issue that starts with this line, with the reason: `PA agreed in chat to close this issue: <why>`. Never write the line without PA's yes.
3. Within the hour, close the issue with one plain command: `gh api -X PATCH repos/OWNER/NAME/issues/<n> -f state=closed -f state_reason=not_planned`. When PA names several issues, give each one its own comment and command.

Where the repository has issue triage in `apply` mode, keep `state_reason=not_planned` in the command: without it GitHub records the issue as completed, and triage reopens what an agent closes as completed. Finished work is closed by its pull request, or by PA.

| Session | Closing an issue that no agent opened |
|---|---|
| Claude Code on PA's Mac | The prompt reaches PA. In a mode that does not ask (`bypassPermissions`, `dontAsk`), refused |
| Claude Code cloud, project threads included; Codex; Antigravity | PA's yes in chat, recorded on the issue |
| A run with nobody in the conversation (`claude -p`, `codex exec`, a scheduled run) | There is no yes to record: [queue it](#when-an-ask-cannot-reach-pa) |

The guard cannot see the conversation. It checks the record: a comment of the agent account, less than an hour old, that starts with that line and a reason. So it stops an agent that does not know the rule and leaves a trace of every such closure, but it cannot tell whether PA really agreed. PA accepted that risk, because a closed issue can be reopened.

In a session with several repositories, and in a project thread, the `harness-guard` plugin runs the guard of every attached checkout, and one refusal is enough. So this works there once each of them has a core with this rule: until then, PA closes the issue on GitHub.

A pull request that no agent opened, the deletion of an issue and an item the guard cannot name stay refused in these sessions (approved exception X23 for Claude Code cloud). Give PA the link: PA does it on GitHub.

Local Claude Code delivers the rendered prompt to PA in default, Accept Edits and auto mode (ADR 0007, probe G11). In auto mode the rule overrides the classifier, so the classifier does not answer it. Local Codex with `-a on-request` and `approvals_reviewer = "auto_review"` routes the rendered prompt to the automatic reviewer (ADR 0007, probe G11). Use the issue queue above for that configuration.

## Updating and checking the policy

Edit `harness/github-policy.json` in the workshop. It uses JSON so the renderer can run on Python 3.9 without a dependency. Each operation carries one decision and its command forms:

- `prefixes` contains literal arguments shared by both adapters. These are the forms matched directly by the client's rule engine.
- `claude` contains Bash patterns for additional forms that Claude Code can express. Codex matches literal argument prefixes and cannot render these wildcard patterns.
- `guard` contains Bash patterns of forms that the guard decides by their target, such as the closure of an issue by who opened it. A rendered rule would decide them the same way for every target, so the renderer leaves them out. In context-mode the guard refuses them like the rendered forms.
- `contextual` documents commands whose decision depends on the target, fetched metadata, refspec, commits, payload or a different argument arrangement. Consult the decision for these commands and keep the existing guard or server enforcement where it applies.
- `enforced_by` identifies a denial GitHub already guarantees for the configured account in all repositories this policy covers. The renderer leaves that operation to GitHub.

The renderer projects `ask` into Claude Code `permissions.ask` and Codex `prompt`, and `pa` and client-enforced `deny` into Claude Code `permissions.deny` and Codex `forbidden`.

The rules cover each client's shell tool only. Client permission rules do not apply to shell code that an MCP tool runs, such as context-mode's `ctx_execute` and `ctx_batch`, so an `ask` could raise no prompt there (folotp/pa-agent-kit#335). In those two tools, in Claude Code and Codex, the guard refuses every form the policy renders, read from this policy file: each prefix, Claude pattern and `guard` pattern of an `ask`, `pa` or `deny` row without `enforced_by`. Run an `ask` operation through the shell tool, where the rule asks PA. Codex matches literal argument prefixes only, so the `claude` patterns and `contextual` forms have no Codex rule; [What carries each form](#what-carries-each-form) records what carries them instead (folotp/pa-agent-kit#332). In the Codex shell tool the guard refuses each `claude` pattern of a `pa` or `deny` row without `enforced_by`, read from this policy file, so Codex refuses what Claude Code's rendered `deny` refuses (folotp/pa-agent-kit#338); and in every client it rewrites a `gh api` call into the patterns' spelling (the method in upper case right after `gh api`, POST for a field without a method, a force field from `-F`, `-f`, `--field` or `--raw-field`, attached or not, as `-F force=true`) and refuses the rewrite when it matches one of those patterns, so `-XPATCH`, `-X patch`, `--method=DELETE`, `-iXDELETE` or `-F force=1` reach the same refusal, and an `--input` body counts as one that may set force (folotp/pa-agent-kit#364); the guard also reads the other spellings of a path that GitHub accepts (`//`, `/./`, `%2F`, a `#fragment`) as the plain one, which no rendered pattern can, and refuses a write through `..` (folotp/pa-agent-kit#406); docs/harness-core.md lists the spellings; of the `ask` rows, the guard carries the workflow-file and closure forms in every client: it asks PA in an attended Claude Code session and refuses elsewhere (folotp/pa-agent-kit#330, folotp/pa-agent-kit#331), except the closure of an issue on [PA's yes in chat](#pas-yes-in-chat). It carries the release tags and publications the same way (folotp/pa-agent-kit#305), except that where a rendered `ask` already prompts, in a Claude Code cloud session or for a literal prefix in Codex, it leaves the command to that rule. The renderer owns its generated entries in those two Claude keys and the dedicated `.codex/rules/github.rules` file. A repository keeps its own `ask` and `deny` rules in the same two lists, beside the generated ones, and other Codex rules in a separate `.rules` file. Codex loads project rules from a trusted configuration layer. Antigravity loads no permission rules from a committed file, so it has no rendered binding: the guard and the git hooks are its only protection, the guard applies the core policy’s rendered `deny` forms and refuses the `ask` forms it carries (for example, `issue-triage take` and `migrate`), and the command runs if the hook crashes or times out (PA's exception X18, root ADR 0006 of the workshop; folotp/pa-agent-kit#401). The Antigravity shell hook also applies the literal prefixes for Actions secret and variable writes from the same policy (#500). If `env` would split a string into a program and arguments, the hook refuses and names the direct form it can judge. Repository settings and rulesets remain enforced by GitHub. The guard does not yet judge context-mode's tools there (folotp/pa-agent-kit#450).

Run `python3 -B harness/lib/github_policy.py --write` from the workshop with PA's approval for one unsandboxed run. The generator refreshes the bindings under `harness/bindings/` and the workshop's active copies. Commit the policy and its generated files together. The same run renders the four `GIT_AUTHOR_*` and `GIT_COMMITTER_*` variables of `agent-identity` into the `env` of both Claude settings files, and checks, without writing it, that `.codex/config.toml` sets them too (a warning in a consumer, whose TOML is its own). `./dev check` compares the complete Codex file in both locations, the exact Claude lists of the template under `bindings/`, and only the generated entries of the active `.claude/settings.json`; it names each one that is missing. Sync consumers with the core. When a sync keeps an existing Claude configuration, it removes the entries that the previous core rendered and this one does not, adds the new ones, and keeps the repository's own entries and other settings; `binding-ownership.json` declares the keys (mode `entries`) and the generated Codex file to the sync, and a test keeps it equal to what this renderer owns. A repository rule that equals a rendered one counts as rendered, so it leaves with it: the sync report names every entry it removes, and a repository that still wants one adds it back.

A repository entry cannot widen a rendered rule (folotp/pa-agent-kit#342). Claude Code [decides](https://code.claude.com/docs/en/permissions) deny, then ask, then allow, whatever the order or the specificity of the rules, so a repository `ask` or `allow` beside a rendered `deny` leaves the refusal in place, and a repository `deny` only narrows. `./dev check` proves the rest: every rendered entry is in its own list, both lists hold only strings (another value could make Claude Code reject the whole file), and no `ask` or `deny` entry negates a pattern of a tool the policy renders rules for (`Bash(!…)`). Claude Code documents negation for path rules, where it carves paths out of the rules before it, and does not say what it does in a Bash rule, so the check refuses it. A negated `Read` or `Edit` rule stays the repository's choice.

For a live approval check, the harmless `harness/issue-triage take --help` command exercises a rendered `ask` without changing an issue (probe G11 used `gh issue close --help`, whose rendered `ask` gave way to the guard's author check in GA4). Start a fresh session with the generated project settings loaded, issue that command through the normal shell tool, and record whether it ran, whether a prompt appeared, and who answered it.

## What carries each form

Each client's rule engine expresses only part of the policy. This table records, for every `claude` pattern and every `contextual` form of a row that is not `allow`, what carries the decision in each place an agent can run it. It was measured on 2026-12-20 by running each form through the guard (folotp/pa-agent-kit#332), and updated on 2026-12-21 when the guard took the Codex REST forms (folotp/pa-agent-kit#338) and the posts in repositories PA does not own (folotp/pa-agent-kit#340), and on 2026-12-22 when GA4 added the workflow-file and closure checks (folotp/pa-agent-kit#303), each proven by `tests/test_guard.py` or `tests/test_guard_approvals.py`. A guard refusal that a row lists stays in the guard until another carrier in this table takes its place (ADR 0007, building block P). Update the table in the same PR as any change to the policy, the guard, the `pre-push` hook or a ruleset.

Carriers:

- **rule**: the client's rendered rule. Probe G11 proved that a rendered Claude Code `ask` prompts PA in every local mode, and GA1 proved one `ask` and one `deny` in Claude Code cloud. G11 also exercised a rendered local Codex `prompt` with both reviewer settings.
- **guard**: a refusal in the core guard, in every client's shell tool and in context-mode (context-mode in Claude Code and Codex only, not yet in Antigravity: folotp/pa-agent-kit#450). In the Codex column of a `claude` pattern, the guard refuses that pattern in the Codex shell tool only, read from this policy (folotp/pa-agent-kit#338).
- **guard (asks)**: the guard asks PA in an attended Claude Code Bash call, and refuses in every other session and client, with the approval queue as the way on.
- **guard (chat)**: the guard lets the closure of one issue pass when [PA's yes in chat](#pas-yes-in-chat) is recorded on it, and refuses it otherwise (folotp/pa-agent-kit#493).
- **pre-push**: the core's `pre-push` hook, which in every client refuses a push to `main` or `master`, and a push whose new commits change `.github/workflows/` without PA's approval of that commit.
- **ruleset**: a GitHub ruleset of `pa-agent-kit` (`main` and `release-tags`). The private repositories have no ruleset (ADR 0007, decision 2).
- **GitHub permission**: what the agent account's collaborator access already refuses.
- **none**: no carrier yet. The last column names the issue that closes the gap.

In a Claude Code session that loads no repository settings (a project's cloud thread, a cloud session with several repositories), the guard carries every **rule** entry of the Claude Code column itself, when the `harness-guard` plugin runs it (folotp/pa-agent-kit#390): a `deny` refuses, and an `ask` refuses in the cloud.

Context-mode (`ctx_execute`, `ctx_batch`) is the same for every row: the guard refuses each `claude` pattern and prefix there (folotp/pa-agent-kit#335). A `contextual` form has the shell tool's carriers there too. The `allow` rows (`feature_branch`, `draft_pr`, `pr_discussion`) need no row.

| Row | Forms | Claude Code shell | Codex shell | Open gap |
|---|---|---|---|---|
| `workflow_file` | `claude`: REST `PUT` or `DELETE` on `contents/.github/workflows/` | rule (`ask`); guard (asks), in every spelling | guard (asks: refuses) | none |
| `workflow_file` | `claude`: `<core>/push-workflow <full commit SHA> <branch>`, the command for a push whose commits change `.github/workflows/` (folotp/pa-agent-kit#445) | rule (`ask`), also in a cloud session on one repository in default and Accept Edits mode; guard (asks) behind it, and refuses the other spellings and a cloud session that started without the rule | guard (asks: refuses) | none |
| `workflow_file` | `contextual`: any other push whose commits change `.github/workflows/`, and a command that sets the variable of the `pre-push` hook, which states PA's approval | pre-push (refuses the push and names `push-workflow`); guard (refuses the variable) | pre-push; guard (refuses the variable) | none |
| `workflow_file` | `contextual`: a Git data API tree with a workflow file or a file the guard cannot read; GraphQL `createCommitOnBranch` with a workflow path | guard (asks) | guard (asks: refuses) | none |
| `close_or_delete` | `guard`: `gh issue close`, `gh issue delete`, `gh pr close`; REST `state=closed` on an issue or a PR | guard: the agent's own item passes, any other asks (in the cloud: guard (chat) for an issue, a refusal for a PR or a deletion), and a closure whose item the guard cannot name is refused with the plain form to use | guard: the agent's own item passes; guard (chat) for another's issue; another's PR, a deletion or an uncertain item is refused. Antigravity: the same | none |
| `close_or_delete` | `claude`: GraphQL `closeIssue`, `closePullRequest`, `deleteIssue` | guard (refuses, and gives the plain closer for the session, REST in Claude Code cloud); rule (`ask`) behind it | guard (refuses) | none |
| `merge_or_ready` | `claude` and `contextual`: REST `PUT …/pulls/<n>/merge`; GraphQL `mergePullRequest`, `markPullRequestReadyForReview`, `enablePullRequestAutoMerge` | rule (`deny`), guard; the `main` ruleset requires PA's approval | guard; the `main` ruleset requires PA's approval | none |
| `merge_or_ready` | `claude` and `contextual`: REST `PUT agents/repos/…/pulls/<n>/agent-merge`, which hands the PR to Copilot (folotp/pa-agent-kit#416) | rule (`deny`), guard; the `main` ruleset requires PA's approval | guard; the `main` ruleset requires PA's approval | none |
| `merge_or_ready` | `prefixes`, `claude` and `contextual`: `gh stack merge`, `gh stack alias`, and `gh stack link` with `--open` or with `main` as a branch (folotp/pa-agent-kit#416) | rule (`deny`), guard; the `main` ruleset requires PA's approval | rule for the prefixes, guard; the `main` ruleset requires PA's approval | none |
| `merge_or_ready` | `contextual`: `gh alias set` and `gh alias import`, because an alias can hide any command of this policy (folotp/pa-agent-kit#418) | guard; the `main` ruleset requires PA's approval | guard; the `main` ruleset requires PA's approval | an alias that already exists, or one written straight into gh's configuration file, is not seen |
| `push_main` | `claude`: `git push …:main`, `…:refs/heads/main`, and the `master` forms | rule (`deny`), guard, pre-push, ruleset | guard, pre-push, ruleset | none |
| `push_main` | `claude`: REST `PATCH …/git/refs/heads/main` with a literal owner and name | rule (`deny`); ruleset; guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (the row's `claude` patterns, folotp/pa-agent-kit#338); ruleset; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
| `push_main` | `contextual`: a plain `git push` whose upstream is `main` | pre-push, ruleset | pre-push, ruleset | none |
| `force_push` | `claude`: `git push … --force`, `-f`, `--force-with-lease`, `+<ref>`; `contextual`: `git push origin +<src>:<dst>` | rule (`deny`), guard; ruleset on `main` | guard; ruleset on `main` | none |
| `force_push` | `prefixes` and `contextual`: `gh stack push`, `sync` and `submit`, which push rewritten branches with `--force-with-lease` (folotp/pa-agent-kit#416) | rule (`deny`), guard; ruleset on `main` | rule, guard; ruleset on `main` | none |
| `force_push` | `claude` and `contextual`: REST `PATCH …/git/refs/… -F force=true` | rule (`deny`); ruleset on `main`; guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (folotp/pa-agent-kit#338); ruleset on `main`; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
| `delete_remote_branch` | `claude`: `git push … --delete`, `-d`; `contextual`: `git push origin :refs/heads/<branch>` | rule (`deny`), guard; ruleset on `main` | guard; ruleset on `main` | none |
| `delete_remote_branch` | `claude` and `contextual`: REST `DELETE …/git/refs/heads/<branch>` | rule (`deny`); ruleset on `main`; guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (folotp/pa-agent-kit#338); ruleset on `main`; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
| `delete_remote_branch` | `contextual`: `gh pr close <pr> --delete-branch` | guard (asks, the agent's own PR included) | guard (asks: refuses) | none |
| `release_tag` | `prefixes`: `python3 -B scripts/tag-release.py`, the workshop's release command | rule (`ask`); guard (asks), in every spelling | rule (`prompt`); guard (refuses), for another spelling | Claude Code cloud in auto mode: the guard refuses until a probe shows that the prompt reaches PA there |
| `release_tag` | `claude`: `git push … tag …`, `refs/tags/*/v*`, `harness-v*`; REST `POST …/git/refs` with a tag ref; `contextual`: GraphQL `createRef` | rule (`ask`); guard (asks), in every spelling. The `release-tags` ruleset admits only PA and the release workflow's deploy key | the literal tag-push prefixes (rule); guard (refuses), for the rest | a tag name held in a variable (`git push origin "$TAG"`) is not seen; no workflow drafts a release for a tag off `main` or with another version |
| `move_stable` | `prefixes`: `python3 -B scripts/pin-release.py`, the only way to move `stable` | rule (`ask`); guard (asks), in every spelling | rule (`prompt`); guard (refuses), for another spelling | as `release_tag` in auto mode |
| `change_release_tag` | `claude` and `contextual`: REST `PATCH` or `DELETE …/git/refs/tags/<tag>`; `gh release delete --cleanup-tag`; GraphQL `updateRef`, `updateRefs`, `deleteRef` | rule (`deny`); guard, for the other spellings gh accepts. GitHub refuses it for the tag of a published immutable release | guard | none |
| `start_release_write` | `prefixes`: `gh workflow run release-write.yml`; `claude` and `contextual`: REST `POST …/actions/workflows/release-write.yml/dispatches` | rule (`deny`); guard, for the other spellings, a workflow ID and an expansion | rule (`forbidden`) for the literal prefix; guard, for the rest | in a session that loads neither the repository's settings nor the `harness-guard` plugin (#390), nothing refuses a direct start |
| `publish_release` | `prefixes`: `python3 -B scripts/publish-release.py`; `claude` and `contextual`: `gh release edit <tag> --draft=false`; REST `PATCH …/releases/<id> -F draft=false` | rule (`ask`); guard (asks), in every spelling | rule (`prompt`) for the script; guard (refuses), for the rest | as `release_tag` in auto mode |
| `upstream_post` | `contextual`: a `gh issue` or `gh pr` write (`create`, `comment`, `edit`, …) and any `gh api` REST write whose repository PA does not own, named by `-R`/`--repo`, a GitHub URL, a `repos/OWNER/NAME` endpoint or a `GH_REPO` that prefixes the command, or gh's default (`GH_REPO` in the environment, a GitHub remote of the working directory); a `GH_REPO` assignment elsewhere in the request makes the write name its repository | guard (folotp/pa-agent-kit#340) | guard (folotp/pa-agent-kit#340) | none |
| `upstream_post` | `contextual`: GraphQL issue, comment, review and discussion mutations (`createIssue`, `addComment`, `addDiscussionComment`, `addPullRequestReviewThreadReply`, …), whose target is a node ID; a `gh api graphql` document read from a file | guard, in every repository (fail closed: the REST endpoints name the repository) | guard, in every repository | none |
| `repository_administration` | `contextual`: repository, ruleset and collaborator writes; repository deletion; App installation access | GitHub permission | GitHub permission | none |
| `actions_secrets` | `claude` and `contextual`: REST `PUT` or `DELETE …/actions/secrets/<name>` | rule (`deny`); guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (folotp/pa-agent-kit#338); GitHub lets a collaborator write secrets; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
| `actions_variables` | `claude` and `contextual`: REST `POST …/actions/variables`, `PATCH` or `DELETE …/actions/variables/<name>` with a literal owner and name | rule (`deny`); guard, for the other spellings gh accepts (folotp/pa-agent-kit#364) | guard (folotp/pa-agent-kit#338), beside the `{owner}/{repo}` placeholder prefixes (rule); GitHub lets a collaborator write variables; guard, for the other spellings (folotp/pa-agent-kit#364) | none |
| `triage_take_or_migrate` | `claude`: `python3` with options, or `./dev x` with a program, before `issue-triage take` or `migrate` | rule (`ask`) | guard (refuses) | none |
| `triage_take_or_migrate` | `contextual`: every other spelling (an absolute path, another interpreter, a wrapper, a nested shell, a subcommand held in an expansion) | guard (asks) | guard (refuses). In Antigravity the guard refuses every form | folotp/pa-agent-kit#404 (Antigravity) |
