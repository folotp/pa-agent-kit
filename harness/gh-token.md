# gh-token.sh — agent GitHub identities and PA's prompted token

Agents (Claude, Codex, Antigravity) act on GitHub as their own GitHub App, so
their PRs and comments show as `<slug>[bot]`. Their commits carry the agent
account `folotp-agent` instead (harness ADR 0007, Identity). PA's own token (the
owner token) is not held by any agent shell: it is released through a Keychain
prompt, for one command at a time. Design: harness report §2.3 item 6.

The script is part of the harness core. The examples below run from the root of
a repository that syncs the core, where it is `.harness/gh-token.sh`; in the
workshop (`pa-agent-kit`) the same script is `harness/gh-token.sh`. It moved
from `ha-config/scripts/` in session 20; until each live repository syncs the
core, its own copy stays (with the old `pa` mode).

## What each identity can do

| Identity | Rights | Lifetime | Released by |
|---|---|---|---|
| `<app>[bot]` (claude, codex, antigravity) | The [App permission baseline](#app-permission-baseline): Contents, Pull requests, Issues read and write, the listed reads, and each App's reviewed additions. No write scope beyond the three; no Workflows, no Secrets, no Actions write | One hour, one repository, revoked when the wrapped command ends | The App key in the Keychain, no prompt |
| owner (PA) | Everything PA's token carries (merge, settings, workflow files, direct push to `main`) | The one wrapped command | Keychain prompt on every read |

A bot cannot push a change to `.github/workflows/` (no Workflows permission;
GitHub rejects the push, tested 2026-11-13). Contents write still lets a bot
merge a PR or push to `main` on Free private repositories: agents must not, PA
merges, and the guard refuses both early.

Read back an App's real permissions after any change on its settings page:

```bash
.harness/gh-token.sh claude --info
.harness/gh-token.sh claude --repo OWNER/NAME --info
```

A changed permission takes effect only once PA accepts the App's pending permission
request on each installation; until then `--info` still shows the old level.

## App permission baseline

Reviewed with PA on 2026-12-08 ([#224](https://github.com/folotp/pa-agent-kit/issues/224)),
on every repository that uses the core. An App's permissions are the same on every
repository it is installed on. This section is the one place the baseline is defined:
harness ADR 0001 (D14), `issue-triage.md` and `adopt-check` refer to it. Least privilege
is the default. A scope kept beyond the common baseline names its use here, or says that
PA kept it without one.

### Common baseline (claude, codex, antigravity)

| Level | Scopes (`--info` names) |
|---|---|
| Read and write | Contents (`contents`), Pull requests (`pull_requests`), Issues (`issues`) |
| Read | Metadata (`metadata`), Actions (`actions`), Actions variables (`actions_variables`; every App since PA's change of 2026-12-12), Checks (`checks`), Commit statuses (`statuses`), Dependabot alerts (`vulnerability_alerts`), Code scanning alerts (`security_events`), Code quality (`code_quality`) |

### Additions per App

| App | Scope | Level | Reason |
|---|---|---|---|
| claude | `administration` | read | Kept by PA on 2026-12-08. Read as the bot: branch protection and ruleset details for the merge-readiness check ([#218](https://github.com/folotp/pa-agent-kit/issues/218)); the repository settings `adopt-check` reports (harness ADR 0001, D14); the settings read-back of `tools/new-repo` without the owner token |
| claude | `agent_tasks`, `agent_variables`, `artifact_metadata`, `attestations`, `codespaces`, `codespaces_lifecycle_admin`, `codespaces_metadata`, `copilot_agent_settings`, `deployments`, `discussions`, `license_compliance_alerts`, `merge_queues`, `packages`, `repository_custom_properties`, `repository_hooks`, `repository_license_policy` | read | Kept by PA on 2026-12-08, with no operation using them yet. All read; none writes |
| codex | `discussions` | read | Set by PA on 2026-12-08 (it was write, with no use on PA's repositories). PA posts upstream discussions, never the App |
| antigravity | — | — | The common baseline only |

A scope or level that is not in an App's rows is above its baseline. Workflows,
Administration write, Secrets, Variables write, Actions write, Pages and Projects are
above every App's baseline.

### Vendor Apps, outside the baseline

Two Apps that PA installed are not agent bots of the harness. `gh-token.sh` cannot read
them; their permissions are on each installation page. Their vendor sets the permissions:
PA accepts them as requested and can only change which repositories the installation
covers, or uninstall it. Read on their installation pages on 2026-12-08:

| App | Read | Read and write |
|---|---|---|
| Claude (`claude[bot]`, the Claude Code workflows) | Administration, Commit statuses, Dependabot alerts, Merge queues, Metadata | Actions, Checks, Contents, Discussions, Issues, Pull requests, Repository creation, Repository hooks, Workflows |
| ChatGPT Codex Connector (Codex reviews) | Checks, Commit statuses, Metadata | Actions, Contents, Issues, Pull requests, Workflows |

Both hold Workflows write, which no agent bot holds. `adopt-check` reports them as not
checked and does not fail on them.

## Run a command as an agent

One command per call; a push and a PR creation are two calls.

```bash
# Current repository (from the origin remote):
.harness/gh-token.sh claude -- git push origin HEAD:refs/heads/<branch>
.harness/gh-token.sh claude -- gh pr create --draft --base main --head <branch> --fill

# Another repository:
.harness/gh-token.sh claude --repo OWNER/NAME -- gh pr create -R OWNER/NAME --draft --fill

# Several steps under one token:
.harness/gh-token.sh claude -- bash -c '…'
```

Push with the explicit refspec, not `git push -u`: `-u` writes the upstream
into `.git/config`, which the agent sandbox refuses. A commit needs no wrapper:
the session environment already names the agent account as author and committer.

The wrapper mints a token for that one repository (`--repo`, default the current checkout), sets the agent account of
[`agent-identity`](agent-identity) as git author and committer (as every client's session does, harness ADR 0007), names the App's
bot in `HARNESS_BOT_LOGIN`, points git and `gh` at the token (no credential helper other
than the bot's runs for any URL, so a stored credential such as osxkeychain is
neither read nor written, a sandbox proxy's own credential included;
`git@github.com:` remotes are rewritten to HTTPS, and every Git
setting the caller passed in the environment, such as a sandbox's proxy
credential helper, is discarded so that none runs with the token; only a proxy
authentication keyword carries over as `GIT_HTTP_PROXY_AUTHMETHOD`), runs the command,
then revokes the token. The revocation is an exit trap set right after the
token is minted, so a failing command, an error of the script or Ctrl-C revoke
it too; the command's exit status is kept.

Other modes:

```bash
.harness/gh-token.sh claude --read-only -- ./dev deploy   # every permission narrowed to read: the release gate's call
.harness/gh-token.sh claude --info      # expiry, permissions and scope as JSON; the token is revoked, never printed
.harness/gh-token.sh claude --print     # prints a one-hour token on stdout, for a tool that needs it raw; not revoked
```

With no mode (`gh-token.sh claude` alone) the script prints its usage and
exits 2: printing a token is asked for by name, never a default (session 24c,
finding K24). Prefer the `--` form: the token never reaches the agent's
transcript. `--read-only` asks GitHub for every permission the installation
holds at level read; `--info --read-only` shows the result.

## Cleanup after a merge

PA merges with a squash, so the local branch never looks merged to git, and the
guard refuses `git branch -D`. Use `/dev-delete-merged-branches`: it runs

```bash
.harness/gh-token.sh claude -- .harness/git-prune-merged.sh <branch>
```

which deletes the local branch (and its worktree, when clean) only when GitHub
shows a merged PR with the same tip or verified equivalent commit changes, regardless of the PR's head branch name,
or when the tip is already in `origin/main` and no PR is open from the branch.

## Run one command as the owner

```bash
.harness/gh-token.sh owner -- gh pr merge 123 --squash
```

`/dev-run-with-owner-token` holds the recipes. macOS shows a Keychain dialog
for `github-owner-token`. PA clicks **Allow** (never **Always Allow**). A
failed value read exits 1 before the command starts. Agents ask PA before running
this form, naming the exact command and why; local Codex requests per-command escalation as described in the shared block of `AGENTS.md`. PA answers the dialog.

**Reach of owner mode.** The script exports PA's token (`GH_TOKEN` and the git
credential entries) to the command and to everything that command starts, for
as long as they run. Nothing here narrows or revokes it: it is PA's long-lived
token, so the command must be a single, named operation (`gh pr merge 123`),
never a shell (`bash -c …`) or a tool that runs other code (a build, a test
suite, `./dev`).

The mode was called `pa` until session 24h; `gh-token.sh pa -- …` is now
refused with one line naming `owner`.

## Owner token

The owner token lives in the Keychain item `github-owner-token` (account
`folotp`), created so that every read prompts (`-T ""`). For initial setup, PA runs this command once in Terminal; with no value after `-w`, `security` prompts for the
token, which never shows:

```bash
security add-generic-password -U -s github-owner-token -a folotp -T "" -w
```

**Moving from the old owner item.** PA performs the migration in a private terminal. Keep the old item and its GitHub credential available throughout verification.

1. Create a replacement credential on GitHub with the approved owner scope. Enter it at the hidden prompt of the command above. Supply the value only at that prompt.
2. Run `harness/gh-token.sh owner -- gh api user --jq .login` in the workshop. Choose **Allow** once. Verify the expected owner login. Repeat the read and verify that it prompts again. In the GitHub credential settings, compare the replacement’s repository selection and granted permissions with the approved owner prerequisite. An identity read alone verifies only the login. If either check fails, keep the old credential and repair the new item's account, access controls or scope.
3. After verification, retire the old credential on GitHub and remove the old item in Keychain Access. Keep the verified `github-owner-token` item.

## One-time setup of the App keys (PA)

Agent App keys, one Keychain item each, readable without a prompt:

```bash
security add-generic-password -U -s github-app-key -a claude -T /usr/bin/security \
  -w "$(base64 -i ~/Downloads/<app-slug>.<date>.private-key.pem)"
rm -P ~/Downloads/<app-slug>.<date>.private-key.pem
```

Client IDs are recorded in `app_client_id()` in the script (public values from
each App's settings page).

## Failure behaviour

A failed App key read triggers one metadata lookup for the same account. Owner
mode checks metadata first and requests the value only when the item is visible.
A lookup failure reports the shell exit statuses and suppresses Keychain output.
A failed metadata lookup describes what this process can see. Compare the
metadata-only Terminal command in the error before considering any item change.
If metadata succeeds but the value read fails, check access to that specific
item. For owner mode, establish whether PA saw and approved the one-time prompt.

### Local Codex on macOS

Use the per-command approval recipe in the shared block of `AGENTS.md`.
Resolve the tracked wrapper in the checkout first. Run its
`codex --read-only --info` form with escalation and verify that it reports the
intended repository with read-only permissions. Confirm access with a separate
escalated repository read, such as
`harness/gh-token.sh codex --read-only -- gh repo view --json nameWithOwner`
in the workshop. In a consumer checkout, use `.harness/gh-token.sh`.

To compare launch contexts, run this metadata-only command with the same
account in interactive Terminal, in the default Codex command sandbox and in
an escalated Codex command. Record the launch context and the exit status.
The command discards all Keychain output.

```sh
/usr/bin/security find-generic-password -s github-app-key -a codex >/dev/null 2>&1
printf 'Keychain metadata lookup exit %s\n' "$?"
```

During the issue #144 investigation, interactive Terminal found the item and
the scoped wrapper check succeeded. One local Codex session reached the
wrapper after escalation and reported exit 44 for both metadata and value
lookup. A later local Codex session using the same account reported metadata
exit 44 in the default sandbox and exit 0 after escalation. In that session,
the escalated scope check and an issue read succeeded as the repository's
Codex bot. The results establish that visibility can differ across execution
contexts. The reason for the earlier escalated failure remains unknown.

If a wrapper call in the default sandbox cannot see the item, request
escalation once for the same authorized operation. If escalation is refused
or unavailable, stop. A tool approval refusal happens before the wrapper
starts. If the escalated wrapper runs and reports a lookup failure, stop and
report both exit statuses. Give PA the checkout path and the one pending
wrapped command to run in interactive Terminal.

In Terminal, PA checks the same item's metadata with the command above. If
it succeeds, PA verifies the repository and read-only scope with
`harness/gh-token.sh codex --read-only --info` from the workshop checkout
(`.harness/gh-token.sh codex --read-only --info` in a consumer checkout).
PA then runs the supplied wrapped command from that checkout if the scope
matches and the operation is still authorized. If either Terminal check
fails, stop there and report its result. Keep the existing Keychain item in
place. Share only exit statuses and sanitized wrapper output.

GitHub API failures report the request, HTTP status and GitHub message. For
example, HTTP 404 on the repository installation lookup can indicate the App
is not installed on that repository.

## Renewal

App keys do not expire. Rotate one by generating a new key on the App page,
storing it with the same command (`-U` updates the item), then deleting the old
key on GitHub. The owner token is renewed the same way: the prompting command
of 'Owner token' with `-U` replaces the value.

## Standing GitHub research

Run the fixed reader from the checkout root with your own bot and a JSON request.

```sh
./harness/github-read codex '{"operation":"repository","repo":"vercel/next.js"}'
```

Use `./.harness/github-read` in a synced consumer. The command mints a read-only token
using the existing App key, verifies its one-repository scope, passes it over a pipe
to a fixed reader and revokes it at exit. It takes no executable, URL or GraphQL document
from the caller. Public REST starts anonymously. Authenticated public GraphQL and private
reads use an App token: for a repository owned by PA, the read-only token minted for that
repository (`{"repo":"folotp/ha-config",…}` reads it from any of PA's checkouts, private
included); for any other owner, the current checkout's grant. GitHub also applies the grant's
permission levels, and a PA repository where the App is not installed is refused at the
installation lookup. A bot key
must already have noninteractive Keychain access. No additional credential is needed.

In a trusted Codex checkout, the repository exec policy allows only the named reader
and bot prefix. In Claude Code, the corresponding Bash permission and command-specific
sandbox exclusion apply. In Antigravity, grant only the fixed reader command and its
unsandboxed counterpart through the project's /permissions. Keep the general wrapper
and any other shell command under their existing policies. Trust applies to the tracked
code in the checkout. See [Antigravity permissions](https://antigravity.google/docs/permissions/).

The reader also works inside an agent sandbox that refuses direct DNS and egress, as
Claude Code's does, so it does not depend on that exclusion taking effect. The Python
transport (`harness/lib/github_http.py`, shared with issue triage and `upstream-draft`) tunnels through
the `http://` CONNECT proxy named in `https_proxy` or `HTTPS_PROXY`, unless `no_proxy` or
`NO_PROXY` exempts the GitHub host. A `user:password` in that proxy URL is sent only to the
proxy as `Proxy-Authorization`. The GitHub credential stays inside the TLS session, which is
verified against the GitHub host. A SOCKS or `https://` proxy is refused rather than bypassed.
"GitHub could not be reached" means a network, DNS or proxy failure, not an access refusal.
The message never includes the proxy address.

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
`ProjectV2ItemStatusChangedEvent`, `AssignedEvent`, `UnassignedEvent`, `ClosedEvent`,
`ReopenedEvent` and `CrossReferencedEvent`. The query pages backward (`last:50` before the cursor),
so a caller that stops early has the newest events, never only the oldest (#277). A field event carries the field's name and the
value or option names it set, replaced (`previousValue`, `newValue`) or removed. GitHub's REST
timeline does not carry them, which is why this operation reads GraphQL. A native issue status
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

**Read budget.** One run may make 150 requests, of which 10 may be searches
(ADR 0001, engineering limits; `READS_PER_RUN` and `SEARCHES_PER_RUN` in
`harness/lib/github_read.py`). A `Reader` counts every request its transport sends, including
the retry with the App token. Each `github-read` command is a new process with a new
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
links as URLs. Repository-file operations use the default branch. The signed-out GitHub
chooser may redirect to login. Resolve its configuration, templates and community defaults
using repository reads in that case.

## Upstream posts

Only PA posts in a repository PA does not own
([ADR 0007](docs/adr/0007-github-access-identities-and-approvals.md), decision 5). The harness holds
no credential for it. `/dev-file-upstream` prepares the post, PA submits it in GitHub from a link, and
the agent reads it back and links it on the local tracker. `upstream-draft` does the checks. It only
reads GitHub, with the session's token (`GH_TOKEN`: the bot wrapper's locally, the connection's
placeholder in a Claude Code cloud session).

```sh
harness/gh-token.sh codex --read-only -- harness/upstream-draft preview DRAFT
harness/gh-token.sh codex --read-only -- harness/upstream-draft find DRAFT SHA256 [PERMALINK]
```

Use `.harness/` in a consumer. In a Claude Code cloud session, run `upstream-draft` without the wrapper.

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
Locally the wrapper's token reads one repository, so track the rehearsal of a private repository on an
issue of that same repository.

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
