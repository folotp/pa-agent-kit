# GitHub access of an agent session

`gh` and `git` in every session act on GitHub as the agent account, `folotp-agent`, with a login the
session already has. The harness holds no credential, mints none, and never reads, prints or stores
the one it uses. Design: [ADR 0007](docs/adr/0007-github-access-identities-and-approvals.md).

The commands below run from the root of a repository that syncs the core, where the core is
`.harness/`; in the workshop (`pa-agent-kit`) it is `harness/`.

## Where the login comes from

| Session | Login | Set up by |
|---|---|---|
| Local, any client | `gh`'s own login, which `gh auth git-credential` gives to git | PA, once per Mac: `gh auth login --hostname github.com --git-protocol https`, signed in as `folotp-agent`, then `gh auth setup-git` |
| Antigravity local, sandboxed | The connected GitHub plugin supplies credentials to the trusted `gh` CLI | PA installs the Marketplace GitHub plugin and connects it as `folotp-agent` |
| Claude Code cloud | The vendor's connection. The `GH_TOKEN` in the session is a placeholder that the proxy replaces | PA connects GitHub once, as `folotp-agent` |
| Codex Cloud | The vendor's connection for git, a network secret for `gh` | PA, in the environment's settings |
| GitHub Actions | The job's token | The workflow's `permissions` |

Check it with:

```bash
gh api user --jq .login    # folotp-agent
```

`gh auth status` is not a check: in a Claude Code cloud session it calls the working placeholder
invalid.

### Antigravity sandbox and the fixed reader

