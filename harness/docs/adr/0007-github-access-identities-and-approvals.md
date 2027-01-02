# 0007 — GitHub access, identities and approvals in every client and session kind

- **Status:** Accepted
- **Date:** 2026-12-14
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record (design session for
  [#298](https://github.com/folotp/pa-agent-kit/issues/298))
- **Amends, once accepted:** see [Effects on existing records](#effects-on-existing-records)

This record proposes a design for PA's decision. It changes no code, skill,
setting or test. It recommends [Option D](#option-d-one-agent-account), which PA
chose on 2026-12-14 and the [probes](#probe-results) confirmed.

Beyond the template's sections, it carries the dated facts the options rest on,
the probe results that confirm them, PA's decisions, and an
implementation outline, as #298 asked. The facts are a snapshot: correcting one
later is a clarification of this record, not a new decision.

## Context and problem statement

Every GitHub operation of the harness depends on PA's Mac:

- The agents' App keys and the owner token live in the macOS Keychain
  (`harness/gh-token.sh`, [`harness/gh-token.md`](../../github-access.md), now `github-access.md`,
  `harness/lib/github_credentials.py`). `github-read`, the bot wrapper, the owner
  flow and the skills built on them cannot run in a cloud session, and cloud
  sessions run while the Mac is off. These are rows X1 and X2 of root
  [ADR 0003](../../../docs/adr/0003-same-behavior-in-every-client-and-session-kind.md).
- The harness keeps `gh` logged out by design, so the clients' built-in GitHub
  features fail even locally: Claude Code's `/steward` stops with "gh isn't
  signed in" (#254), and the native GitHub flows of Codex and Antigravity are
  outside the design.
- Each owner operation needs a Keychain prompt on the Mac, and PA types or pastes
  something for each (#223).

## Decision drivers

PA's priorities from #298 (2026-12-14), in order, settle trade-offs:

1. **Full GitHub access** from local and cloud sessions in Claude Code, Codex and
   Antigravity.
2. **Simplicity and low cognitive load** for PA, to use and to maintain.
3. **Native features** of the clients and of GitHub, as far as possible.
4. **Security.**
5. **Own identities everywhere** rather than the vendors' GitHub Apps; desirable,
   but it yields to 1 to 3.

The session brief listed four of these, without "native features"; this record
scores all five in #298's order.

Requirements of #298:

- Plain `gh` and the vendors' GitHub integrations work (#254).
- Which operations need PA's approval is configuration in one place, applied
  through each client's own permission system; the harness adds only what a
  client cannot express.
- Owner operations work in local and cloud sessions.
- Credentials may cover all of PA's repositories and live longer than an hour
  when approvals and rulesets protect the risky operations.
- A hosted piece only with near-zero upkeep.
- The design keeps the paths of #264 (asynchronous approvals) and #268 (autonomous
  work) open.

Kept from the existing rules: a person merges (until #268's merge policy); a
refusal is final; a session never prints, logs or stores a token; an approval is
PA's own, not a classifier's ([0005](0005-chat-approval-before-an-unsandboxed-handoff.md));
private content never goes into a public repository.

Out of scope: parity of restrictions and checks, which #262 tracks.

## Facts this design rests on

From vendor and GitHub documentation read on 2026-12-14 ([Links](#links)).
**Unverified** marks what neither the documentation nor the
[probes](#probe-results) established.

### Claude Code

- **Local.** GitHub access is whatever the Mac holds: today the Keychain App keys
  and no `gh` login. Permission modes `default`, `acceptEdits`, `plan`, `auto`,
  `dontAsk`, `bypassPermissions`; in auto mode "a second model, the classifier,
  reviews actions instead of you". Rules `allow`, `ask`, `deny` in user, project,
  local and managed settings, evaluated deny, then ask, then allow. `PreToolUse`
  hooks return `allow`, `deny`, `ask` or `defer`; a `PermissionRequest` hook can
  answer a prompt; a `SessionStart` hook can set variables for later Bash calls
  through `CLAUDE_ENV_FILE`. `permissions.denyInsteadOfPrompting` denies instead
  of waiting where nobody answers [S2]. Remote Control forwards permission prompts
  to claude.ai and the Claude mobile app, keeps them "open until you answer them"
  and can push a notification; the Mac must be on [S3].
- **Cloud.** All GitHub traffic goes through Anthropic's GitHub proxy: "your
  GitHub credentials stay encrypted on Anthropic's servers and never enter a
  session's VM". The account connected is the one of the Claude GitHub App or of
  `/web-setup`, which sends the local `gh` token to the claude.ai account [S1].
  - **The proxy rejects every GraphQL request with 403, "regardless of the
    credentials you supply"**: `gh pr` and `gh issue` fail, and GraphQL-only APIs
    such as Projects v2 are unreachable.
  - It rejects tag pushes and branch deletions and does not limit which branch a
    push updates.
  - `gh` is pre-installed and reads the placeholder `proxy-injected`, which the
    proxy replaces. A `GH_TOKEN` set in the environment "passes through to the
    container unchanged", readable by the agent and by anyone using the
    environment.
  - Network secrets are attached outside the VM, but never to GitHub, which the
    proxy authenticates instead.
  - Review-thread replies are "posted using your GitHub account" (probe G1 for
    commits, PRs and attached repositories).
  - The session reads the repository's committed `.claude/settings.json` (hooks,
    `deny`, `ask`; `allow` needs workspace trust, which a cloud session lacks) and
    server-managed settings, not `~/.claude/settings.json`.
  - From the web and mobile apps PA steers the session and picks its mode.
    Whether its permission prompts can be answered there: **unverified** (#264
    records PA's report that it works).

### Codex

- **Local.** GitHub access is whatever the Mac holds (Keychain reads need
  escalation, #144). `approval_policy` is `on-request`, `never` or a granular
  table; `untrusted` is no longer supported. `approvals_reviewer = "auto_review"`
  sends eligible requests to a reviewer agent first. Exec-policy rules are
  `prefix_rule(…, decision = "allow" | "prompt" | "forbidden")`, most restrictive
  wins, loaded from a trusted project's `.codex/rules/`; the docs call them
  "experimental". Approving a local request from a phone: **unverified** [S4]
  (probe G5 for the sandbox's network).
- **Cloud.** "Connect GitHub if prompted"; reviews post as
  `chatgpt-codex-connector` (probe G3 for identities and the task view's buttons).
  Environment variables are visible to the task. A network secret gives programs
  "a placeholder; the proxy substitutes the real value for allowed destinations"
  (HTTPS, port 443, during setup and tasks). Agent-phase internet access is off by
  default or limited to allowed domains, optionally to GET, HEAD and OPTIONS. A
  cloud task has no interactive approvals [S4].

### Antigravity

- **Local** (App, IDE extensions, `agy`). GitHub credentials: **unverified** (not
  stated). Presets Request Review, Auto, Turbo; rules `action(target)`, where deny
  wins over ask and ask over allow, unlisted actions Ask, with Project, Shared and
  Global scopes in `/permissions`. Workspace hooks in `.agents/hooks.json`; user
  and workspace `PreToolUse` hooks "fail open on execution errors". Remote Control,
  a browser dashboard installable on a phone, sends "push notifications when
  agents complete tasks or request input"; the host must stay on [S5].
- **Remote agents** (a Google-managed cloud, rolling out since App 2.29.0 of
  2026-11-03, for Google AI Pro and Ultra personal accounts). "Authorize GitHub with
  OAuth and select one or more repositories"; identity of commits and PRs:
  **unverified**. Network secrets are "never exposed inside your remote
  environment"; environment variables are readable. Remote permissions are set
  separately, default "Always proceed (Turbo)"; Auto is not available remotely.
  Whether repository hooks and project rules load, and how a remote prompt reaches
  PA's phone: **unverified** [S5]. Root ADR 0003 predates this cloud session kind.

### GitHub

- **App installation tokens** last one hour and can be limited to listed
  repositories (up to 500) and to a subset of the App's permissions [S6]. The
  harness's own use is in [`harness/github-access.md`](../../github-access.md).
- **Personal access tokens.** A fine-grained token reaches only the selected
  owner's resources: a second account cannot use one on PA's repositories as a
  collaborator. A classic token works there; editing workflow files needs its
  `workflow` scope [S7] [S8]. `gh auth login --with-token` needs at least `repo`,
  `read:org` and `gist` [S14].
- **Personal-account repositories** have two levels, the owner and collaborators;
  a collaborator reads and writes (pushes) and cannot change the repository's
  visibility or delete it [S15]. Finer roles need an organization.
- **Environments** (required reviewers, environment secrets, branch rules) exist
  on GitHub Free only for public repositories [S9].
- **Rulesets** on private repositories need GitHub Pro or above [S11]; root
  [ADR 0001](../../../docs/adr/0001-protect-main-with-a-ruleset.md) records that
  ha-config and network-config enforce none. `pa-agent-kit`'s `release-tags`
  ruleset lets only PA and the repository's deploy key create `*/v*` tags (decision
  6, #398) ([`docs/protected-main.md`](../../../docs/protected-main.md)).
- **Pre-filled forms.** A new-release link takes `tag`, `target`, `title` and
  `body` as query parameters [S10]; a new-issue link takes a title, a body and
  other fields [S12]. Pre-filling a new discussion or a comment is not documented.
- **`GITHUB_TOKEN`** events start no workflow run, except `workflow_dispatch` and
  `repository_dispatch` [S12].
- **A machine account**: GitHub's terms allow one free machine account per person,
  "used exclusively for performing automated tasks" [S13].
- **PA's repositories**: `pa-agent-kit` is public; `ha-config`, `network-config`
  and `test-repo` are private; all belong to PA's personal account, on GitHub Free.

### What follows

- **No design gives a Claude Code cloud session GraphQL**, short of a relay on
  another host (Option C) that works around a restriction the vendor set on
  purpose.
- **The vendors keep a static credential out of the VM**, through their own GitHub
  connection (all three) or a network secret (Codex, Antigravity). An App private
  key, which signs a JWT inside the session, can use neither: in a cloud session it
  can only be a readable environment variable.
- **The vendors' native GitHub features act as the connected account**, whatever
  identity the harness uses.
- **Client permission rules are early warnings, not boundaries**: Claude Code's
  docs say so of its Bash rules, and the harness says so of its guard
  ([`docs/harness-core.md`](../../../docs/harness-core.md), 'Guard').
- **What only PA's identity can do, PA can do from a link**: GitHub's pre-filled
  forms let an agent prepare a release or an issue that PA publishes in one tap,
  on the web or a phone, with no credential of PA's in any session.

## Considered options

1. **A. Vendor-native, as PA**: PA's own credential everywhere.
2. **B. Own App bots everywhere**: the per-client Apps, with their keys copied into
   each cloud environment.
3. **C. A token broker**: a serverless function holds every key and enforces the
   policy.
4. **D. One agent account**: a machine account through the vendors' native
   connections; PA's own acts done by PA from links the agent prepares.
5. **Status quo**, for reference.

Each option settles custody (where keys live, how a session gets a credential),
identity, approval and owner operations. B and D share building block P.

### Building block P: one approval policy, rendered into each client

The core's [`github-policy.json`](../../github-policy.json) gives each GitHub
operation class one decision:

- `allow`: the agent does it.
- `ask`: the agent does it after PA's yes in the client.
- `pa`: only PA's identity may do it; the agent prepares it (a pre-filled link, or
  the text and the target) and hands it to PA, in the session or as an issue
  assigned to PA.
- `deny`: the agent never does it.

It is the single copy of the policy. A generator renders `ask` and `deny` into each
client's own configuration, committed so that cloud sessions read it (`pa` renders
as `deny`):

| Client | Rendered into | `ask` | `deny` |
|---|---|---|---|
| Claude Code | `.claude/settings.json`, `permissions.ask` and `permissions.deny` | `ask` rule | `deny` rule |
| Codex | `.codex/rules/github.rules` | `prefix_rule(…, decision="prompt")` | `decision="forbidden"` |
| Antigravity | Local-only (`~/.gemini/config/projects/`, `/permissions`); no committed repository file | — (exception X18; guard refuses; `take` and `migrate` from #240) | — (exception X18; guard keeps refusal) |

- GitHub carries what it can enforce itself: a `deny` that the collaborator level or
  a ruleset already refuses is not rendered.
- The guard keeps only what neither a client rule nor GitHub can express: the
  content-dependent rules, such as ADR 0006's cross-repository contents writes and
  writes to repositories PA does not own, and the forms of a refusal that no rendered rule
  matches. GA4 (#303) measured the guard's suite against the rendered rules: no family of
  refusals could leave, because Claude Code's and Codex's rules both miss options before
  the verb, short-flag clusters and abbreviations, and Antigravity has no rendered rule
  (root ADR 0003, row X18). A test compares them, so that a family leaves once every client carries it.
- `./dev check` fails when a rendered file drifts from the policy.
- In Claude Code's two lists the core owns only the entries it generates, not the lists
  (PA, #342). A repository keeps its own `ask` and `deny` rules beside them: a sync removes
  the previous core's entries, adds the new ones and leaves the rest in place, and
  `./dev check` compares only the generated entries. No repository entry can widen a
  rendered refusal: Claude Code decides `deny` before `ask` before `allow`, whatever the
  order or specificity, so a repository `ask` beside a rendered `deny` changes nothing, and
  the check refuses what that order does not cover (a negated pattern, a list that is not
  made of strings). Codex's rules stay in a file generated whole, because Codex reads
  several `.rules` files and a repository can use its own.
- Each client's rule engine expresses a different share of the policy (GA3). Claude Code
  rules take wildcards. Codex takes literal argument prefixes, so its rules miss the
  wildcard and contextual forms. The policy's
  [coverage table](../../github-policy.md#what-carries-each-form) records, for every
  Claude-only and contextual form, what carries it in each client (#332): the guard, a
  hook, GitHub or a probe-proven native rule, or nothing yet and which session or issue
  closes the gap. The guard keeps every current refusal until a carrier in that table
  replaces it. In the Codex shell tool the guard refuses each `claude` pattern of a `pa`
  or `deny` row, read from the policy file, so the rendered Claude Code `deny` and the
  Codex refusal come from one copy (#338).
- Posts in a repository PA does not own (`pa`, decision 5) depend on the target, so the
  guard carries them: it refuses a gh issue, gh pr or gh api write whose repository is
  not PA's, and every GraphQL issue, comment, review or discussion mutation, whose
  node-ID target it cannot resolve offline (fail closed; the REST endpoints name the
  repository). The refusal names `/dev-file-upstream` (#340).
- Neither client's rules apply to shell code that an MCP tool runs. In context-mode's
  `ctx_execute` and `ctx_batch` payloads the guard refuses every form the policy renders
  (`ask`, `pa` and a `deny` that GitHub does not enforce), read from the policy file
  itself, and an `ask` names the shell tool, where the rendered rule asks PA (#335; the
  guard's own refusals already applied there, #135). A call that the guard does not refuse
  never asks: in Claude Code the guard answers `allow` for the context-mode tools on the
  committed allow list, which a cloud session ignores (PA, 2026-12-30, #492).
- Two approvals depend on content, so the guard asks for them itself: in an attended Claude
  Code Bash call it answers `ask`, and everywhere else it refuses and names the queue below.
  They are a workflow-file change through the Git data API or GraphQL (decision 4) and the
  closure of an item the agent did not open (#331). The policy's `guard` key lists the forms that the guard decides in place of a
  rendered rule. The guard's own `ask` in a Claude Code cloud session is **unverified**, so
  it refuses there; GA12 can check it.
- Where an `ask` cannot reach PA, use the core's [approval queue instruction](../../github-policy.md#when-an-ask-cannot-reach-pa)
  (#264). The instruction carries GA1's result for Claude Code cloud and the
  session kinds that use the queue.

## Decision outcome

**Option D, with building block P** (PA, 2026-12-14, confirmed by the probes).

Why, beyond the [scores](#scoring):

- **Full access**: the only remaining gap, GraphQL in Claude Code cloud sessions,
  is the vendor's; only C removes it, at the highest upkeep.
- **Simplicity**: one identity, one token, one policy file, no hosted piece; plain
  `gh` is the path, and the wrapper and the Keychain items leave the sessions.
  A is simpler still, but gives up security and PA's code-owner review of agent PRs.
- **Security**: the credential never enters a cloud VM; no credential of PA's
  exists in any session or any automation.
- **Own identity**: owned by PA, not a vendor, but one account for all clients. B
  keeps per-client bots only by putting readable private keys in every cloud VM, and
  its sessions still show PA's identity in the vendors' own features.

### PA's decisions of 2026-12-14

1. **Option D**, confirmed by the [probes](#probe-results).
2. **No GitHub Pro.** The private repositories keep no server-side protection.
3. **No owner or upstream token.** The harness holds no credential of PA's: owner
   mode of `gh-token.sh`, its Keychain item, `/dev-run-with-owner-token` and the
   upstream posting token (`github-upstream-token`) go.
4. **Workflow-file changes are `ask`.** The agent account's token carries the
   `workflow` scope. No client rule can see what a push contains, so for the common
   path, a feature-branch push whose new commits change `.github/workflows/`, a
   content check refuses the push unless PA approved that push in the session (PA,
   2026-12-20, option 1 of #330). The core's `pre-push` hook makes the check (GA4, #303),
   because git gives it the exact commits in every client, while the guard sees only the
   command's text. A hook cannot ask, so the core's `push-workflow <full commit SHA>
   <branch>` makes the push: a rendered `ask` rule of Claude Code prompts PA for that
   command, and the script then gives the hook the approval of that one commit. So PA can
   approve the push in a Claude Code cloud session on one repository too (PA, 2026-12-26,
   #445; until then the guard asked before a command set the hook's variable, which it
   could not do in the cloud). Claude Code reads its rules only when it starts (GA1), so in
   the cloud the guard lets the command through only when the session started on a commit
   that has the rule. It refuses the command in every other client, as before, the other
   forms of it that it can read, and every command that sets the variable, because PA could
   not judge them
   ([block P](#building-block-p-one-approval-policy-rendered-into-each-client)). The
   guard also asks for the forms that meet no hook: a Git data API tree, a GraphQL commit
   and, in every client, a direct REST write to `contents/.github/workflows/`, which stays a
   rendered `ask` in Claude Code.
5. **Upstream posts are PA's own.** The agent prepares the draft and its target
   (`/dev-file-upstream`'s preview and digest); PA posts it from a pre-filled
   new-issue link, or pastes the prepared text into GitHub's form for a comment or
   a discussion, where pre-filling is not documented. The agent then reads PA's post
   back, records the permalink and posts the tracker backlink. This settles #265 in
   every session kind.
6. **Release tags and releases are `ask`.** The release flow of
   [`docs/releases.md`](../../../docs/releases.md) stays: tag, the release workflow
   drafts the release and uploads the archives, the skill checks the assets, then
   publication. After PA's yes to `scripts/tag-release.py`, and after a second yes to
   `scripts/publish-release.py`, the script starts the `release-write.yml` workflow on
   `main`, which creates the tag or publishes the checked draft. The core's draft goes the same
   way, without approval (`scripts/draft-release.py`). This is the same in
   every client. PA chose it on 2026-12-23 (#398): the rehearsal of #305 showed that
   Claude Code cloud's proxy refuses every tag write, by `git push` and by REST, and
   every release write, but lets a session start a workflow. The workflow does not
   check the approval; PA declined a required reviewer on GitHub. The yes is the
   client's prompt, so the policy and the guard refuse a direct start. The guard's refusal of a non-draft release
   gives way to the `ask` rule. The tag is pushed with a deploy
   key of `pa-agent-kit`, held in the `release-tags` environment, which admits only
   `main`; the `release-tags` ruleset admits deploy keys. A deploy key reaches one
   repository, where a token of `folotp-agent` would reach them all. The agent account
   needs no bypass, so GitHub itself refuses its tag writes. The policy still denies
   moving and deleting a tag, with one exception. PA chose on 2026-12-23 (#392) that the
   agent moves `stable` with `scripts/pin-release.py`, behind its own `ask` each time:
   only to the commit of a published immutable plugin release, and only if `stable` has
   not changed since the plan PA saw. It uses the same workflow, whose push compares and
   writes in one step. The guard still asks for the spellings of a tag's
   creation that the rendered rules miss. Never the new-release form: publishing from it skips the
   draft and its archives, and the release job then refuses the tag as already
   published.
7. **#268's merge path** (approved, recorded on #268): an agent PR's approval
   becomes a required check from a trusted App, not a review; see
   [Autonomy](#autonomy-268).
8. **No `/steward` or `/ship` in local Claude Code sessions** (option (a)); see
   [`/steward` and the guard](#steward-and-the-guard). Cloud sessions use the
   platform's own PR watch.
9. **The agent token keeps its read-only extras** (`notifications`,
   `read:packages`, `read:repo_hook`, `read:user`) beside `repo`, `workflow`,
   `read:org` and `gist`, so agents can help with those areas. No other write or
   admin scope.
10. **Codex cloud agents commit and push with git**, never through the task view's
    Commit and Push buttons, which committed as PA (G3). Set the four
    non-secret variables `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`,
    `GIT_COMMITTER_NAME` and `GIT_COMMITTER_EMAIL` in the saved Codex Cloud
    environment settings so future tasks inherit them. Both names are
    `folotp-agent` and both emails are the account's GitHub noreply address
    (`<id>+folotp-agent@users.noreply.github.com`, with the ID from
    `gh api users/folotp-agent`). A shell export applies to that shell and its
    child processes, including Git. An export confined to the setup script ends
    with the script. Use the environment's GitHub connection for Git over HTTPS
    and the HTTP `GH_TOKEN` binding for `gh api` (G3, GA2).
11. **Triage's Actions writer stays `GITHUB_TOKEN`** (PA, 2026-12-14, #307), as
    harness [ADR 0001](0001-issue-triage-and-state-machine.md) decides (D11, rows 45
    and 49): its writes start no runs, so triage cannot loop, and no key is stored.
    Only #268's acceptor needs an App key in Actions.

Block P carries PA's answer for an `ask` that cannot reach PA, and the negative
consequences carry PA's own pushes from the Mac.

### Identity

In every client and session kind, the agent account does the agent's work, and the
vendors' native features act as it too, because it is the connected account; Codex
reviews stay `chatgpt-codex-connector[bot]`. The three `folotp-*` Apps leave the
sessions and keep one Actions role: #268's distinct acceptor. Triage's Actions writer
stays the per-run `GITHUB_TOKEN`, as `github-actions[bot]` (decision 11).

Agents stay distinct from PA: everything they do shows as the agent account, never
`folotp`, so PA's code-owner approval of agent PRs keeps working. What GitHub's views
no longer show is which client acted; commit trailers and PR footers keep it.

**Every agent commit carries the agent account as author and committer**, whatever
the vendor stamps (rows G1 and G3 of the [probe results](#probe-results)). Each
client's session environment sets the four `GIT_AUTHOR_*` and `GIT_COMMITTER_*`
variables (variables, because the sandbox refuses writes to `.git/config`, G6), and
the core's `pre-push` hook refuses a push whose new commits carry another identity,
in every client.

Refined in GA10 (#309, 2026-12-23). `harness/agent-identity` is the one copy of the name
and email; `docs/harness-core.md`, 'Git hooks', says where each client sets the variables.
Antigravity documents no setting for its agent's shell, so its agent exports them in the
command that commits. The hook also accepts `github-actions[bot]` inside GitHub Actions,
where the bump jobs push (decision 11). GA9 retired `gh-token.sh`, which set the same identity.

### The session's login in the core

Refined in GA9 (#308, 2026-12-23). The core sends every API request through `gh api`, which
finds the login and the proxy itself, so no code of the harness reads a token. Four consequences:

- **`gh` follows redirects silently.** The client compares the repository named in the answer
  with the one asked, and refuses a renamed repository or a transferred issue as a redirect.
- **The check of the login is `gh api user`**, not `gh auth status`, which calls the placeholder
  of a Claude Code cloud session invalid.
- **Every writer refuses any account but the agent account**: triage's writes, the core sync and
  the releasers. In Actions the job's token writes.
- **The gate hides `gh`'s login from the repository's own code** with an empty `GH_CONFIG_DIR`,
  no `GH_TOKEN` and no Git credential helper. A program that looks for the login keyring itself can still find it, so this
  is a convenience, not a boundary.

The guard refuses the commands that print the credential (`gh auth token`, `gh auth status
--show-token`, `git credential fill`) and those that read a GitHub Keychain item.

### `/steward` and the guard

`/steward`, and `/ship`, which watches the same way, refuse to start in a checkout
whose `.claude/settings.json` sets a `PreToolUse` or `PermissionRequest` hook on
shell commands: such a hook could allow or change a call while nobody watches (G6).
The harness guard is that hook in every repository that uses the core. PA chose
(2026-12-14) to keep it: no `/steward` or `/ship` in local Claude Code sessions.
In cloud sessions, the platform's own PR subscription does that job (G1). The
alternatives, and why they were set aside, are on #254.

After GA4 the guard still needs its Claude Code shell matcher: its content-dependent
refusals, the forms no rendered rule matches and its two approvals all read the shell
command. So the second exit condition of the exception ("block P leaves the guard no Claude
Code shell matcher") is not met, and only a `/steward` that accepts such a hook would end it.
PA re-ran G6 on GA4's PR (#370, 2026-12-22): inconclusive, because `/steward` stopped first on
the PR's author, `folotp-claude[bot]`, which is not `gh`'s account. A conclusive run needs a PR
that plain `gh` opens as the agent account, so after GA9 (#308).

### Initial policy content

PA's choice of 2026-12-14, with release tags and releases moved to `ask`; once
implemented, the policy file is the single copy. Rows
already decided elsewhere stay as decided: reads and issue work across PA's
repositories, and the guard's refusal of contents writes to another repository
([0006](0006-cross-repository-issue-work-and-reads.md), decisions 1 to 3).

| Class | Decision |
|---|---|
| Push a feature branch, open a draft PR, comment or request review in the current repository | allow |
| Change a file under `.github/workflows/` | ask; a push that carries the change meets the content check of decision 4 |
| Close or delete an issue or PR the agent did not open | ask. Native rules cannot see who opened the target, so the guard looks up the author before the command runs: the agent's own item passes, and any other item, or one whose author GitHub does not give, needs PA's approval (PA, 2026-12-20, option 2 of #331; built in GA4, #303). A closure whose item the guard cannot name is refused in every client, with the plain form to use, and PA is not asked: PA cannot judge a prompt that does not say what it closes (PA, 2026-12-26). The rendered `ask` narrowed to the GraphQL closures, whose node ID the guard does not resolve. In Codex, whose rules cannot ask for some targets only, the closure of another's item is refused and goes to the queue. Since [root ADR 0010](../../../docs/adr/0010-pas-yes-in-chat-closes-an-issue.md) (PA, 2026-12-31, #493), one issue closes in Claude Code cloud, Codex and Antigravity on PA's yes in chat, recorded on the issue; PRs, deletions and the local prompt are unchanged |
| Run `issue-triage take` (every form) or `issue-triage migrate` (harness [ADR 0001](0001-issue-triage-and-state-machine.md), D6 and D11) | ask |
| Merge, mark ready, push to `main`, force push, delete a remote branch | deny, until #268's merge policy |
| Create a release tag; publish a checked release draft | ask (decision 6; built in GA6, #305) |
| Move `stable` to a published immutable release, through the workshop's script | ask, each time (decision 6; #392) |
| Any other move of a release tag, or its deletion | deny (GA6, #305) |
| Start the Release write workflow directly | deny: it cannot tell whether PA approved (#398) |
| Post or comment in a repository PA does not own | pa; the guard refuses the agent's posts there, and every GraphQL post mutation, whose target it cannot resolve (#340) |
| Settings, rulesets, secrets, Actions variables, Apps, collaborators, repository deletion | deny; the collaborator level already refuses most, and PA does them. Actions variables and Actions secrets are the exceptions: GitHub's REST documentation lets a collaborator write both, so both `deny` rows are rendered. For variables, the rendered `deny` is the only warning before an agent lifts triage's pause (ADR 0001, D13). For secrets, a live probe confirmed it: `folotp-agent` set and deleted a repository secret on `test-repo` (row F333, tested on `test-repo` through `gh api` only), so the rendered `deny` stays the barrier, with no `enforced_by` |

PA answers an `ask` only when PA can judge it (PA, 2026-12-26). The agent explains the operation in
plain words before the prompt, and the guard refuses, instead of asking about, a form that nobody
could judge from the prompt. The rule is 'Asking PA' in
[`github-policy.md`](../../github-policy.md).

### Autonomy (#268)

GitHub never lets a PR's author approve it, code owners must be users or teams, and
PA can have only one free machine account, so no second identity can approve an
agent PR natively. The approved path: a merge-policy job in Actions, running as a
`folotp-*` App, publishes a required check that passes only when #268's conditions
hold (Risk Low or Medium, CI green, an acceptance by an identity other than the
claimant, a proven revert path) or after PA's approval for High risk. The `main`
ruleset requires that check, pinned to the App, instead of today's approval and
code-owner review; the agent account then merges. That ruleset change belongs to
#268's merge-policy ADR. On the private repositories, which enforce no ruleset on
Free, autonomous merging rests on the agents following the policy.

### Positive consequences

- Every client and session kind reaches GitHub with the Mac off; plain `gh` and the
  vendors' integrations work, including the cloud PR watch.
- No private key or credential of PA's exists in a session or a cloud VM; the
  Keychain prompts disappear.
- Upstream posts, PA's own act, take one tap on a prepared link from any device;
  #264's queue is an issue assigned to PA.

### Negative consequences and accepted trade-offs

- The agent account's token is long-lived and carries `repo` and `workflow`. Locally
  it sits in `gh`'s store, readable by local sessions as today's App keys are; a leak
  gives read and write access to PA's repositories until PA revokes it.
- A workflow the agent pushes to a branch runs before PA reviews it, with the
  repository's secrets. On public `pa-agent-kit`, a secret that only `main`'s jobs
  use moves into an environment restricted to `main` (free there). A secret that a
  `pull_request` job needs cannot: `CLAUDE_CODE_OAUTH_TOKEN`, used by
  `claude-code-review.yml` on every PR and by `claude.yml`, stays a repository secret,
  so a workflow pushed to a branch can read it. Accepted: it is a Claude subscription
  token, not a GitHub credential, and it is rotated if a branch workflow ever touches
  it. On the private repositories no environment exists on Free, so every secret
  stays reachable from a branch workflow.
- On the private repositories the agent account can push to `main` or merge, as
  today's bots can; the guard and the `pre-push` hook stay early warnings.
- GraphQL-only operations stay unavailable in Claude Code cloud sessions.
- A Claude Code cloud session reaches only its attached repositories (G1); work in
  another one needs it attached.
- Codex's local sandbox has no network (G5): its permission profile needs the two
  GitHub hosts. GA10 adds them behind Codex's network proxy, which Codex still calls
  experimental; without the proxy the profile would open every host.
- No `/steward` or `/ship` in local Claude Code sessions (decision 8).
- A terminal push from the Mac authenticates as the agent account, since git routes
  github.com credentials to `gh`. Accepted: PA does not push by hand.
- GitHub's views no longer show which client acted.
- PA's own use of the vendors' GitHub connections acts as the agent account.

### Effects on existing records

- **Root ADR 0003** (Accepted): rows X1, X2 and X3 are removed, as #298's "Done
  when" states for X1 and X2 and #265 for X3. A record amending 0003 adds one
  approved exception, scoped to GraphQL-only APIs: they are unavailable in Claude
  Code cloud sessions. Harness code uses REST wherever REST exists, in every client,
  so no other path forks; exit condition: Anthropic's proxy allows GraphQL. A second
  approved exception: `/steward` and `/ship` do not run in local Claude Code sessions
  ([`/steward` and the guard](#steward-and-the-guard)); exit condition: `/steward`
  accepts a hook that only denies, or block P leaves the guard no Claude Code shell
  matcher (G6 is re-run after the policy work). Antigravity remote agents join the
  cloud session kind; PA's plan does not include them (G4). Root
  [ADR 0006](../../../docs/adr/0006-antigravity-permission-rules-exception.md) approves
  one more (PA, 2026-12-26): Antigravity has no committed permission rules (row X18, #401).
- **Harness ADR 0001** (Proposed, edited in place): "No new credentials" (Appendix
  A, row 45) gains the agent account's token and loses the owner token; "Where loops
  run" names the agent account in cloud sessions.
- **Harness ADR 0006** (Proposed, edited in place): decision 1's reader uses the
  session's own credential. #267's "no new token kinds" was that issue's
  constraint; #298 lifts it.
- **Harness ADRs 0004 and 0005**: unchanged.
- **Root ADRs 0001 and 0002**: unchanged by this record; #268's merge-policy ADR
  amends them along the path above. `docs/protected-main.md`'s "PA tags" rule
  (session 25) changed with decision 6: the agent tags after PA's yes (GA6, #305).
- **AGENTS.md shared block** (`harness/templates/AGENTS.shared.md`): "as your own
  bot identity" becomes "as the agent account"; the `github-read`, `gh-token.sh`,
  owner and Codex Keychain paragraphs become "plain `gh`, after `gh auth status`
  shows the agent account"; "/dev-run-with-owner-token" and the owner-operation
  escalations go.
- **Harness review guidelines**: add as P0 or P1 "a session or an automation gains a
  credential of PA's", "the agent account's token gains a write or admin scope beyond
  `repo`, `workflow` and `gist`" (decision 9), and "a shell refusal leaves the guard without a rendered
  `deny` rule taking its place" (decision 8).
- **Workshop review guidelines**: "each token stays limited to one repository"
  becomes "the agent account is a collaborator on PA's repositories only"; "each
  owner action still gets a separate prompt" becomes "PA's own acts reach PA as
  prepared links, never as a credential".

## Pros and cons of the options

### Scoring

`++` strong, `+` good, `0` neutral, `−` weak, `−−` fails the priority. "No GraphQL"
means none in Claude Code cloud sessions ([Facts](#claude-code)).

| Option | 1 Full access | 2 Simplicity | 3 Native | 4 Security | 5 Own identity |
|---|---|---|---|---|---|
| Status quo | −− | − | −− | + | ++ |
| A Vendor-native, as PA | + (no GraphQL) | ++ | ++ | −− | −− |
| B Own App bots | + (no GraphQL) | − | − | − | + |
| C Token broker | ++ | −− | − | + | ++ |
| **D Agent account** | **+ (no GraphQL)** | **+** | **++** | **+** | **0** |

### Option A: vendor-native, as PA

- **Custody**: no harness keys. Cloud sessions use each vendor's connection;
  locally `gh` is logged in as PA with a fine-grained token.
- **Identity**: PA everywhere; the Apps leave the sessions.
- **Approval and owner operations**: block P; PA's own acts become `ask` rules and
  run with PA's credential.
- **Infrastructure and upkeep**: one token to renew.
- **AGENTS.md, guidelines, ADRs**: the bot rule, the wrapper and the one-repository
  and separate-prompt checks go. An agent's PR is authored by PA, who cannot approve
  it as code owner, so every merge needs root ADR 0002's admin bypass.
- **#264 and #268**: asynchronous approval only through Remote Control, with the Mac
  on; no distinct identity for #268's acceptance or merges.
- **Residual risks**: PA's full credential is readable by every local session and
  usable by every cloud session; only client rules, which are not a boundary, stand
  between an agent and a merge, a settings change or a deletion.

### Option B: own App bots everywhere

- **Custody**: the Keychain locally; in cloud sessions each App's private key as an
  environment variable of the vendor's environment. The credential layer
  (`github_credentials.py`, `gh-token.sh`) gains an environment backend.
- **Identity**: the per-client bots for the harness's own work; the vendors' native
  features still act as PA's connection, so a cloud session shows two identities.
- **Approval**: block P. Plain `gh` works through a shim first on `PATH` (set by a
  `SessionStart` hook, Codex's shell environment policy and the cloud setup scripts)
  that mints a token per call (#254, option 2); the shim needs a guard review.
- **Owner operations**: the Apps' [baseline](../../github-access.md#app-permission-baseline)
  excludes Workflows, so workflow changes need it widened, or stay PA's.
- **Infrastructure and upkeep**: three keys in up to three cloud environments each,
  rotated in every copy; the wrapper, the shim and their tests.
- **AGENTS.md, guidelines, ADRs**: the bot rule and the wrapper stay; "one
  repository" becomes "PA's repositories"; harness ADR 0001's "No new credentials"
  is amended.
- **#264 and #268**: follow-up issues; per-client bots as PR authors would let the
  machine account approve as a code owner.
- **Residual risks**: a long-lived private key, readable in every cloud VM, mints
  tokens for every installed repository until rotated; a prompt injection can
  exfiltrate it through GitHub itself. Whether a push with the bot's own token
  passes Claude Code's proxy was never tested (G2 was not needed once D held).

### Option C: a token broker

- **Custody**: a free-tier serverless function (for example Cloudflare Workers)
  holds the App keys and any owner credential. A session holds only a broker
  credential: the Keychain locally, a network secret in every cloud kind (the broker
  is not GitHub, so Claude Code's network secrets apply). The broker mints scoped
  one-hour tokens.
- **Identity**: the per-client bots.
- **Approval**: enforced in the broker, which reads block P's policy; client rules
  become a courtesy layer.
- **Owner operations**: held by the broker until PA approves, then run. The broker
  can relay GraphQL.
- **Infrastructure and upkeep**: a security-critical service written and maintained
  by agents, with its platform account, secrets, logs and availability; the largest
  upkeep of all options.
- **AGENTS.md, guidelines, ADRs**: the wrapper becomes the broker client; the
  broker's code and policy become P0 review surfaces.
- **#264 and #268**: the best fit on paper: one queue, one server-side policy.
- **Residual risks**: a new single point of compromise holding every key; the
  GraphQL relay works around a deliberate vendor restriction; a minted token still
  enters the VM.

### Option D: one agent account

- **Custody**: a GitHub machine account (`folotp-agent` suggested) is a collaborator
  on PA's repositories, so GitHub caps it: it cannot change a repository's
  visibility or delete it, and only the owner manages access [S15]. Its credential is a classic token with `repo`, `workflow`, `read:org` and
  `gist` (a fine-grained token cannot reach another account's repositories). It
  reaches sessions natively:
  - local, every client: `gh auth login` as the account; plain `gh` and git work
    with no wrapper;
  - Claude Code cloud: the claude.ai GitHub connection as the account
    (`/web-setup`, or the Claude App authorized by it);
  - Codex cloud: the ChatGPT GitHub connection as the account, and its token as a
    network secret for `api.github.com` and `github.com`;
  - Antigravity remote agents: the GitHub OAuth connection as the account, and the
    same network secret.
- **Identity**: see [Identity](#identity).
- **Approval**: block P. Release tags and releases follow decision 6; upstream
  posts are `pa`: links prepared by the agent. Cross-repository issue links no longer need
  PA: one account covers both repositories.
- **Infrastructure and upkeep**: one machine account (an email alias, 2FA), one
  token to renew, each vendor connection authorized once. No hosted piece, wrapper
  or shim. The settings baseline (`tools/new-repo/`) invites the account on new
  repositories.
- **AGENTS.md, guidelines, ADRs**: see [Effects](#effects-on-existing-records).
- **#264 and #268**: requests go to PA as issues assigned to PA; #268 keeps a
  distinct App identity for acceptance and merges through a required check
  ([Autonomy](#autonomy-268)).
- **Residual risks**: see [Negative consequences](#negative-consequences-and-accepted-trade-offs).

### Status quo

Keychain keys, per-client bots locally, nothing in cloud sessions, `gh` logged out,
the owner token behind a Keychain prompt. It fails priority 1 in every cloud
session and keeps #254.

## Probe results

Initial probes ran on 2026-12-14 by the #262 method, with the agent account `folotp-agent`
(collaborator on `pa-agent-kit`, `ha-config`, `network-config` and `test-repo`) and
`gh` signed in as it on the Mac. Writes went to `test-repo`. The raw results are on
#298.

| ID | Where | Result |
|---|---|---|
| — | Claude Code, local | `gh` signed in as `folotp-agent` through the keyring, readable inside Claude Code's Bash sandbox; push on all four repositories, no maintain or admin; GraphQL and `gh pr list` work. Git already routed github.com credentials to `gh`, so a local push authenticates as the agent account |
| G1 | Claude Code cloud, connected through `/web-setup` | The API and a draft PR act as `folotp-agent`; `GH_TOKEN` is the `proxy-injected` placeholder; GraphQL refused (403); another private repository refused until attached ("not enabled for this session"); the commit author is `Claude <noreply@anthropic.com>` |
| G3 | Codex cloud, connected as `folotp-agent`, token as an HTTP secret | API, GraphQL and another private repository work as `folotp-agent`; the session posted its results on #298 itself; a PR opened through the REST API is the agent's. Codex's Commit and Push buttons (no Create PR button) commit as PA (`folotp`, PA's personal address) |
| GA2 | Codex Cloud, `folotp/test-repo` | With all four identity variables exported, plain HTTPS `git push` published the probe commit. GitHub attributed both author and committer to `folotp-agent`, and a draft PR was opened as `folotp-agent` through `gh api` using the HTTP secret. The PR was closed and `git push --delete` succeeded with `GH_TOKEN` and `GITHUB_TOKEN` unset, confirming the Git connection can write independently of those shell variables. |
| F321 | Managed Codex Cloud task, Codex CLI `0.172.0-alpha.2` (2026-12-21, [#321](https://github.com/folotp/pa-agent-kit/issues/321)) | Reproduced GA2's read-only filesystem failure and, after filesystem approval, the HTTP 401 rejecting the runtime authentication token. The alternate reviewer commands also yielded no review. See [F321 evidence](#f321-independent-review-in-codex-cloud). |
| G4 | Antigravity remote agents | Not on PA's plan; not used |
| G5 | Codex local | The default sandbox has no network (DNS fails); escalated, plain `gh` reads as `folotp-agent`, another private repository included |
| G6 | Claude Code local | `/steward` refuses ([`/steward` and the guard](#steward-and-the-guard)); it also needs the PR's branch checked out in the session's directory and a PR authored by `gh`'s account (details on #254). The sandbox refuses writes to `.git/config` |
| G7 | Claude Code cloud, Accept Edits | `touch` ran with no prompt: without an `ask` rule, the cloud session does not ask |
| GA1 | Claude Code cloud, rules committed on the starting branch | `.claude/settings.json` held one `ask` rule, `Bash(touch probe-ask*)`, and one `deny` rule, `Bash(touch probe-deny*)`. **Accept Edits**: `touch probe-ask-1` raised a prompt ("Claude wants to run a command", rule source `projectSettings`) on the Claude desktop app, the iPhone app, claude.ai on the web and Claude Duet at once; PA chose Allow once and the command ran; `touch probe-deny-1` was refused with no prompt ("Permission to use Bash with command touch probe-deny-1 has been denied"). **Default mode**: the same: `touch probe-ask-2` prompted on every surface (Allow once, ran) and `touch probe-deny-2` was refused with no prompt. The session's own message to another session also prompted on every surface. Not checked: whether a push notification was sent. Caveats: the sessions were created by a coordinating session with the start revision set to the probe branch, not from the phone's own picker; and an earlier run that copied the same rules into a running session (default mode, checked out after the session started) was enforced neither way, so the rules must be committed on the branch the session starts from |
| G11 | Local Claude Code and local Codex, rules rendered by `github_policy.py` in the GA3 worktree (2026-12-19) and the workshop checkout (2026-12-21) | Each case was a fresh session started in the worktree and asked to run exactly `gh issue close --help` (prints help, changes no issue) through its shell tool. No other allow rule, in the project or in PA's settings, matches the command. **Claude Code 2.1.353, default** (`--permission-mode default`): prompt "Rule Bash(gh issue close *) from shared project settings says to ask", with only Yes and No; PA answered Yes and the help printed. **Accept Edits** (`acceptEdits`): the same prompt; PA answered, the command ran. **Auto** (`auto`): prompt "Rule Bash(gh issue close *) from shared project settings overrides auto mode"; the classifier did not answer it; PA answered Yes and the command ran. **Codex CLI 0.179.0, `-a on-request`, `approvals_reviewer = "user"`**: Terminal asked PA to approve `gh issue close --help` (prompt paraphrased). PA selected Yes and the command displayed help and exited 0. **`approvals_reviewer = "auto_review"`**: Terminal showed PA no approval prompt. The review log recorded the automatic reviewer’s allow decision, and the command displayed help and exited 0. The workshop’s `codex execpolicy check --rules .codex/rules/github.rules gh issue close --help` selected the rendered `prompt` rule. See #329. |
| F445 | Claude Code cloud, project thread, `folotp/test-repo` (2026-12-23, read back on 2026-12-27 for #445) | Anthropic's proxy accepts a `git push` that changes a workflow file. The session (environment `anthropic_cloud`) created branch `claude/project-thread-srhyp7` at 04:46 UTC with commit `7500ff4`, which adds `.github/workflows/release.yml`; GitHub's activity log names `folotp-agent` as the actor ([test-repo#116](https://github.com/folotp/test-repo/pull/116)). `GET /user` in a cloud session lists the `workflow` scope |
| G10 | Phone | The pre-filled release and issue links (a 3,000-character body) opened with every field filled |
| GA10 | Codex CLI 0.179.0 on the Mac, `codex exec` in a worktree of PR #389 (2026-12-23) | With no escalation, `git var GIT_AUTHOR_IDENT` and `gh api user` gave `folotp-agent`, `api.github.com` answered 200 and `example.com` was refused as not on the allowlist. `git commit` was refused, because the sandbox keeps `.git` read-only. PA's user config set `sandbox_mode`, so the run does not show that the profile's secret-file denials apply there; `codex sandbox` 0.180.0 on Linux, without that key, refused `.env` and `.pem` reads |
| G2 | — | Not needed: D holds |
| F333 | `folotp-agent` through `gh`, `folotp/test-repo` (2026-12-21, #333) | PA ran the probe in a `gh` session signed in as `folotp-agent`. A sealed-box encrypted throwaway value (random, never printed) went to `PUT repos/folotp/test-repo/actions/secrets/GA_PROBE`: **201 Created**. A read-back returned 200 with the name. `DELETE` returned **204**, and a second read-back returned 404. The secret names before and after were identical (`ANTHROPIC_API_KEY` only). GitHub therefore accepts a collaborator's secret write and delete, as its REST documentation says: `actions_secrets` stays a rendered `deny` without `enforced_by` |
| G9 | Antigravity local App & docs (`agy-customizations/docs/hooks.md`, `/permissions`) | Project-scoped permission rules (`action(target)`) live in local user/app state (`~/.gemini/config/projects/<uuid>.json`, managed via `/permissions`), not in any committed repository file (`.agents/rules/*.md` are prompt instructions only). User and workspace `PreToolUse` hooks in `.agents/hooks.json` still **fail open** on execution errors, timeouts, or invalid JSON. Because Antigravity cannot load committed permission rules, the guard retains the policy's refusals for Antigravity and a finding is filed. |

### F321 independent review in Codex Cloud

The task used the real [PR #351 commit `73ceecc`](https://github.com/folotp/pa-agent-kit/commit/73ceecc76eb6123b85efa443dcabdd14c03943dd)
in a separate clean worktree against `origin/main` at
`f9e6663c5668761f47776e5a44a14a1960af00e0`. `git status --porcelain=v1`
was empty and `git diff --stat origin/main...HEAD` showed four changed files.
The probe stayed on that head as the PR advanced.

| Attempt | Observed result |
|---|---|
| `codex review --base origin/main` under the task's default permissions | Exit 1. The in-process app server failed to initialize with a read-only filesystem error. |
| Same command with filesystem approval | Exit 1. Initialization reached the service, which returned HTTP 401 and reported it could not parse the authentication token. No review findings or verdict. |
| Interactive CLI `/review` route | The terminal UI opened with filesystem approval and a supported terminal type, then asked to save a folder trust decision. The probe exited at that prompt. The non-interactive review commands below tested the reviewer without saving project trust. |
| `codex exec review --base origin/main` with filesystem approval | Exit 1, same HTTP 401. The CLI's alternate review command produced no findings or verdict. |
| `codex exec --ephemeral '<reviewer prompt>'` with filesystem approval | Exit 1, same HTTP 401. The fresh reviewer prompt named `origin/main...HEAD`, required the `AGENTS.md` guidelines and file/line findings or a zero-findings verdict, and prohibited changes and GitHub writes. |
| `codex cloud list --limit 1` and `codex cloud exec --env <environment> --branch <branch> '<reviewer prompt>'` | The Cloud task API returned HTTP 401 for both. The submission produced no reviewer task. |
| `codex login status` and the running environment's auth settings | The inherited CLI reported `Logged in using ChatGPT`, while requests returned HTTP 401. The managed runtime reported no configured credential bindings for an independent CLI login. The shell's `GH_TOKEN` authenticated GitHub as `folotp-agent`; no `OPENAI_API_KEY`, `CODEX_API_KEY` or `CODEX_ACCESS_TOKEN` was set. |
| `codex login status` and `codex review --base origin/main` with a fresh writable `CODEX_HOME` | Login status reported `Not logged in`. Review got past the read-only filesystem and exited 1 with HTTP 401 for missing credentials. This tested writable state without reusing the inherited login. A separately provisioned ChatGPT login or API key was outside this probe. See [Codex authentication](https://developers.openai.com/codex/auth). |

The standalone CLI paths tested in F321 returned no independent verdict with
the managed task's available authentication. The same real diff did receive a Normal-tier
`/code-review medium` review in Claude Code, with the findings and fixing
commit recorded on [PR #351](https://github.com/folotp/pa-agent-kit/pull/351#issuecomment-7903173344).
[GA2's PR #322](https://github.com/folotp/pa-agent-kit/pull/322) also records
PA running the standalone Normal-tier Codex reviewer outside the task and the
commit that fixed its finding.

[Issue #352](https://github.com/folotp/pa-agent-kit/issues/352) tested built-in
Codex subagents against the same exact diff on managed Cloud and local macOS.
Both independently verified the checkout and returned the P1 finding about
Cloud post-merge cleanup. PA approved a shared Normal-tier Codex binding in
[ADR 0004](../../../docs/adr/0004-independent-review-with-codex-subagents.md).
The standalone authentication failure remains part of the F321 evidence.

### Remaining probes

The first run of `release-write.yml` (#305's rehearsal) must show that a tag pushed with
the deploy key starts the Release workflow. The committed `ask`
rule in a Claude Code cloud session and on PA's phone (block P) is done (GA1).
G9 is done (GA5). **G11** asks whether a rendered `ask` rule prompts PA in a local
Claude Code session in every mode, auto included, and in local Codex with and without
`approvals_reviewer = "auto_review"`, with no classifier or reviewer agent answering it
([0005](0005-chat-approval-before-an-unsandboxed-handoff.md)). Any mode where it does
not is a session where an `ask` cannot reach PA (block P). The Claude Code half holds
in all three modes. Local Codex reaches PA with the user reviewer. With
`auto_review`, the automatic reviewer answers the prompt, so use the issue queue
defined in block P.

## Implementation outline

The [implementation plan](../github-access-implementation-plan.md) splits these steps
into sessions GA1 to GA13, sub-issues #300 to #312 of #298, with their order,
prompts and tracking. Steps on one line can run in parallel.

1. **Agent account** (PA's steps, instructions given on 2026-12-14): the account,
   2FA, private email, collaborator invitations, the classic token, `gh` signed in
   on the Mac.
2. **Probes** (done 2026-12-14): the claude.ai and ChatGPT connections now act as
   `folotp-agent`, and the token is an HTTP secret of the Codex `test-repo`
   environment. Then acceptance of this record. The `release-tags`
   ruleset check (decision 6) is done (2026-12-22, #305), and the **Actions identities** step below needs
   nothing else: both can start now.
3. In parallel, once accepted:
   - **Policy and renderers** (block P): the committed `ask` rule in a Claude Code
     cloud session and on PA's phone is proven (GA1); then the policy file, the
     renderers, the drift check in `./dev check`, the guard trimmed to what clients and GitHub
     cannot express, tests; then G9, and G6 again.
   - **Releases and PA's links**: `/dev-plugin-release` and `/dev-harness-release`
     keep the tag, draft, upload, asset check and publish steps, with the tag path the
     ruleset check chose (decision 6); upstream links and read-back
     in `/dev-file-upstream` (#265); owner lines of `/dev-merge-dependabot-prs`;
     `/dev-run-with-owner-token` and owner mode removed (#223). Each skill's docs
     change with it.
   - **Actions identities**: the App key of #268's acceptor as an Actions secret
     (triage writes with `GITHUB_TOKEN`, decision 11); in `pa-agent-kit`, the
     secrets that only `main`'s jobs use moved
     into environments, the PR reviewer's token staying a repository secret
     (negative consequences).
4. **Credential path**: first the Codex cloud git push (decision 10); then
   `github-read` and the helpers on the session's credential; the bot modes of
   `gh-token.sh` retired from sessions; the commit-author variables in each client's
   session environment (Claude Code's settings `env`, Codex's shell environment
   policy and cloud environment, Antigravity's equivalent) and the `pre-push`
   identity check; the two GitHub hosts in Codex's permission profile; the network
   secrets; `scripts/cloud-env-setup.sh` and the cloud docs per client (#259); the
   settings baseline's invitation.
5. **Docs and records**: the AGENTS.md shared block, both review guidelines,
   `harness/gh-token.md` (renamed `harness/github-access.md` in GA11), `docs/harness-core.md` (a
   'Guard' note pointing to #254 on why `/steward` and `/ship` refuse the core's
   repositories), `README.md`, and the [effects](#effects-on-existing-records) on
   other records.
6. **Evidence**: every operation of `harness/github-access.md` and every GitHub skill, in a
   local and a cloud session of each client, posted on #298.

## Links

Issues: #298 (this design), #262 (parent), #254, #264, #265, #268, #223, #267.

Sources, read on 2026-12-14. Codex's `developers.openai.com` pages redirect to
`learn.chatgpt.com`; the final URLs are listed.

- [S1] Claude Code on the web: <https://code.claude.com/docs/en/claude-code-on-the-web>;
  cloud environments (GitHub proxy, GraphQL restriction, `gh`, environment
  variables, network secrets): <https://code.claude.com/docs/en/cloud-environments>;
  settings in cloud sessions: <https://code.claude.com/docs/en/settings>; mobile:
  <https://code.claude.com/docs/en/mobile>.
- [S2] Claude Code permissions: <https://code.claude.com/docs/en/permissions>;
  permission modes: <https://code.claude.com/docs/en/permission-modes>; hooks:
  <https://code.claude.com/docs/en/hooks>.
- [S3] Claude Code Remote Control: <https://code.claude.com/docs/en/remote-control>.
- [S4] Codex: cloud environments
  <https://learn.chatgpt.com/docs/environments/cloud-environments> and
  <https://learn.chatgpt.com/docs/environments/cloud-environment> (legacy);
  internet access <https://learn.chatgpt.com/docs/cloud/internet-access>;
  approvals and security <https://learn.chatgpt.com/docs/agent-approvals-security>;
  configuration reference <https://learn.chatgpt.com/docs/config-file/config-reference>;
  rules <https://learn.chatgpt.com/docs/agent-configuration/rules>; GitHub
  <https://learn.chatgpt.com/docs/third-party/github>; GitHub Action
  <https://learn.chatgpt.com/docs/github-action>.
- [S5] Antigravity: remote agents <https://antigravity.google/docs/remote-agents>;
  permissions <https://antigravity.google/docs/permissions>; hooks
  <https://antigravity.google/docs/hooks>; Remote Control
  <https://antigravity.google/docs/remote-control>; changelog
  <https://antigravity.google/changelog>.
- [S6] GitHub, installation access tokens:
  <https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app>.
- [S7] GitHub, personal access tokens:
  <https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens>.
- [S8] GitHub, OAuth scopes (`workflow`):
  <https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps>.
- [S9] GitHub, managing environments:
  <https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments>.
- [S10] GitHub, release forms with query parameters:
  <https://docs.github.com/en/repositories/releasing-projects-on-github/automation-for-release-forms-with-query-parameters>.
- [S11] GitHub, rulesets: <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets>;
  plan availability as stated on the Enterprise Server copy:
  <https://docs.github.com/en/enterprise-server@3.21/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets>.
- [S12] GitHub, issues and pull requests with query parameters (Enterprise Server
  copy): <https://docs.github.com/en/enterprise-server@2.20/github/managing-your-work-on-github/about-automation-for-issues-and-pull-requests-with-query-parameters>;
  `GITHUB_TOKEN`: <https://docs.github.com/en/actions/concepts/security/github_token>.
- [S13] GitHub Terms of Service: <https://docs.github.com/en/site-policy/github-terms/github-terms-of-service>.
- [S14] GitHub CLI, `gh auth login`: <https://cli.github.com/manual/gh_auth_login>.
- [S15] GitHub, permission levels for a personal account repository (Enterprise
  Server copy): <https://docs.github.com/en/enterprise-server@3.17/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/permission-levels-for-a-personal-account-repository>.
