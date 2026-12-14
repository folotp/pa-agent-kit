# 0007 — GitHub access, identities and approvals in every client and session kind

- **Status:** Proposed
- **Date:** 2026-12-14
- **Deciders:** PA (repository owner)
- **Consulted:** Claude, author of this record (design session for
  [#298](https://github.com/folotp/pa-agent-kit/issues/298))
- **Amends, once accepted:** see [Effects on existing records](#effects-on-existing-records)

This record proposes a design for PA's decision. It changes no code, skill,
setting or test. It recommends [Option D](#option-d-one-agent-account-and-the-owner-gate).
PA answers the [questions](#questions-for-pa) before anything is implemented.

Beyond the template's sections, it carries the dated facts the options rest on,
the probes that must confirm them, PA's questions and an implementation outline,
as #298 asked. The facts are a snapshot: correcting one later is a clarification
of this record, not a new decision.

## Context and problem statement

Every GitHub operation of the harness depends on PA's Mac:

- The agents' App keys and the owner token live in the macOS Keychain
  (`harness/gh-token.sh`, [`harness/gh-token.md`](../../gh-token.md),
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
each owner operation gets its own approval; private content never goes into a
public repository.

Out of scope: parity of restrictions and checks, which #262 tracks.

## Facts this design rests on

From vendor and GitHub documentation read on 2026-12-14 ([Links](#links)).
**Unverified** marks what the documentation does not state; the
[probes](#probes-before-acceptance) check it in real sessions.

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
  - Review-thread replies are "posted using your GitHub account". Who authors
    commits and opens PRs: **unverified**.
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
  "experimental". Approving a local request from a phone: **unverified** [S4].
- **Cloud.** "Connect GitHub if prompted"; the App and the identity of branches,
  commits and PRs: **unverified**; reviews post as `chatgpt-codex-connector`.
  Environment variables are visible to the task. A network secret gives programs
  "a placeholder; the proxy substitutes the real value for allowed destinations"
  (HTTPS, port 443, during setup and tasks). Agent-phase internet access is off by
  default or limited to allowed domains, optionally to GET, HEAD and OPTIONS. A
  cloud task has no interactive approvals [S4].

### Antigravity

- **Local** (App, IDE extensions, `agy`). GitHub credentials: **unverified** (not
  stated). Presets Request Review, Auto, Turbo; rules `action(target)`, where deny
  wins over ask and ask over allow, unlisted actions Ask, with Project, Shared and
  Global scopes in `/permissions`. Workspace hooks in `.agents/hooks.json`; user and workspace
  `PreToolUse` hooks "fail open on execution errors". Remote Control, a browser
  dashboard installable on a phone, sends "push notifications when agents complete
  tasks or request input"; the host must stay on [S5].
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
  harness's own use is in [`harness/gh-token.md`](../../gh-token.md).
- **Fine-grained personal access tokens** may have no expiry, but reach only the
  selected owner's resources: a second account cannot use one on PA's repositories
  as a collaborator. Workflow files need `workflows: write` [S7], or the `workflow`
  scope on a classic token [S8].
- **Environments** (required reviewers, environment secrets, branch rules) exist
  on GitHub Free only for public repositories; GitHub Pro adds private ones. One of
  up to six required reviewers approves; "Prevent self-review"; admin bypass can be
  disallowed [S9]. GitHub Mobile approves or rejects waiting jobs and notifies about
  them (changelog of 2021-04-01; today's menus unverified) [S10].
- **Rulesets** on private repositories need GitHub Pro or above [S11]; root
  [ADR 0001](../../../docs/adr/0001-protect-main-with-a-ruleset.md) records that
  ha-config and network-config enforce none today.
- **`GITHUB_TOKEN`** events start no workflow run, except `workflow_dispatch` and
  `repository_dispatch` [S12].
- **A machine account**: GitHub's terms allow one free machine account per person,
  "used exclusively for performing automated tasks" [S13].
- **PA's repositories**: `pa-agent-kit` is public; `ha-config` and
  `network-config` are private; all belong to PA's personal account.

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
- **A job waiting on an environment's required reviewer is a native, asynchronous
  approval** that works with the Mac off, binds one run, and that no classifier can
  answer. On GitHub Free it exists only in a public repository.
- **Client permission rules are early warnings, not boundaries**: Claude Code's
  docs say so of Bash rules, and the guard's doc of the guard
  ([`docs/harness-core.md`](../../../docs/harness-core.md), 'Guard'). A rule can
  ask PA; it cannot guarantee that a session holding a capable credential asks.

## Considered options

1. **A. Vendor-native, as PA**: PA's own credential everywhere.
2. **B. Own App bots everywhere**: the per-client Apps, with their keys copied into
   each cloud environment.
3. **C. A token broker**: a serverless function holds every key and enforces the
   policy.
4. **D. One agent account and the owner gate**: a machine account through the
   vendors' native connections; owner operations through GitHub environment
   approvals.
5. **Status quo**, for reference.

Each option settles custody (where keys live, how a session gets a credential),
identity, approval and owner operations. B and D share two building blocks.

### Building block P: one approval policy, rendered into each client

A core policy file (name chosen in implementation, for example
`harness/github-policy.toml`) gives each GitHub operation class one decision:
`allow`, `ask`, `owner` or `deny`. It is the single copy of the policy. A
generator renders it into each client's own configuration, committed so that cloud
sessions read it:

| Client | Rendered into | `ask` | `deny` |
|---|---|---|---|
| Claude Code | `.claude/settings.json`, `permissions.ask` and `permissions.deny` | `ask` rule | `deny` rule |
| Codex | `.codex/rules/github.rules` | `prefix_rule(…, decision="prompt")` | `decision="forbidden"` |
| Antigravity | the project scope of its rules (location **unverified**, probe G9) | Ask rule | Deny rule |

- GitHub carries what it can enforce itself: a `deny` that the account's role or a
  ruleset already refuses is not rendered.
- The guard keeps only what neither a client rule nor GitHub can express: the
  content-dependent rules, such as ADR 0006's cross-repository contents writes and
  the release-draft rules.
- `./dev check` fails when a rendered file drifts from the policy.
- Where nobody can answer a prompt (a Codex cloud task, an Antigravity remote agent
  in Turbo, an unattended Claude Code run), `ask` never becomes `allow`: the session
  files the request as a gate run (block O) or as an issue assigned to PA, which is
  #264's queue.

### Building block O: the owner gate

A workflow, `owner-operation.yml`, runs one catalogued owner operation per run:

1. The agent dispatches it (`workflow_dispatch`, REST, so it passes Claude Code's
   proxy) with one catalog entry and its arguments: a repository, a number, a tag,
   a draft's digest.
2. A first job checks the request against the policy's `owner` class and writes
   the exact operation into the run summary, without private content.
3. A second job uses the environment `owner`: PA is the required reviewer, admin
   bypass is off, only `main`'s workflow may deploy. Its secrets (PA's owner token;
   the upstream posting token of `/dev-file-upstream`) are released only after PA
   approves, on the web or in GitHub Mobile.
4. The agent assigns PA on the tracking issue (`assignee:@me`, #268's queue) and
   reads the result back.

One run is one operation and one approval, as #223 and the review guidelines
require; neither a classifier nor the session can approve it. The environment
approval replaces the Keychain prompt and the chat yes. A catalog entry may be a
declared batch (for example a plugin release's tag and publication) only if PA
allows batching (#223 leaves that to PA; question 3).

The gate lives where environments exist: public `pa-agent-kit` on Free, with
identifier-only summaries; a private repository with GitHub Pro.

## Decision outcome

**Proposed: Option D, with building blocks P and O.**

Why, beyond the [scores](#scoring):

- **Full access**: the only remaining gap, GraphQL in Claude Code cloud sessions,
  is the vendor's; only C removes it, at the highest upkeep.
- **Simplicity**: one identity, one token, one gate, one policy file; plain `gh` is
  the path, and the wrapper and Keychain items leave the sessions. A is simpler
  still, but gives up security and PA's code-owner review of agent PRs.
- **Security**: the credential never enters a cloud VM, GitHub's write role caps it
  server-side, and the owner credential exists only behind PA's environment
  approval.
- **Own identity**: owned by PA, not a vendor, but one account for all clients. B
  keeps per-client bots only by putting readable private keys in every cloud VM, and
  its sessions still show PA's identity in the vendors' own features.

**Identity.** In every client and session kind, the agent account does the agent's
work, and the vendors' native features act as it too, because it is the connected
account; Codex reviews stay `chatgpt-codex-connector[bot]`. Owner operations run as
PA, through the gate. The three `folotp-*` Apps leave the sessions and keep the
Actions roles: the triage writer and #268's distinct acceptor.

**Initial policy content.** For question 4; once implemented, the policy file is
the single copy. Rows already decided elsewhere stay as decided: reads and issue
work across PA's repositories, and the guard's refusal of contents writes to another
repository ([0006](0006-cross-repository-issue-work-and-reads.md), decisions 1 to
3).

| Class | Decision |
|---|---|
| Push a feature branch, open a draft PR, comment or request review in the current repository | allow |
| Merge, mark ready, push to `main`, force push, delete a remote branch | deny, until #268's merge policy |
| Close or delete an issue or PR the agent did not open | ask |
| Change a workflow file, push a tag, publish a release, post upstream, any other owner command | owner (gate) |
| Settings, rulesets, secrets, Apps, repository creation or deletion | deny; the write role already refuses these, so nothing is rendered |

### Positive consequences

- Every client and session kind reaches GitHub with the Mac off; plain `gh`,
  `/steward` locally and the vendors' integrations work.
- Owner operations work from every session, approved from PA's phone; #264 gets
  its blocking approval and #268 its queue and acceptor identity.
- No private key or owner credential reaches a cloud VM.

### Negative consequences and accepted trade-offs

- The agent account's token is long-lived. Locally it sits in `gh`'s store, readable
  by local sessions as today's App keys are; a leak gives write access to PA's
  repositories until PA revokes it.
- On GitHub Free, ha-config and network-config enforce no ruleset: the account can
  push to `main` or merge there, as today's bots can; the guard and the `pre-push`
  hook stay early warnings. GitHub Pro removes this.
- GraphQL-only operations stay unavailable in Claude Code cloud sessions.
- GitHub's own views no longer show which client acted; commit trailers and PR
  footers do.
- PA's own use of the vendors' GitHub connections acts as the agent account.

### Effects on existing records

- **Root ADR 0003** (Accepted): rows X1 and X2 are removed, as #298's "Done when"
  states. A record amending 0003 adds one approved exception, scoped to
  GraphQL-only APIs: they are unavailable in Claude Code cloud sessions. Harness
  code uses REST wherever REST exists, in every client, so no other path forks; exit
  condition: Anthropic's proxy allows GraphQL. Antigravity remote agents join the
  cloud session kind.
- **Harness ADR 0001** (Proposed, edited in place): "No new credentials" (Appendix
  A, row 45) gains the agent account and the gate's environment secrets; "Where
  loops run" names the agent account in cloud sessions.
- **Harness ADR 0006** (Proposed, edited in place): decision 1's reader uses the
  session's own credential. #267's "no new token kinds" was that issue's
  constraint; #298 lifts it.
- **Harness ADRs 0004 and 0005**: unchanged; 0005's principle, PA's own approval,
  extends to owner operations through the gate.
- **Root ADRs 0001 and 0002**: unchanged; agent PRs keep a non-PA author, so PA's
  code-owner approval still works.
- **AGENTS.md shared block** (`harness/templates/AGENTS.shared.md`): "as your own
  bot identity" becomes "as the agent account"; the `github-read`, `gh-token.sh`
  and Codex Keychain paragraphs become "plain `gh`, after `gh auth status` shows
  the agent account"; `/dev-run-with-owner-token` becomes the gate's command.
- **Harness review guidelines**: add as P0 or P1 "a session gains a credential that
  can perform an owner operation" and "the owner gate loses its required reviewer,
  its admin-bypass block or its branch rule".
- **Workshop review guidelines**: "each token stays limited to one repository"
  becomes "the agent account holds the write role on PA's repositories only, and
  owner credentials exist only as the gate's environment secrets"; "a separate
  prompt" becomes "one gate run and one approval".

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
| **D Agent account and owner gate** | **+ (no GraphQL)** | **+** | **++** | **+** (`++` with GitHub Pro) | **0** |

### Option A: vendor-native, as PA

- **Custody**: no harness keys. Cloud sessions use each vendor's connection;
  locally `gh` is logged in as PA with a fine-grained token.
- **Identity**: PA everywhere; the Apps leave the sessions.
- **Approval and owner operations**: block P; owner operations become `ask` rules
  and run with PA's credential.
- **Infrastructure and upkeep**: one token to renew.
- **AGENTS.md, guidelines, ADRs**: the bot rule, the wrapper and the one-repository
  and separate-prompt checks go. An agent's PR is authored by PA, who cannot approve
  it as code owner, so every merge needs root ADR 0002's admin bypass.
- **#264 and #268**: asynchronous approval only through Remote Control, with the Mac
  on; no distinct machine identity for #268's acceptance.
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
- **Owner operations**: block O. The Apps cannot dispatch it with their
  [baseline](../../gh-token.md#app-permission-baseline); it needs Actions write
  added, or `repository_dispatch` (the App permission it needs: **unverified**).
- **Infrastructure and upkeep**: three keys in up to three cloud environments each,
  rotated in every copy; the wrapper, the shim and their tests; the gate.
- **AGENTS.md, guidelines, ADRs**: the bot rule and the wrapper stay; "one
  repository" becomes "PA's repositories"; harness ADR 0001's "No new credentials"
  is amended.
- **#264 and #268**: block O and follow-up issues; per-client bots keep #268's
  acceptor distinct.
- **Residual risks**: a long-lived private key, readable in every cloud VM, mints
  tokens for every installed repository until rotated; a prompt injection can
  exfiltrate it through GitHub itself. Whether a push with the bot's own token
  passes Claude Code's proxy is **unverified** (probe G2).

### Option C: a token broker

- **Custody**: a free-tier serverless function (for example Cloudflare Workers)
  holds the App keys and the owner credential. A session holds only a broker
  credential: the Keychain locally, a network secret in every cloud kind (the broker
  is not GitHub, so Claude Code's network secrets apply). The broker mints scoped
  one-hour tokens.
- **Identity**: the per-client bots.
- **Approval**: enforced in the broker, which reads block P's policy; client rules
  become a courtesy layer.
- **Owner operations**: held by the broker until PA approves (a comment by PA or a
  push service), then run with the owner credential. The broker can relay GraphQL.
- **Infrastructure and upkeep**: a security-critical service written and maintained
  by agents, with its platform account, secrets, logs and availability; the largest
  upkeep of all options.
- **AGENTS.md, guidelines, ADRs**: the wrapper becomes the broker client; the
  broker's code and policy become P0 review surfaces.
- **#264 and #268**: the best fit on paper: one queue, one server-side policy.
- **Residual risks**: a new single point of compromise holding every key; the
  GraphQL relay works around a deliberate vendor restriction; a minted token still
  enters the VM.

### Option D: one agent account and the owner gate

- **Custody**: a GitHub machine account (placeholder `<agent-account>`) is a
  collaborator with the **write** role on PA's repositories, so GitHub caps it: no
  settings, secrets, Apps or rulesets. Its credential is a classic token with `repo`
  and without `workflow` (a fine-grained token cannot reach another account's
  repositories). It reaches sessions natively:
  - local, every client: `gh auth login` as the account; plain `gh` and git work
    with no wrapper;
  - Claude Code cloud: the claude.ai GitHub connection as the account
    (`/web-setup`, or the Claude App authorized by it);
  - Codex cloud: the ChatGPT GitHub connection as the account, and its token as a
    network secret for `api.github.com` and `github.com`;
  - Antigravity remote agents: the GitHub OAuth connection as the account, and the
    same network secret.
- **Identity**: as in [Decision outcome](#decision-outcome).
- **Approval**: block P; owner operations through block O, dispatched with
  `workflow_dispatch`, which the write role allows. A workflow-file change goes
  through the gate: the agent stages it outside `.github/workflows/` and the gate
  moves it (question 3 offers the `workflow` scope instead). Tag pushes, upstream
  publication (#265) and #223's owner commands become catalog entries;
  cross-repository issue links no longer need the owner token.
- **Infrastructure and upkeep**: one machine account (an email alias, 2FA), one
  token to renew, each vendor connection authorized once, the gate and its
  environment. The settings baseline (`tools/new-repo/`) invites the account on new
  repositories.
- **AGENTS.md, guidelines, ADRs**: see [Effects](#effects-on-existing-records).
- **#264 and #268**: block O is #264's blocking approval and follow-ups are issues
  assigned to PA; #268 keeps a distinct App identity for acceptance, and its merge
  policy can later let the account merge behind rulesets.
- **Residual risks**: see [Negative consequences](#negative-consequences-and-accepted-trade-offs).

### Status quo

Keychain keys, per-client bots locally, nothing in cloud sessions, `gh` logged out,
the owner token behind a Keychain prompt. It fails priority 1 in every cloud
session and keeps #254.

## Probes before acceptance

By the #262 method: a local session writes the steps on #298, a cloud session of
each client runs them and posts the raw results. Run D's and O's probes first and in
parallel, once the agent account exists (outline, step 1).

| ID | Probe | Gates | When |
|---|---|---|---|
| G1 | Claude Code cloud, connected as the agent account: who authors a commit, a push and a PR; whether the account's collaborator access reaches PA's private repositories | D | first |
| G3 | Codex cloud: identity of a task's branch and PR; `gh api` and an HTTPS push with the token as a network secret | D | first |
| G5 | Codex local: `gh` reads its login inside the Codex sandbox, or needs `GH_TOKEN` from the shell environment policy (#144) | D | first |
| G6 | `/steward` and `/ship` with a logged-in `gh`, locally and in a Claude Code cloud session | D, #254 | first |
| G8 | A pending environment approval answered from GitHub Mobile today | O | first |
| G4 | Antigravity remote agent: identity of a push; `gh` with a network secret; whether `.agents/hooks.json` and project rules load | D, P | after G1 |
| G7 | A Claude Code cloud session's permission prompt answered from the web and from the mobile app | P, #264 | after question 4 |
| G9 | Where Antigravity keeps project permission rules, and whether a repository file sets them | P | after question 4 |
| G2 | Claude Code cloud: a push with a token the session supplies, through the proxy | B | only if D fails |

## Questions for PA

Question 1 is provisional until probes G1, G3 and G5 pass.

1. **Identity.** Option D (one agent account for every client, no private key in any
   VM, the vendors' connections switched to it, GraphQL-only APIs accepted as an
   exception in Claude Code cloud sessions), or Option B (per-client App bots,
   private keys readable in cloud VMs, the vendors' features still as PA)?
2. **GitHub Pro** (about USD 4 a month): rulesets enforced and environments on the
   private repositories, and the gate in a private repository? Without it, the gate
   lives in public `pa-agent-kit` and the private repositories keep no server-side
   protection.
3. **The gate's credentials and batching.** Workflow-file changes through the gate
   (default), or the `workflow` scope for the agent account, accepting that a pushed
   workflow runs on its branch with the repository's non-environment secrets? Which
   permissions and expiry for PA's owner token in the gate? Declared batches for
   fixed sequences such as a plugin release, or one approval per operation?
4. **Policy.** Accept or edit the [initial policy content](#decision-outcome).

The recommendation also replaces the local Keychain owner flow with the gate (one
path); say so if a local fast path should stay.

## Implementation outline

Candidate sub-issues of #298, not created yet. Steps on one line can run in
parallel.

1. **Agent account basics** (PA's owner steps): the account, 2FA, collaborator
   invitations, the token, the vendor connections.
2. **Probes G1, G3, G5, G6, G8**, then G4; answers to the questions.
3. In parallel, once the questions are answered:
   - **Policy and renderers** (block P): the policy file, the renderers, the drift
     check in `./dev check`, the guard trimmed to what clients and GitHub cannot
     express, tests; then G7 and G9.
   - **Owner gate** (block O): the workflow, the environment, the catalog, a
     `dev-owner-operation-run` skill replacing `/dev-run-with-owner-token`, and the
     owner lines of `/dev-plugin-release`, `/dev-harness-release`,
     `/dev-merge-dependabot-prs` and `/dev-file-upstream` (#223, #265).
   - **Actions identities**: App keys as Actions secrets for the triage writer and
     #268's acceptor.
4. **Credential path**: `github-read` and the helpers on the session's credential;
   the bot modes of `gh-token.sh` retired from sessions; the network secrets;
   `scripts/cloud-env-setup.sh` and the cloud docs per client (#259); the settings
   baseline's invitation.
5. **Docs and records**: the AGENTS.md shared block, both review guidelines,
   `harness/gh-token.md` (renamed for GitHub access), `docs/harness-core.md`,
   `README.md`, and the [effects](#effects-on-existing-records) on other records.
6. **Evidence**: every operation of `harness/gh-token.md` and every GitHub skill, in a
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
  <https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments>;
  reviewing deployments:
  <https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments>.
- [S10] GitHub changelog, reviewing deployments on GitHub Mobile (2021-04-01):
  <https://github.blog/changelog/2021-04-01-reviewing-deployments-on-github-mobile>.
- [S11] GitHub, rulesets: <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets>;
  plan availability as stated on the Enterprise Server copy:
  <https://docs.github.com/en/enterprise-server@3.21/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets>.
- [S12] GitHub, `GITHUB_TOKEN`: <https://docs.github.com/en/actions/concepts/security/github_token>.
- [S13] GitHub Terms of Service: <https://docs.github.com/en/site-policy/github-terms/github-terms-of-service>.