Inside the Antigravity sandbox, the connected GitHub plugin gives the login to a
`gh` command that Antigravity runs itself, not to a process that a shell or a
script starts. `github-read` starts `gh api` from Python, so it has no login
there (approved exception X25,
[root ADR 0009](https://github.com/folotp/pa-agent-kit/blob/main/docs/adr/0009-antigravity-reader-exception.md)).
[Antigravity permission documentation](https://antigravity.google/docs/permissions/#plugin-permissions-and-trusted-clis)

In sandboxed Antigravity, read with a `gh api` GET request run directly, not
through a script, a shell child or a pipe into another `gh` caller. Follow each
page or cursor, as with the reader. Do not add a permission rule that runs the
reader outside the sandbox.

To check whether the exception can be retired, run these as three separate
Antigravity terminal tool calls in the same sandbox, with bypass disabled:

```sh
gh api user --jq .login
sh -c 'gh api user --jq .login'
./.harness/github-read '{"operation":"repository","repo":"folotp/pa-agent-kit"}'
```

Use `./harness/github-read` in the workshop. Record the client version, exit
status and login or error for each command. On 2026-12-30 only the first call
had a login. The exception ends when the reader passes too. Everywhere else, the
reader remains the standing research entry point.

### GitHub CLI telemetry

The shared GitHub HTTP transport always sets `GH_TELEMETRY=false`. The committed
Claude Code and Codex shell settings set it for direct `gh` calls. For a client
or cloud session that does not load those settings, set `GH_TELEMETRY=false` in
the session environment when launching the client or configuring the task, where
the client supports it. Keep Antigravity plug-in commands in the client’s
trusted CLI path. If the session cannot supply the variable there, use another
client for direct writes.

If a direct write reports a blocked network host, read the target back before
retrying. The API write may have succeeded before the CLI reported the error
([#501](https://github.com/folotp/pa-agent-kit/issues/501)).

What the agent account may do is set by its role in each repository, by the `main` and `release-tags`
rulesets, and by its token's scopes, never by the harness. The client rules and the guard
([github-policy.md](github-policy.md)) ask PA or refuse on top of that. A merge, a settings change and
everything else reserved for PA is done by PA, on GitHub or in a terminal of PA's own. No agent
session holds PA's credential.

To show that GitHub itself keeps the account from a repository's settings and rulesets, read its role:

```bash
gh api repos/OWNER/NAME --jq .permissions.admin    # false
```

Do not send a settings or ruleset write to prove it: one that went through would change the repository.
The same read serves a private repository, which has no ruleset on PA's plan. It says nothing about
Actions secrets and variables, which GitHub lets a collaborator write: there the client rules and the
guard refuse.

## What writes as the agent account

Triage's `apply` and work commands, a core sync that opens a PR and the releasers check the login
first and refuse any other account. In Actions the job's token writes instead.

## Operations

Every GitHub operation of the harness and where it is described. The decision of each one (proceed, ask
PA, leave it to PA) is in [github-policy.md](github-policy.md), and is the same in every client.

| Operation | How |
|---|---|
| Read a repository, an issue, a PR, a file, a discussion | `github-read` ([below](#standing-github-research)), or `gh api` |
| Read the log of a failed Actions run | `/dev-read-github-actions-log` |
| Create, edit, comment on, label or link an issue, in any of PA's repositories | `gh api -X POST repos/OWNER/NAME/issues -f title=… -f body=…`, then `…/issues/N/comments`, `…/issues/N/labels` |
| Triage an issue | [issue-triage.md](issue-triage.md) |
| Push a feature branch, in the current checkout's repository | `git push`. For a commit that changes a workflow file, `<core>/push-workflow <full commit SHA> <branch>`, which asks PA |
| Open or edit a draft PR, in the current checkout's repository | `gh api -X POST repos/OWNER/NAME/pulls -f title=… -f head=… -f base=main -f body=… -F draft=true` |
| Tag, draft and publish a release, move `stable` | The workshop's `/dev-plugin-release` and `/dev-harness-release` |
| Update the core in a repository | `/dev-harness-sync` |
| Post in a repository PA does not own | PA posts, from a link that `/dev-file-upstream` prepares ([below](#upstream-posts)) |
| Merge, mark a PR ready, change a setting, a secret or a ruleset | PA, on GitHub or in a terminal of PA's own |

Approved differences between sessions are recorded in
[root ADR 0003](https://github.com/folotp/pa-agent-kit/blob/main/docs/adr/0003-same-behavior-in-every-client-and-session-kind.md):

- A Claude Code cloud session has no GraphQL (X16). `gh pr` and `gh issue` use it, so call `gh api` with a
  REST path, in every client.
- A local Claude Code session cannot run `/steward` or `/ship` in a repository that uses the core (X17). In
  a cloud session, ask Claude Code to watch the PR.
- To close one of the agent's issues as not planned in Claude Code cloud, use one
  literal shell command: `gh api -X PATCH repos/OWNER/NAME/issues/<n> -f state=closed -f state_reason=not_planned`.
  For a PR, use `gh api -X PATCH repos/OWNER/NAME/pulls/<n> -f state=closed`.
  Read the result in a separate call if the command with an output filter is
  refused. To close an issue that no agent opened, get PA's yes in the chat and
  record it on the issue first
  ([PA's yes in chat](github-policy.md#pas-yes-in-chat)). For a PR of another
  author, or to delete an issue, give PA the GitHub link (X23).
- A Claude Code cloud session cannot read a user's profile or an Actions variable (X19).
- A Claude Code cloud session reaches only its attached repositories (X20). Ask PA to attach another one.
- Sandboxed Antigravity gives `github-read` no login (X25). Read with a direct `gh api` GET request
  ([above](#antigravity-sandbox-and-the-fixed-reader)).

## Failures

| Message | Cause and next step |
|---|---|
| GitHub has no credential in this session | No login. Locally, PA runs `gh auth login` as above; in a cloud session, PA connects GitHub |
| gh acts as someone, and only the agent account … | `gh` is signed in as someone else. PA switches it with `gh auth switch --user folotp-agent` |
| This operation needs GitHub's GraphQL API | A Claude Code cloud session: its proxy refuses GraphQL (root ADR 0003, X16). Use a REST operation, or a local session |
| This cloud session has no access to that repository | Attach the repository to the session |
| A Claude Code cloud session cannot read this | Its proxy refuses the API path: anything outside a repository, and most of Actions. Use a local session |
| GitHub refused the GraphQL read (`INSUFFICIENT_SCOPES`) | The query asks for a field that the token's scopes do not cover. The parentheses hold GitHub's own error types; `RATE_LIMITED` means wait. A scope is PA's decision: report the operation, do not sign in again |
| GitHub could not be reached | A network, DNS or proxy failure, never an access refusal. In a local sandbox, `gh`'s hosts must be allowed |

In a local sandbox that hides the login keyring, `gh` reports no login although the terminal has one.
Request the client's escalation once for the same command. If that is refused, stop and give PA the
command.

## App permission baseline

The harness's Apps no longer act for an agent session. Their permissions matter only where a workflow
still uses one (issue triage in Actions). Reviewed with PA on 2026-12-08
([#224](https://github.com/folotp/pa-agent-kit/issues/224)). Least privilege is the default: a scope
kept beyond the common baseline names its use here, or says that PA kept it without one.

### Common baseline (claude, codex, antigravity)

| Level | Scopes |
|---|---|
| Read and write | Contents (`contents`), Pull requests (`pull_requests`), Issues (`issues`) |
| Read | Metadata (`metadata`), Actions (`actions`), Actions variables (`actions_variables`; every App since PA's change of 2026-12-12), Checks (`checks`), Commit statuses (`statuses`), Dependabot alerts (`vulnerability_alerts`), Code scanning alerts (`security_events`), Code quality (`code_quality`) |

### Additions per App

| App | Scope | Level | Reason |
|---|---|---|---|
| claude | `administration` | read | Kept by PA on 2026-12-08. Branch protection and ruleset details for the merge-readiness check ([#218](https://github.com/folotp/pa-agent-kit/issues/218)); the repository settings `adopt-check` reports (harness ADR 0001, D14) |
| claude | `agent_tasks`, `agent_variables`, `artifact_metadata`, `attestations`, `codespaces`, `codespaces_lifecycle_admin`, `codespaces_metadata`, `copilot_agent_settings`, `deployments`, `discussions`, `license_compliance_alerts`, `merge_queues`, `packages`, `repository_custom_properties`, `repository_hooks`, `repository_license_policy` | read | Kept by PA on 2026-12-08, with no operation using them yet. All read; none writes |
| codex | `discussions` | read | Set by PA on 2026-12-08 (it was write, with no use on PA's repositories). PA posts upstream discussions, never the App |
| antigravity | — | — | The common baseline only |

A scope or level that is not in an App's rows is above its baseline. Workflows,
Administration write, Secrets, Variables write, Actions write, Pages and Projects are
above every App's baseline.

### Vendor Apps, outside the baseline

Two Apps that PA installed are not Apps of the harness. Their permissions are on each
installation page. Their vendor sets the permissions:
PA accepts them as requested and can only change which repositories the installation
covers, or uninstall it. Read on their installation pages on 2026-12-08:

| App | Read | Read and write |
|---|---|---|
| Claude (`claude[bot]`, the Claude Code workflows) | Administration, Commit statuses, Dependabot alerts, Merge queues, Metadata | Actions, Checks, Contents, Discussions, Issues, Pull requests, Repository creation, Repository hooks, Workflows |
| ChatGPT Codex Connector (Codex reviews) | Checks, Commit statuses, Metadata | Actions, Contents, Issues, Pull requests, Workflows |

Both hold Workflows write, which no App of the harness holds. `adopt-check` reports them as not
checked and does not fail on them.

## Standing GitHub research

Run the fixed reader from the checkout root with a JSON request.

```sh
./harness/github-read '{"operation":"repository","repo":"vercel/next.js"}'
```

Use `./.harness/github-read` in a synced consumer. The command takes no executable, URL or GraphQL
document from the caller: it chooses among fixed requests and sends each through `gh api`, with the
session's login. A session with no login can read nothing, public repositories included; only the
signed-out pages of github.com (`issue-chooser`, `discussion-chooser`) are fetched without one.

GitHub decides what the login sees. Locally that is every repository of the agent account and every
public one. A Claude Code cloud session sees only its attached repositories and has no GraphQL, so
`issue-timeline`, `issue-editor`, `issue-comment-editors`, `issue-development`, `issue-fields`,
`planning-statuses` and the discussion reads refuse there, by name. Its proxy also refuses the paths of `user`
and `repo-variable` (root ADR 0003, X19).

An answer that comes from another repository than the one asked is refused as a redirect: a renamed
repository or a transferred issue is reported, never followed silently.

In a trusted Codex checkout, the repository exec policy allows only the named reader. In Claude Code,
the corresponding Bash permission and command-specific sandbox exclusion apply. In Antigravity, grant
only the fixed reader command and its unsandboxed counterpart through the project's /permissions.
Trust applies to the tracked code in the checkout. See
[Antigravity permissions](https://antigravity.google/docs/permissions/).

`gh` finds a sandbox's proxy itself. For the signed-out pages, the Python transport
(`harness/lib/github_http.py`) tunnels through the `http://` CONNECT proxy named in `https_proxy` or
`HTTPS_PROXY`, unless `no_proxy` or `NO_PROXY` exempts the host, and refuses a SOCKS or `https://` proxy
rather than bypassing it. No message includes the proxy address.

On success, the reader prints one JSON object with two top-level keys, `items` and
`next`. The operation determines the shape of `items`.

- Single-object reads such as `issue`, `pull`, `repository` and `discussion` put
  the object directly in `items`. For an issue title, read `.items.title`.
- List reads such as `issues` and `issue-comments`, and the `search-discussions`
  operation, put an array in `items`. For the first issue title on a page, read
  `.items[0].title`.
- `search-issues` preserves GitHub's REST search object in `items`. Its matches
  are in `.items.items`.
- `pull-diff` puts the diff text in `items`. The `file` operation returns an
  object for a file and an array for a directory.

An abbreviated `issue` response looks like this.

```json
{"items":{"number":42,"title":"Document reader output"},"next":null}
```

An abbreviated first page from `issues` looks like this.

```json
{"items":[{"number":42,"title":"Document reader output"}],"next":2}
```

When `next` has a value, repeat the request with that value as `page` for REST
(an integer) or `cursor` for GraphQL (a string). A `null` value means there is no
next page, including for operations that do not paginate.

The signed-out choosers, `issue-chooser` and `discussion-chooser`, may redirect to login, and the reader
refuses a redirect. In that case follow steps 3 and 4 of
[`/dev-file-upstream`](skills/dev-file-upstream/SKILL.md), which read the repository instead. Step 4
needs `categories`, a GraphQL read that a Claude Code cloud session does not have.

### Issue triage reads

Issue triage ([ADR 0001](docs/adr/0001-issue-triage-and-state-machine.md), D11) reads
through ten more operations. Each takes the issue `number` where the table names one, and
nothing else widens the grant: each read sees the one repository the request names. `user` reads one public
profile, outside any repository, so that triage trusts a machine identity by its numeric ID (D8).

| Operation | Arguments | `items` |
|---|---|---|
| `labels` | `page` | GitHub's REST label objects: `name`, `description`, `color`, `archived_at` |
| `issue-timeline` | `number`, `cursor` | Events, newest first, 50 a page, read from the end of the timeline: `next` is the cursor of the page of older events. Each has `__typename`, `createdAt`, `actor.login` and the event's own fields (below). A bot's `actor.login` and `assignee.login` carry the `[bot]` suffix as REST spells it, which GraphQL omits (#290) |
| `issue-relationships` | `number` | `parent`, `sub_issues`, `blocked_by`, `blocking`, `relates_to`, `truncated`, and the issue's `number` and `state` |
| `issue-editor` | `number` | Who last edited the issue body: `number`, `lastEditedAt` and `editor` (`__typename`, `login`, numeric `databaseId`), both null for a body never edited. REST carries no editor; triage uses it so an outsider's edit does not keep the author's trust (ADR 0001, D8) |
| `issue-comment-editors` | `number`, `cursor` | The comment's ID, body, author and timestamps with the editor pair, 100 a page, oldest first; `next` is the cursor of the next page |
| `issue-development` | `number` | An issue: `linked_branches` (`name`, `oid`, `committed_at`: the tip's commit time) and `pull_requests` that close it. A pull request: `merged`, `draft`, `head` and `closing_issues` |
| `issue-fields` | optional `number` | `definitions` (name, `dataType`, `visibility`, `options` of a select field) and, with a number, `values` (`field`, `type`, `value`) |
| `repo-variable` | `name` | One Actions variable, for the `TRIAGE_AUTONOMY` pause: GitHub's `name`, `value` and dates. A variable that is not set is `{"name", "value": null, "set": false}`, proven by a listing that succeeds; one the reader cannot read is a refusal, never "not set" (ADR 0001, D15) |
| `planning-statuses` | optional `number` | `definitions` (`id`, `name`, `category`) and, with a number, that issue's `status` |
| `user` | `login` | GitHub's public profile of one account, such as `owner-claude[bot]`: `login`, numeric `id` and `type` (`User` or `Bot`). A login is letters, digits and single hyphens, with an optional `[bot]` |

**Timeline events.** The query asks only for these kinds: `LabeledEvent`,
`UnlabeledEvent`, `IssueTypeAddedEvent`, `IssueTypeChangedEvent`, `IssueTypeRemovedEvent`,
`IssueFieldAddedEvent`, `IssueFieldChangedEvent`, `IssueFieldRemovedEvent`,
`AssignedEvent`, `UnassignedEvent`, `ClosedEvent`, `ReopenedEvent` and
`CrossReferencedEvent`. The query pages backward (`last:50` before the cursor),
so a caller that stops early has the newest events, never only the oldest (#277). A field event carries the field's name and the
value or option names it set, replaced (`previousValue`, `newValue`) or removed. GitHub's REST
timeline does not carry them, which is why this operation reads GraphQL. The query leaves out
`ProjectV2ItemStatusChangedEvent`, a move on a Projects board: GitHub's Projects data needs the `read:project`
scope, which the agent account's token does not have ([ADR 0007](docs/adr/0007-github-access-identities-and-approvals.md),
decision 9), and one field without its scope refuses the whole query (#459). A native issue status
has no timeline event in the GraphQL schema (checked 2026-12-12): read the value with
`planning-statuses` and compare it between reads. `relates_to` edges have no GraphQL event
either.

**Relationship targets.** Every target is `{"ref": "owner/repo#number", "state": "OPEN",
"readable": true}`, including a target in another repository that the reader can see. A target
the grant cannot read is never dropped and never an error: it is
`{"ref": null, "state": null, "readable": false}`. The reader finds it two ways: GitHub returns
a null node (with a `NOT_FOUND` or `FORBIDDEN` error beside the readable data, which this
operation, `issue-development` and `issue-timeline` tolerate), or the relationship's own total counts more targets
than the list returns. `parent` is `null` when the issue has none, and the unreadable entry when GitHub hid it. A
`CrossReferencedEvent` whose `source` is hidden keeps its place in the timeline, with that
entry as its `source`. A list longer than 100 names
itself in `truncated`, and the shortfall is then not padded with unreadable entries. Reading a
cross-repository target is not widened here; [#267](https://github.com/folotp/pa-agent-kit/issues/267)
owns that.

**Planning statuses are a preview API.** The reader sends no preview header: the query was
accepted with the ordinary GraphQL call on 2026-12-12. A status definition is `{"id", "name",
"category": {"key", "name", "state", "stateReason"}}`. The category's `state`
(`OPEN` or `CLOSED`) and `stateReason` say whether choosing that status closes the issue.

**Claims.** A claim is the issue's linked branch (D6): read it from `linked_branches` of
`issue-development`.

**Read budget.** One run may make 250 requests, of which 10 may be searches
(ADR 0001, engineering limits; `READS_PER_RUN` and `SEARCHES_PER_RUN` in
`harness/lib/github_read.py`). A `Reader` counts every request its transport sends. Each `github-read` command is a new process with a new
`Reader`, so the command line does not carry a count from one call to the next: the budget
binds a caller that holds one `Reader` across its run (the evidence step of R2 and the
Actions jobs). A session that makes its own calls keeps its own count. A request past the budget is refused
before it is sent, with "The read budget of this run is spent", and the caller reports its
evidence as incomplete.

**Not built.**

- `pr-readiness` (#218), `collaborator-permission` (the issue's `author_association` is
  enough), `issue-suggestions` (W1 is retired) and `repo-settings` (the `repository`
  operation covers it).

GitHub can cap search results and omit inaccessible objects.
For duplicates, narrow searches by state, author or dates. The client never follows response
links as URLs. Repository-file operations use the default branch.

## Upstream posts

Only PA posts in a repository PA does not own
([ADR 0007](docs/adr/0007-github-access-identities-and-approvals.md), decision 5). The harness holds
no credential for it. `/dev-file-upstream` prepares the post, PA submits it in GitHub from a link, and
the agent reads it back and links it on the local tracker. `upstream-draft` does the checks. It only
reads GitHub, with the session's login.

```sh
harness/upstream-draft preview DRAFT
harness/upstream-draft find DRAFT SHA256 [PERMALINK]
```

Use `.harness/` in a consumer.

### Draft

A private regular file, such as one in a directory from `mktemp -d`. JSON is strict UTF-8 with unique
keys. SHA-256 is computed over the complete file bytes, so `find` refuses a draft that changed after
its preview.

All drafts contain `action`, `repo` (canonical `OWNER/NAME`), `body`, and `tracking` (an object with the
`repo` and `number` of an issue in one of PA's repositories). Add only the applicable fields:

| action | Additional fields | What the link does |
| --- | --- | --- |
| `issue` | `title`, optional `form` | Opens the new-issue form with the title and body filled |
| `issue-comment` | `number` | Opens the issue; PA pastes the body |
| `discussion` | `title`, `category` (its slug) | Opens the category's form; PA pastes the title and body |
| `discussion-comment` | `number` | Opens the discussion; PA pastes the body |
| `discussion-reply` | `number`, `parent_url` (the top-level comment's permalink) | Opens the parent comment; PA pastes the body |

`form` names an issue template: `{"template": "bug.yml", "fields": {"version": "1.2"}}`. `fields` maps a
YAML form's field ids to text and is optional. A Markdown template takes the draft's body.

`"rehearsal": true` points a draft at one of PA's own repositories, private included, to try the flow.
Without it, a destination in PA's namespace is refused.

### What preview returns

| Key | Meaning |
| --- | --- |
| `sha256` | The digest to pass to `find` |
| `verified` | `false` when this session cannot read the destination (`limitation` says so): a Claude Code cloud session reads only its attached repositories, and no discussion. PA then checks the destination on its page |
| `already_posted` | PA's posts that already carry this exact text |
| `post_url`, `link_fills`, `paste` | The link, the fields it fills, and the fields PA pastes. A link longer than 6,000 bytes leaves the text to paste |
| `backlink_on` | The tracking issue |

It refuses a draft with a home path, an email address, an internal host name or a private address, and a
destination that is private, renamed, archived, locked or without the needed feature.

### What find returns

The post's `url`; `matches_draft`, which ignores line endings and surrounding blanks; `read_back`, which is
`false` when the session cannot read the destination and only PA's permalink names the post; the
`backlink` text; and `backlink_posted`, read from the tracking issue's comments. It looks at the 150
newest issues or discussions, or at every comment of the target. With no match or several, it asks for
PA's permalink. An organization's discussion (`https://github.com/orgs/OWNER/discussions/…`) is accepted
for a repository of that owner.

Nothing is stored locally. If posting the backlink fails or its answer is lost, run `find` again: it says
whether the tracker already has the link.
