# 0007 — GitHub access, identities and approvals in every client and session kind

- **Status:** Proposed
- **Date:** 2026-12-14
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record (design session for
  [#298](https://github.com/folotp/pa-agent-kit/issues/298))
- **Relates to:** [#298](https://github.com/folotp/pa-agent-kit/issues/298) (this
  design), [#262](https://github.com/folotp/pa-agent-kit/issues/262) (parent),
  [#254](https://github.com/folotp/pa-agent-kit/issues/254),
  [#264](https://github.com/folotp/pa-agent-kit/issues/264),
  [#265](https://github.com/folotp/pa-agent-kit/issues/265),
  [#268](https://github.com/folotp/pa-agent-kit/issues/268),
  [#223](https://github.com/folotp/pa-agent-kit/issues/223),
  [#267](https://github.com/folotp/pa-agent-kit/issues/267); rows X1 and X2 of
  root [ADR 0003](../../../docs/adr/0003-same-behavior-in-every-client-and-session-kind.md)
- **Would amend, once accepted:** root ADR 0003 (rows X1 and X2 removed, one
  exception added); [0001](0001-issue-triage-and-state-machine.md) ("No new
  credentials", "Where loops run", decision 45 of Appendix A);
  [0006](0006-cross-repository-issue-work-and-reads.md) (decision 1, the
  reader's credential). [0005](0005-chat-approval-before-an-unsandboxed-handoff.md)
  and root ADRs [0001](../../../docs/adr/0001-protect-main-with-a-ruleset.md)
  and [0002](../../../docs/adr/0002-admin-pull-request-bypass-on-main.md) keep
  their decisions; see [Effects on existing records](#effects-on-existing-records).

This record is a design proposal for PA's decision. It changes no code, skill,
setting or test. The recommendation is [Option D](#option-d-one-agent-account-through-native-connections-and-an-actions-owner-gate);
the [questions for PA](#questions-for-pa) come before any implementation.

## Context and problem statement

Every GitHub operation of the harness depends on PA's Mac:

- The agents' App keys and the owner token live in the macOS Keychain
  (`harness/gh-token.sh`, `harness/gh-token.md`,
  `harness/lib/github_credentials.py`). `github-read`, the bot wrapper, the owner
  flow and the skills built on them cannot run in a cloud session, and cloud
  sessions run while the Mac is off.
- The harness keeps `gh` logged out by design, so the clients' built-in GitHub
  features fail even locally: Claude Code's `/steward` stops with "gh isn't
  signed in" (#254), and the native GitHub flows of Codex and Antigravity are
  outside the design.
- Owner operations need a Keychain prompt on the Mac (X2), and each needs PA to
  type or paste something (#223).

PA set the requirements on 2026-12-14 in #298. Priorities, in order, settle
trade-offs:

1. **Full GitHub access** from local and cloud sessions in Claude Code, Codex
   and Antigravity.
2. **Simplicity and low cognitive load** for PA, to use and to maintain.
3. **Native features** of the clients and of GitHub, as far as possible.
4. **Security.**
5. **Own bot identities everywhere** rather than the vendors' GitHub Apps;
   desirable, but it yields to 1 to 3.

The session brief for this design listed four priorities (full access,
simplicity, security, own bots). #298 adds "native features" as priority 3.
This record scores all five, in #298's order; the brief's four keep their
relative order.

Further requirements from #298: plain `gh` and the vendors' GitHub integrations
work; which operations need PA's approval is configuration in one place, applied
by every client through its own permission system; owner operations work in
local and cloud sessions; credentials may cover all of PA's repositories and live
longer than an hour when approvals and rulesets protect the risky operations; a
small hosted piece is acceptable only with near-zero upkeep; the design must not
close the paths of #264 (asynchronous approvals) and #268 (autonomous work).

Out of scope: parity of restrictions and checks (the guard's refusals and their
tests in both places), which #262 tracks.

## Facts this design rests on

Researched on 2026-12-14 from vendor and GitHub documentation
([Sources](#sources)). "Unverified" marks what the documentation does not state;
nothing below is inferred from memory. The [probes](#probes-before-acceptance)
list what a real session must confirm.

### Per client and session kind

| | GitHub credential and identity | Secrets and variables | Permission system | Asynchronous or phone approval |
|---|---|---|---|---|
| **Claude Code, local** | Whatever the Mac holds: today the harness's App keys (Keychain) and no `gh` login | Process environment; a `SessionStart` hook can persist variables for later Bash calls through `CLAUDE_ENV_FILE` [S2] | Modes `default`, `acceptEdits`, `plan`, `auto`, `dontAsk`, `bypassPermissions`. Rules `allow`/`ask`/`deny` in user, project, local and managed settings; evaluated deny, then ask, then allow. Auto mode: "a second model, the classifier, reviews actions instead of you". `PreToolUse` hooks return `allow`, `deny`, `ask` or `defer`; a `PermissionRequest` hook can answer a prompt. The docs say a Bash rule "isn't a security boundary" [S2] | Remote Control forwards permission prompts to claude.ai and the Claude mobile app and keeps them "open until you answer them"; push notifications "when actions required". Needs the Mac on [S3] |
| **Claude Code, cloud** | All GitHub traffic goes through Anthropic's GitHub proxy; "your GitHub credentials stay encrypted on Anthropic's servers and never enter a session's VM". The connection is the Claude GitHub App or `/web-setup`, which sends the local `gh` token to the claude.ai account. The proxy **rejects every GraphQL request with 403, whatever the credential**, so `gh pr` and `gh issue` fail and GraphQL-only APIs (Projects v2) are unreachable. It rejects tag pushes and branch deletions and does not limit which branch a push updates. `gh` is pre-installed and reads the placeholder `proxy-injected`, which the proxy replaces. Review-thread replies are "posted using your GitHub account". Who authors commits and opens PRs: **unverified** [S1] | Environment variables in `.env` form: "any command Claude runs can read" them, and so can anyone using the environment. A `GH_TOKEN` set there "passes through to the container unchanged". Network secrets are attached by the agent proxy outside the VM, but **never to GitHub**, which the GitHub proxy authenticates instead [S1] | The repository's committed `.claude/settings.json`: hooks, `deny` and `ask`; its `allow` rules need workspace trust, which a cloud session does not have. Server-managed settings apply; `~/.claude/settings.json` does not [S1] | The web and mobile apps let PA steer a cloud session and pick its mode (mobile offers Accept edits, Plan and Auto). Whether a cloud session's permission prompts can be answered there: **unverified** (#264 records PA's report that it works) [S1] |
| **Codex, local** | Whatever the Mac holds (App keys, Keychain access needs escalation, #144) | Process environment | `approval_policy`: `on-request`, `never`, or a granular table; `untrusted` is no longer supported and `on-failure` is deprecated. `approvals_reviewer = "auto_review"` sends eligible requests to a reviewer agent first. Sandbox modes and permission profiles. Exec-policy rules: `prefix_rule(…, decision = "allow" \| "prompt" \| "forbidden")`, most restrictive wins; project rules load only in a trusted project; rules are "experimental" [S4] | **Unverified**: the docs read do not describe approving a local request from a phone [S4] |
| **Codex, cloud** | "Connect GitHub if prompted"; the App and the identity of branches, commits and PRs: **unverified**. Reviews post as `chatgpt-codex-connector` [S4] | Environment variables are visible to the task. A network secret: "Programs receive a placeholder; the proxy substitutes the real value for allowed destinations", HTTPS on port 443, during setup and tasks. Legacy secrets were available to setup scripts only [S4] | Agent-phase internet off by default (legacy page), or allowlisted domains; HTTP methods can be limited to GET, HEAD and OPTIONS [S4] | A cloud task runs without interactive approvals |
| **Antigravity, local** (App, IDE, `agy`) | Local git and `gh` credentials: **unverified** (not stated) [S5] | Process environment | Presets Request Review, Auto, Turbo. Rules `action(target)`, Deny > Ask > Allow, unlisted actions Ask; `/permissions` with Project, Shared and Global scopes. Workspace hooks in `.agents/hooks.json`; user and workspace `PreToolUse` hooks "fail open on execution errors" [S5] | Remote Control: the browser dashboard, installable on a phone, sends "push notifications when agents complete tasks or request input"; the host must stay on [S5] |
| **Antigravity, remote agents** (Google-managed cloud; since 2026-11, Google AI Pro and Ultra personal accounts) | "Authorize GitHub with OAuth and select one or more repositories"; identity of commits and PRs: **unverified** [S5] | Network secrets are "never exposed inside your remote environment"; the proxy injects them for allowed hosts. Environment variables are readable by code in the environment [S5] | Separate remote settings, default "Always proceed (Turbo)"; Request Review is sandboxed; Auto is not available remotely. Whether repository hooks load: **unverified** [S5] | How a remote prompt reaches PA's phone: **unverified** [S5] |

Antigravity's remote agents are a cloud session kind that root ADR 0003 did not
know about when it was written; every row of this design covers them.

### GitHub

- **App installation tokens** last one hour. A token can be limited to listed
  repositories (up to 500) and to a subset of the App's permissions [S6].
- **Fine-grained personal access tokens** may have no expiry (`none`). They reach
  only resources of the selected owner; "contributing to repositories where the
  user is an outside or repository collaborator" is listed as a gap, so a second
  account cannot use one on PA's repositories. Editing workflow files needs
  `workflows: write` [S7]. A classic token needs the `workflow` scope for that [S8].
- **Environments** (required reviewers, environment secrets, branch rules): on
  GitHub Free only for public repositories; GitHub Pro adds private ones. Up to
  six required reviewers, one approval suffices; "Prevent self-review"; admin
  bypass can be disallowed [S9]. GitHub Mobile can approve or reject jobs awaiting
  review and sends push notifications for them (changelog of 2021-04-01; today's
  menus unverified) [S10].
- **Rulesets** on private repositories need GitHub Pro, Team or Enterprise
  (stated on the Enterprise Server copy of the page; the github.com page does not
  state it) [S11]. Root ADR 0001 already records that ha-config and
  network-config, private on a Free personal account, do not enforce theirs.
- **`GITHUB_TOKEN`** events start no workflow run, except `workflow_dispatch` and
  `repository_dispatch` [S12].
- **Machine accounts.** GitHub's terms allow one free machine account per person
  besides the personal account, "used exclusively for performing automated
  tasks"; its owner is responsible for it [S13].
- **PA's repositories** (read on 2026-12-14): `pa-agent-kit` is public;
  `ha-config` and `network-config` are private; all three belong to PA's personal
  account.

### What follows from the facts

- **No design gives a Claude Code cloud session GraphQL.** The proxy blocks it for
  every credential. Only a relay on another host would (Option C), at the cost of
  working around a vendor restriction. Every other option needs an approved
  exception for GraphQL-only operations there (see
  [Effects](#effects-on-existing-records)).
- **The vendors keep cloud credentials out of the VM** in two native ways: their
  own GitHub connection (all three), and network secrets (Codex, Antigravity;
  not for GitHub in Claude Code). Both carry a **static** credential. An App
  private key, which must sign a JWT inside the session, cannot use either: in a
  cloud session it can only be a readable environment variable.
- **The vendors' native GitHub features act as the account connected to them.**
  Whatever identity the harness uses, the vendor's own features (Claude Code's
  proxy, PR auto-fix and review replies; Codex's PR flow; Antigravity's push from
  Review Changes) use that connection.
- **GitHub has a native, asynchronous, phone-ready approval that no classifier can
  answer**: a job waiting on an environment's required reviewer. It holds the
  credential until PA approves, needs no Mac, and binds the approval to one run.
  On Free it is available only in a public repository.
- **Client permission rules are early warnings, not boundaries** (Claude Code's
  own docs; the guard's doc says the same). Where a session holds a credential
  that can do an operation, a rule can ask, but cannot guarantee that PA is asked.

## Decision drivers

- PA's five priorities above, in order.
- The requirements of #298: plain `gh` and native integrations work; one approval
  configuration; client permission systems first, a crutch only where a client
  cannot express a rule; owner operations everywhere; near-zero upkeep.
- Kept from the existing rules: a person merges (until #268's merge policy says
  otherwise); a refusal is final; tokens are never printed, logged or stored by a
  session; an approval is PA's own, not a classifier's ([0005](0005-chat-approval-before-an-unsandboxed-handoff.md));
  each owner operation gets its own approval; private content never goes into a
  public repository.
- #264 and #268 build on whatever credential and approval route this record
  chooses.

## Considered options

Each option settles four things: **custody** (where the keys live and how a
session gets a credential), **identity** (who each client is on GitHub in each
session kind), **approval** (where the policy lives and how each client applies
it) and **owner operations**. Two building blocks are shared by several options
and described once.

### Building block P: one approval policy, rendered into each client

A core file (name to be chosen in implementation, for example
`harness/github-policy.toml`) lists GitHub operation classes and a decision for
each: `allow`, `ask`, `owner` or `deny`. A generator renders it into each client's
own configuration, committed to the repository so that cloud sessions read it:

| Client | Rendered into | `ask` becomes | `deny` becomes |
|---|---|---|---|
| Claude Code | `.claude/settings.json` `permissions.ask` and `permissions.deny` (`allow` is useless in cloud sessions, which lack workspace trust) | `ask` rules | `deny` rules |
| Codex | `.codex/rules/github.rules` | `prefix_rule(…, decision="prompt")` | `decision="forbidden"` |
| Antigravity | the project scope of its permission rules (file location: **unverified**) | Ask rules | Deny rules |
| Every client | `harness/guard` | only what a client cannot express: content-dependent rules such as ADR 0006's cross-repository contents writes, and release drafts | the guard's existing denials |

`./dev check` fails when a rendered file drifts from the policy. Where nobody can
answer a prompt (a Codex cloud task, an Antigravity remote agent in Turbo, an
unattended Claude Code session), `ask` must not turn into `allow`: the session
files the request on GitHub instead (block O, or a follow-up issue assigned to PA),
which is #264's queue. Claude Code's `permissions.denyInsteadOfPrompting` [S2]
gives the same fail-closed answer natively for unattended runs.

### Building block O: the owner gate, a GitHub Actions environment

A workflow (`owner-operation.yml`) runs one **catalogued** owner operation per run:

1. The agent starts it with `workflow_dispatch` (REST, so it works through Claude
   Code's proxy), naming one operation from the catalog and its arguments (a
   repository, a PR or issue number, a tag, a draft's digest).
2. A first job checks the request against the policy's `owner` class and writes
   the exact operation into the run summary, without private content.
3. A second job uses the environment `owner`: PA is the required reviewer, admin
   bypass is disallowed, only `main`'s workflow file may deploy to it. Its
   environment secrets hold the owner credentials (PA's owner token; the upstream
   posting token of `/dev-file-upstream`). GitHub releases them only after PA
   approves, on the web or in GitHub Mobile.
4. The agent assigns PA on the tracking issue (`assignee:@me`, #268's queue) and
   reads the result back.

One run is one operation and one approval, so #223's "one yes per mutation" and
the review guideline "each owner action gets its own approval" hold, and
neither a classifier nor the session can approve it ([0005](0005-chat-approval-before-an-unsandboxed-handoff.md)).
The Keychain prompt disappears as the owner's second step: the environment
approval replaces both the chat yes and the Keychain **Allow**.

Constraint: on GitHub Free, environments exist only in public repositories. The
gate can live in public `pa-agent-kit` and act on every repository, but its run
summaries are public, so the catalog takes identifiers only, never private
content. With GitHub Pro the gate can move to a private repository.

### Option A: vendor-native, as PA

- **Custody.** No harness keys. Cloud sessions use each vendor's GitHub connection
  (credentials outside the VM). Locally, `gh` is logged in as PA with a
  fine-grained token covering PA's repositories.
- **Identity.** PA everywhere; the vendors' labels ("from Claude Code") where they
  add them. The three App bots leave the sessions.
- **Approval.** Block P. Owner operations become `ask` rules, since the session
  already holds PA's credential.
- **Owner operations.** Run directly with PA's credential, after an `ask`.
- **Infrastructure and upkeep.** None beyond one token; renew it when it expires.
- **Changes.** AGENTS.md drops "act as your own bot identity" and the wrapper;
  the review guidelines lose the one-repository and separate-prompt checks; the
  "agents act as bots, a person merges" model of root ADRs 0001 and 0002 loses
  its meaning, because an agent's PR is authored by PA and PA cannot approve it
  as code owner: every merge needs ADR 0002's admin bypass.
- **#264 and #268.** Asynchronous approval exists only where a client offers it
  (Remote Control, with the Mac on); unattended `ask` has no route. #268's
  distinct machine identity for acceptance is not possible from sessions.
- **Residual risks.** PA's own credential, with every power PA has, is readable
  by every local session and usable by every cloud session; only client rules,
  which are not a boundary, stand between an agent and a merge, a settings change
  or a deletion. Private repositories enforce no ruleset on Free.

### Option B: own App bots everywhere, keys in each environment

- **Custody.** Locally, the Keychain as today. In cloud sessions, each client's
  App private key as an environment variable of the vendor's cloud environment
  (the only place a JWT signer can read it, as shown above). The credential layer
  (`github_credentials.py`, `gh-token.sh`) gains an environment backend.
- **Identity.** `folotp-claude[bot]`, `folotp-codex[bot]`, `folotp-antigravity[bot]`
  for everything the harness runs. The vendors' native features still act as the
  connected account (PA), so a cloud session shows two identities.
- **Approval.** Block P. Plain `gh` works through a `gh` shim, placed first on
  `PATH` by a `SessionStart` hook (`CLAUDE_ENV_FILE`), Codex's shell environment
  policy and the cloud setup scripts, which mints a token per call through the
  wrapper. The shim and the wrapper need a guard review (#254, option 2).
- **Owner operations.** Block O, dispatched with `repository_dispatch` (the App
  baseline has no Actions write; the permission `repository_dispatch` needs from
  an App is **unverified**, secondary sources say Contents write), or with
  Actions write added to the baseline.
- **Infrastructure and upkeep.** Three App keys copied into up to three vendor
  environments each, rotated in every copy; the wrapper, the shim and their tests
  kept; the gate workflow.
- **Changes.** AGENTS.md keeps the bot rule and the wrapper; the review guidelines
  replace "one repository" with "PA's repositories" and keep a separate approval
  per owner operation; ADR 0001's "No new credentials" is amended.
- **#264 and #268.** Block O and follow-up issues give both an asynchronous route;
  per-client bots keep #268's acceptor distinct from the claimant.
- **Residual risks.** A long-lived App private key is readable inside every cloud
  VM and can mint tokens for every installed repository until rotated; a prompt
  injection that reaches it can exfiltrate it to GitHub itself. Whether a push with
  the bot's own token passes Claude Code's proxy is **unverified**. GraphQL stays
  blocked in Claude Code cloud sessions.

### Option C: a token broker

- **Custody.** A free-tier serverless function (for example Cloudflare Workers)
  holds the App keys and the owner credential as its own secrets. A session holds
  only a broker credential: the Keychain locally, a network secret in every cloud
  kind (the broker's host is not GitHub, so Claude Code's network secrets apply
  too). The broker mints scoped one-hour bot tokens on request.
- **Identity.** The per-client bots, as in B.
- **Approval.** Enforced inside the broker, which reads block P's policy: the one
  place every client and session kind passes through. Client rules become a
  courtesy layer.
- **Owner operations.** The broker holds them until PA approves (an issue comment
  by PA, or a push notification service), then runs them with the owner
  credential. It can also relay GraphQL for Claude Code cloud sessions.
- **Infrastructure and upkeep.** A security-critical service written and
  maintained by agents: its code, a platform account, its secrets, its logs, its
  availability; PA reviews its changes. This is the largest upkeep of all options.
- **Changes.** AGENTS.md replaces the wrapper with the broker client; the review
  guidelines gain the broker's policy and code as P0 surfaces.
- **#264 and #268.** The best fit on paper: one queue, one policy, server-side.
- **Residual risks.** The broker is a new single point of compromise holding
  every key; relaying GraphQL works around a restriction Anthropic set on purpose;
  a short-lived token still enters the VM after each mint.

### Option D: one agent account through native connections, and an Actions owner gate

- **Custody.** A GitHub machine account (name to be chosen; placeholder
  `<agent-account>`) is a collaborator with the **write** role on PA's
  repositories, so GitHub caps what it can do whatever its token says: no
  settings, no secrets, no Apps, no rulesets. Its credential is a classic token
  with `repo` and without `workflow` (a fine-grained token cannot reach another
  account's repositories). It reaches sessions natively:
  - local, every client: `gh auth login` as the machine account, so plain `gh`
    and git work with no wrapper;
  - Claude Code cloud: the claude.ai GitHub connection as the machine account
    (`/web-setup` with its `gh` token, or the Claude App authorized by it); the
    credential stays outside the VM;
  - Codex cloud: the ChatGPT GitHub connection as the machine account, and the
    same token as a network secret for `api.github.com` and `github.com`, so `gh`
    inside the task works without seeing it;
  - Antigravity remote agents: the GitHub OAuth connection as the machine account,
    and the same network secret.
- **Identity.** The machine account for every agent session, in every client and
  session kind; the vendors' native features act as it too, because it is the
  connected account. The three App bots leave the sessions and stay for Actions
  roles: the triage writer, and the distinct acceptor of #268. Per-client
  provenance moves from the login to the commit trailers and PR footers the
  clients already write. Codex reviews stay `chatgpt-codex-connector[bot]`.
- **Approval.** Block P for everything configurable; block O for owner operations.
- **Owner operations.** Block O, dispatched with `workflow_dispatch` (the write
  role allows it). Workflow-file pushes go through it too: the agent pushes its
  branch with the workflow change staged outside `.github/workflows/`, and the
  gate moves it with the owner credential (question 3 offers the alternative).
  Tag pushes, upstream publication (#265) and the remaining owner commands of
  #223 become catalog entries. Cross-repository issue links (#223's example) no
  longer need the owner token: one account covers both repositories.
- **Infrastructure and upkeep.** One machine account (PA's email alias, 2FA), one
  token to renew, each vendor connection authorized once, the gate workflow and
  its environment. No wrapper, shim or broker for routine work. A new repository
  gets the collaborator invitation from the settings baseline (`tools/new-repo/`).
- **Changes.** See [Effects on existing records](#effects-on-existing-records).
- **#264 and #268.** Block O is #264's blocking approval (a pending run waits for
  PA, who answers from GitHub Mobile with the Mac off); follow-ups are issues
  assigned to PA. #268 keeps a distinct App identity for acceptance, and a later
  merge policy can let the machine account merge behind rulesets.
- **Residual risks.** The machine account's token is long-lived: locally it sits in
  `gh`'s store, readable by local sessions like today's App keys; in the cloud it
  stays outside the VMs. A leak gives write access to PA's repositories until PA
  revokes it. On Free, ha-config and network-config enforce no ruleset, so the
  account can push to `main` or merge there; the guard and the `pre-push` hook stay
  early warnings, as for today's bots. GraphQL stays blocked in Claude Code cloud
  sessions. One identity for three clients: GitHub's own views no longer show
  which client acted.

### Status quo, for reference

Keychain keys, per-client bots locally, nothing in cloud sessions, `gh` logged out,
the owner token behind a Keychain prompt. It fails priority 1 in every cloud
session and keeps #254.

## Scoring against PA's priorities

`++` strong, `+` good, `0` neutral, `−` weak, `−−` fails the priority.

| Option | 1 Full access | 2 Simplicity | 3 Native | 4 Security | 5 Own identity |
|---|---|---|---|---|---|
| Status quo | −− | − | −− | + | ++ |
| A Vendor-native, as PA | + (no GraphQL in Claude Code cloud) | ++ | ++ | −− | −− |
| B Own bots, keys in environments | + (no GraphQL in Claude Code cloud; proxy push unverified) | − | − | − | + (native features still as PA) |
| C Token broker | ++ (GraphQL relayed) | −− | − | + | ++ |
| **D Agent account and owner gate** | **+ (no GraphQL in Claude Code cloud)** | **+** | **++** | **+ (`++` with GitHub Pro)** | **0** |

## Decision outcome

**Proposed: Option D, with building blocks P and O.** PA decides; nothing is
implemented before PA answers the [questions](#questions-for-pa).

Why, in PA's order:

1. **Full access.** Every client and session kind has a GitHub credential, local
   or cloud, Mac on or off, and the vendors' own features work because they act
   as the same account. The one hole, GraphQL in Claude Code cloud sessions, is
   the vendor's and no option but C removes it.
2. **Simplicity.** One identity, one token, one gate, one policy file. Plain `gh`
   is the path; the wrapper, the shim and the Keychain items leave the sessions.
   A is simpler still, but only by giving up security and the review model.
3. **Native features.** `gh`, the vendors' connections and network secrets,
   GitHub's collaborator roles, environments, Mobile approvals and the clients'
   own permission rules carry the design; the guard keeps only what they cannot
   express.
4. **Security.** In the cloud the credential never enters a VM; GitHub's role
   caps what it can do; the owner credential exists only as an environment secret
   behind PA's approval. GitHub Pro would make rulesets enforce on the private
   repositories too.
5. **Own identity.** An identity PA owns, not a vendor's, but one for all
   clients instead of one per client. Option B keeps per-client bots at the cost
   of readable private keys in every cloud VM and two identities per session.

### Identity in each client and session kind (Option D)

| | Agent work | Vendor's native GitHub features | Owner operations | Actions roles |
|---|---|---|---|---|
| Claude Code, local | `<agent-account>` | `<agent-account>` (local `gh`) | PA, through the gate | — |
| Claude Code, cloud | `<agent-account>` (proxy) | `<agent-account>` | PA, through the gate | — |
| Codex, local | `<agent-account>` | `<agent-account>` | PA, through the gate | — |
| Codex, cloud | `<agent-account>` (connection and network secret) | `<agent-account>`; reviews as `chatgpt-codex-connector[bot]` | PA, through the gate | — |
| Antigravity, local | `<agent-account>` | `<agent-account>` | PA, through the gate | — |
| Antigravity, remote | `<agent-account>` (OAuth and network secret) | `<agent-account>` | PA, through the gate | — |
| GitHub Actions | — | — | the gate's job | `folotp-*` Apps (triage writer, #268 acceptor) and `github-actions[bot]` |

### A default policy to start from

PA edits this in question 4. Classes, not commands: the renderer produces each
client's patterns.

| Class | Examples | Decision |
|---|---|---|
| Read | any read, any of PA's repositories or a public one | allow |
| Issue work | create, comment, label, link issues in PA's repositories (ADR 0006) | allow |
| Branch and PR work in the current repository | push a feature branch, open a draft PR, comment, request review | allow |
| Contents writes to another repository | push or PR elsewhere (ADR 0006, decision 3) | deny (guard) |
| Merge, mark ready, push to `main`, force push, delete a remote branch | | deny (until #268's merge policy) |
| Close or delete issues and PRs not opened by the agent | | ask |
| Workflow-file change, tag push, release publication, upstream post, other owner commands | | owner (gate) |
| Settings, rulesets, secrets, Apps, repository creation or deletion | | deny: PA does these |

### Effects on existing records

- **AGENTS.md shared block** (`harness/templates/AGENTS.shared.md`): "commit, push
  and open PRs as your own bot identity" becomes "as the agent account, never as
  PA"; the `github-read` and `gh-token.sh` bot paragraphs become "plain `gh`; run
  `gh auth status` to confirm the agent account"; the Codex Keychain recipe and the
  bot scope check go; "/dev-run-with-owner-token" becomes the gate's command. Kept:
  a person merges, never print or store a token, a refusal is final, contents writes
  stay in the current repository.
- **Harness review guidelines** (shared): add as P0 or P1 "a session gains a
  credential that can perform an owner operation" and "the owner gate loses its
  required reviewer, its admin-bypass block or its branch rule".
- **Workshop review guidelines**: "each token stays limited to one repository"
  becomes "the agent account holds the write role on PA's repositories only and
  no `workflow` scope; owner credentials exist only as secrets of the gate's
  environment"; "each owner action still gets a separate prompt" becomes "each
  owner operation is one gate run and one approval".
- **Root ADR 0003**: rows X1 and X2 are removed; a new approved exception is
  proposed: GraphQL-only operations are unavailable in Claude Code cloud sessions
  (the triage reader's GraphQL operations, `gh pr` and `gh issue`); there, use REST
  (`gh api`) or run the operation in Actions; exit condition: Anthropic's proxy
  allows GraphQL. Antigravity remote agents join the cloud session kind.
- **Harness ADR 0001**: "No new credentials" (PA, 2026-12-08; Appendix A, 45) is
  amended to add the agent account and the gate's environment secrets; "Where
  loops run" names the agent account in cloud sessions instead of the official
  Claude App.
- **Harness ADR 0006**: decisions 2 to 6 stand; decision 1's reader credential
  becomes the session's own GitHub credential. #267's "no new token kinds" was a
  constraint of that issue, which this record lifts at PA's request in #298.
- **Harness ADR 0005**: unchanged for local handoffs; the gate extends its
  principle (PA's own approval) to owner operations.
- **Harness ADR 0004**: unchanged; `git-prune-merged.sh` reads through the
  session's credential instead of the bot wrapper.
- **Root ADRs 0001 and 0002**: unchanged. Agent PRs keep a non-PA author, so PA's
  code-owner approval still works. With GitHub Pro, 0001's note that the private
  repositories do not enforce their rulesets is lifted.

## Probes before acceptance

Run by the #262 method: a local session writes the steps on #298, a cloud session
of each client runs them and posts the raw results.

| ID | Probe | Option it tests |
|---|---|---|
| G1 | Claude Code cloud, GitHub connected as a collaborator machine account: who authors a commit, a push and a PR; whether the Claude App's user authorization covers a collaborator's access to PA's private repositories | D |
| G2 | Claude Code cloud: a push with a token the session supplies, through the proxy | B |
| G3 | Codex cloud: identity of a task's branch and PR; `gh api` with a network secret for `api.github.com`; push over HTTPS with the network secret | D |
| G4 | Antigravity remote agent: identity of a push; `gh` with a network secret; whether `.agents/hooks.json` and project permission rules load | D, P |
| G5 | Codex local: `gh` reads its stored login inside the Codex sandbox, or needs `GH_TOKEN` from the shell environment policy (#144) | D |
| G6 | `/steward` and `/ship` with a logged-in `gh`, locally and in a Claude Code cloud session (GraphQL) | D, #254 |
| G7 | A Claude Code cloud session's permission prompt answered from the web and from the mobile app | P, #264 |
| G8 | A pending environment approval answered from GitHub Mobile today | O |
| G9 | Where Antigravity stores project permission rules, and whether a file in the repository sets them | P |

## Questions for PA

1. **Identity.** Option D (one agent account for every client, no private key in
   any VM) or Option B (per-client App bots, private keys readable in cloud VMs,
   vendor features still as PA)?
2. **GitHub Pro** (about USD 4 a month): rulesets enforced and environments
   available on ha-config and network-config, and the gate in a private
   repository. Without it, the gate lives in public `pa-agent-kit` with
   identifier-only summaries, and the private repositories keep no server-side
   protection.
3. **Workflow files.** Every workflow change through the gate (default), or the
   `workflow` scope for the agent account, accepting that a pushed workflow on a
   branch runs with the repository's non-environment secrets?
4. **Policy.** Accept, or edit, the default policy above.
5. **GraphQL in Claude Code cloud sessions.** Approve the exception, or ask for a
   relay (Option C's piece alone)?
6. **Vendor connections.** Connect claude.ai, ChatGPT and Antigravity to GitHub as
   the agent account? PA's own use of those connections would then act as it.
7. **Owner credential.** A fine-grained token of PA's for the gate's environment:
   which permissions (Contents, Workflows, Administration for tags, Issues), which
   expiry?
8. **Local fast path.** Keep the Keychain owner flow locally beside the gate, or
   one path only (recommended: one path)?

## Implementation outline

Candidate sub-issues of #298, not created yet; order matters.

1. **Probes G1 to G9** (cloud sessions of each client; results on #298).
2. **Agent account** (PA's owner steps): the account, 2FA, collaborator invitations,
   the token, each vendor connection, the network secrets; the settings baseline
   invites the account on new repositories.
3. **Policy and renderers** (block P): the policy file, the three renderers, the drift
   check in `./dev check`, the guard trimmed to what clients cannot express, tests.
4. **Owner gate** (block O): the workflow, the environment, the catalog, a
   `dev-owner-operation-run` skill replacing `/dev-run-with-owner-token`, and the
   owner lines of `/dev-plugin-release`, `/dev-harness-release`,
   `/dev-merge-dependabot-prs` and `/dev-file-upstream` (#223, #265).
5. **Credential path**: `github-read` and the helpers on the session's credential;
   the bot modes of `gh-token.sh` retired from sessions; `scripts/cloud-env-setup.sh`
   and the cloud docs per client (#259).
6. **Actions identities**: App keys as Actions secrets for the triage writer and
   #268's acceptor.
7. **Docs and records**: the AGENTS.md shared block, both review guidelines,
   `harness/gh-token.md` (renamed for GitHub access), `docs/harness-core.md`,
   `README.md`; root ADR 0003's rows; the amendments above.
8. **Evidence**: every operation of `harness/gh-token.md` and every GitHub skill, in a
   local and a cloud session of each client, posted on #298.

## Sources

Read on 2026-12-14. Codex's `developers.openai.com` pages redirect to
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
  <https://antigravity.google/changelog> (remote agents from App 2.29.0,
  2026-11-03).
- [S6] GitHub, installation access tokens:
  <https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app>.
- [S7] GitHub, personal access tokens:
  <https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens>.
- [S8] GitHub, OAuth scopes (`workflow`):
  <https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps>.
- [S9] GitHub, managing environments:
  <https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments>;
  reviewing deployments:
  <https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments>.
- [S10] GitHub changelog, reviewing deployments on GitHub Mobile (2021-04-01):
  <https://github.blog/changelog/2021-04-01-reviewing-deployments-on-github-mobile>.
- [S11] GitHub, rulesets: <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets>;
  plan availability as stated on the Enterprise Server copy:
  <https://docs.github.com/en/enterprise-server@3.21/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets>.
- [S12] GitHub, `GITHUB_TOKEN`: <https://docs.github.com/en/actions/concepts/security/github_token>.
- [S13] GitHub Terms of Service, account requirements:
  <https://docs.github.com/en/site-policy/github-terms/github-terms-of-service>.
