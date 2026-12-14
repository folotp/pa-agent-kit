# 0007 — GitHub access, identities and approvals in every client and session kind

- **Status:** Proposed (PA's decisions and the probe results of 2026-12-14 recorded
  below; awaiting PA's acceptance)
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
  - Review-thread replies are "posted using your GitHub account". PRs and API
    calls act as the connected account; commits carry `Claude
    <noreply@anthropic.com>`; only the repositories attached to the session are
    reachable (probe G1).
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
  "experimental". Approving a local request from a phone: **unverified** [S4]. The
  default sandbox has no network (probe G5).
- **Cloud.** "Connect GitHub if prompted"; reviews post as
  `chatgpt-codex-connector`. API calls act as the connected account; the task
  view's Commit and Push buttons commit as the ChatGPT user's own GitHub identity,
  and it offers no Create PR button (probe G3).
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
  harness's own use is in [`harness/gh-token.md`](../../gh-token.md).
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
  ruleset lets only PA create `*/v*` tags ([`docs/protected-main.md`](../../../docs/protected-main.md)).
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
  docs say so of Bash rules, and the guard's doc of the guard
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

A core policy file (name chosen in implementation, for example
`harness/github-policy.toml`) gives each GitHub operation class one decision:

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
| Antigravity | the project scope of its rules (location **unverified**, probe G9) | Ask rule | Deny rule |

- GitHub carries what it can enforce itself: a `deny` that the collaborator level or
  a ruleset already refuses is not rendered.
- The guard keeps only what neither a client rule nor GitHub can express: the
  content-dependent rules, such as ADR 0006's cross-repository contents writes, the
  release-draft rules, and writes to repositories PA does not own.
- `./dev check` fails when a rendered file drifts from the policy.
- Where nobody can answer a prompt (a Codex cloud task, an Antigravity remote agent
  in Turbo, an unattended Claude Code run), `ask` never becomes `allow`: the agent
  comments the request on the issue and assigns PA, which is #264's queue.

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
3. **No owner token.** The harness holds no credential of PA's: owner mode of
   `gh-token.sh`, its Keychain item and `/dev-run-with-owner-token` go.
4. **Workflow-file changes are `ask`.** The agent account's token carries the
   `workflow` scope.
5. **Upstream posts are PA's own.** The agent prepares the draft and its target
   (`/dev-file-upstream`'s preview and digest); PA posts it from a pre-filled
   new-issue link, or pastes the prepared text into GitHub's form for a comment or
   a discussion, where pre-filling is not documented. The agent then reads PA's post
   back, records the permalink and posts the tracker backlink. This settles #265 in
   every session kind.
6. **Release tags from a pre-filled release link** where the agent cannot create
   them: the release skills hand PA a link with the tag, target, title and notes,
   which PA publishes on the web or a phone. Decision 13 makes this the fallback.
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
10. **The upstream posting token goes too** (`github-upstream-token`): every upstream
    post is PA's own act (decision 5), so the harness holds no credential of PA's.
11. **Codex cloud agents commit and push with git, as `folotp-agent`**, never through
    the task view's Commit and Push buttons, which committed as PA.
12. **An `ask` that cannot be asked is queued to PA**: in a Claude Code cloud session
    where a committed `ask` rule does not prompt, as in every unattended session, the
    agent comments the request on the issue and assigns PA instead of running it.
13. **Release tags and releases are `ask`**: after PA's yes, the agent creates the tag
    and publishes the release itself. Where it cannot ask (decision 12) it queues the
    request with the pre-filled release link of decision 6. This needs two changes,
    each PA's or reviewed: `pa-agent-kit`'s `release-tags` ruleset must let the agent
    account create `*/v*` tags (today only PA can; whether a personal repository's
    ruleset accepts a collaborator or the write role as bypass actor is
    **unverified**: if it cannot, tags stay on the link of decision 6), and the guard's
    refusal of a non-draft release becomes an `ask` rule. Claude Code cloud's proxy
    refuses tag pushes, so there the tag comes from the release API, not `git push`.

### Identity

In every client and session kind, the agent account does the agent's work, and the
vendors' native features act as it too, because it is the connected account; Codex
reviews stay `chatgpt-codex-connector[bot]`. Releases are the agent's after PA's yes
(decision 13); upstream posts are PA's, from links. The three `folotp-*` Apps leave the sessions and keep the Actions roles:
the triage writer and #268's distinct acceptor.

Agents stay distinct from PA: everything they do shows as the agent account, never
`folotp`, so PA's code-owner approval of agent PRs keeps working. What GitHub's views
no longer show is which client acted; commit trailers and PR footers keep it.

**The commit author must be set in every client and session kind.** The probes
showed that the vendors stamp their own: Claude Code cloud commits as
`Claude <noreply@anthropic.com>` (G1), and Codex cloud's Commit and Push buttons
commit as PA (G3). Each client's session environment therefore sets
`GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME` and
`GIT_COMMITTER_EMAIL` to the agent account and its noreply address: the Claude Code
settings' `env` (local and cloud), Codex's shell environment policy and its cloud
environment's variables or setup script, and Antigravity's equivalent. Environment
variables, because the agent sandbox refuses writes to `.git/config` (G6). An agent
commit then never carries PA's identity.

### `/steward` and the guard

Claude Code's `/steward` (and `/ship`, which watches the same way) refuses to start in
a checkout whose `.claude/settings.json` sets a `PreToolUse` or `PermissionRequest`
hook on shell commands, skills, its timer, or messages and questions to the user:
such a hook could answer "allow" or change a call while nobody watches (G6, message
of 2026-12-14). Every repository that uses the harness core has exactly such a hook,
`harness/guard`. Narrowing the guard's matcher to leave Bash out would remove its
shell refusals (merges, force pushes, pushes to `main`), a protection loss the review
guidelines rank P0; moving those refusals to `permissions.deny` rules would keep
`/steward` running but lose the guard's parsing in Claude Code only, a client
difference, and is unverified.

PA chose (2026-12-14) to keep the guard and do without `/steward` and `/ship` in
local sessions. In cloud sessions, the platform's own PR subscription starts when the
session opens a PR and follows CI, reviews and conflicts until it closes, which is
`/steward`'s job (G1; `/steward` itself does not exist there). A local watcher under
the guard (#254, option 1) stays possible later. `/steward` also needs the PR's head
branch checked out in the session's directory and refuses a PR authored by another
account than `gh`'s.

### Initial policy content

Accepted by PA on 2026-12-14, with release tags and releases moved to `ask`; once
implemented, the policy file is the single copy. Rows
already decided elsewhere stay as decided: reads and issue work across PA's
repositories, and the guard's refusal of contents writes to another repository
([0006](0006-cross-repository-issue-work-and-reads.md), decisions 1 to 3).

| Class | Decision |
|---|---|
| Push a feature branch, open a draft PR, comment or request review in the current repository | allow |
| Change a file under `.github/workflows/` | ask |
| Close or delete an issue or PR the agent did not open | ask |
| Merge, mark ready, push to `main`, force push, delete a remote branch | deny, until #268's merge policy |
| Create a release tag, create or publish a release | ask (decision 13) |
| Post or comment in a repository PA does not own | pa |
| Settings, rulesets, secrets, Apps, collaborators, repository deletion | deny; the collaborator level already refuses most, and PA does them |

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
- PA's own acts (upstream posts, and releases the agent cannot ask about) take one
  tap on a prepared link, from any device; #264's queue is an issue assigned to PA.

### Negative consequences and accepted trade-offs

- The agent account's token is long-lived and carries `repo` and `workflow`. Locally
  it sits in `gh`'s store, readable by local sessions as today's App keys are; a leak
  gives read and write access to PA's repositories until PA revokes it.
- A workflow the agent pushes to a branch runs before PA reviews it, with the
  repository's secrets. On public `pa-agent-kit`, moving those secrets into
  environments restricted to `main` (free there) prevents that; on the private
  repositories nothing does, as no environment exists there on Free.
- On the private repositories the agent account can push to `main` or merge, as
  today's bots can; the guard and the `pre-push` hook stay early warnings.
- GraphQL-only operations stay unavailable in Claude Code cloud sessions.
- A Claude Code cloud session reaches only the repositories attached to it; reading
  or writing issues in another one needs it attached at the start or through the
  session's `add_repo` (G1).
- Codex's default local sandbox has no network: plain `gh` needs network access to
  `api.github.com` and `github.com` in Codex's permission profile, or one escalation
  per call (G5).
- `/steward` and `/ship` do not run in local Claude Code sessions (decision 8).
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
  accepts a repository whose hook only denies. Antigravity remote agents join the
  cloud session kind; PA's plan does not include them (G4).
- **Harness ADR 0001** (Proposed, edited in place): "No new credentials" (Appendix
  A, row 45) gains the agent account's token and loses the owner token; "Where loops
  run" names the agent account in cloud sessions.
- **Harness ADR 0006** (Proposed, edited in place): decision 1's reader uses the
  session's own credential. #267's "no new token kinds" was that issue's
  constraint; #298 lifts it.
- **Harness ADRs 0004 and 0005**: unchanged.
- **Root ADRs 0001 and 0002**: unchanged by this record; #268's merge-policy ADR
  amends them along the path above. `docs/protected-main.md`'s "PA tags" rule
  (session 25) changes with decision 13, if the `release-tags` ruleset can admit the
  agent account.
- **AGENTS.md shared block** (`harness/templates/AGENTS.shared.md`): "as your own
  bot identity" becomes "as the agent account"; the `github-read`, `gh-token.sh`,
  owner and Codex Keychain paragraphs become "plain `gh`, after `gh auth status`
  shows the agent account"; "/dev-run-with-owner-token" and the owner-operation
  escalations go.
- **Harness review guidelines**: add as P0 or P1 "a session or an automation gains a
  credential of PA's", "the agent account's token gains a write or admin scope beyond
  `repo` and `workflow`", and "the guard's Claude Code matcher stops covering shell
  commands" (the trade-off of decision 8).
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
- **Owner operations**: the Apps' [baseline](../../gh-token.md#app-permission-baseline)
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
  passes Claude Code's proxy is **unverified** (probe G2).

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
- **Approval**: block P. Release tags and releases are `ask` (decision 13); upstream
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

Run on 2026-12-14 by the #262 method, with the agent account `folotp-agent`
(collaborator on `pa-agent-kit`, `ha-config`, `network-config` and `test-repo`) and
`gh` signed in as it on the Mac. Writes went to `test-repo`. The raw results are on
#298.

| ID | Where | Result |
|---|---|---|
| — | Claude Code, local | `gh` signed in as `folotp-agent` through the keyring, readable inside Claude Code's Bash sandbox; push on all four repositories, no maintain or admin; GraphQL and `gh pr list` work. Git already routed github.com credentials to `gh`, so a local push authenticates as the agent account |
| G1 | Claude Code cloud, connected through `/web-setup` | The API and a draft PR act as `folotp-agent`; `GH_TOKEN` is the `proxy-injected` placeholder; GraphQL refused (403); another private repository refused until attached ("not enabled for this session"); the commit author is `Claude <noreply@anthropic.com>` |
| G3 | Codex cloud, connected as `folotp-agent`, token as an HTTP secret | API, GraphQL and another private repository work as `folotp-agent`; the session posted its results on #298 itself; a PR opened through the REST API is the agent's. Codex's Commit and Push buttons (no Create PR button) commit as PA (`folotp`, PA's personal address) |
| G4 | Antigravity remote agents | Not on PA's plan; not used |
| G5 | Codex local | The default sandbox has no network (DNS fails); escalated, plain `gh` reads as `folotp-agent`, another private repository included |
| G6 | Claude Code local | `/steward` refuses: the guard hook in `.claude/settings.json` (see [`/steward` and the guard](#steward-and-the-guard)), the head branch not checked out in the session's directory, or a PR authored by another account. Writing `.git/config` is refused by the sandbox. In the cloud, `/steward` does not exist; the platform's PR subscription does its job |
| G7 | Claude Code cloud, Accept Edits | `touch` ran with no prompt: without an `ask` rule, the cloud session does not ask. Whether a prompt from a committed `ask` rule reaches the phone moves to the policy work |
| G10 | Phone | The pre-filled release and issue links (a 3,000-character body) opened with every field filled |
| G2, G9 | — | G2 not needed (D holds); G9 with the policy work |

**Settled after the probes** (PA, 2026-12-14; decisions 10 to 12). Two still need a
probe before the step that depends on them, with the rule already decided:

1. **Codex cloud commits.** A Codex cloud agent commits and pushes with git itself,
   as `folotp-agent`, through the HTTP secret; the task view's Commit and Push buttons
   are not used for agent work (they committed as PA in G3). Probe the git push with
   the credential-path step; G3 did not reach it, as the repository's pre-push check
   stopped it.
2. **`ask` in Claude Code cloud.** If a committed `ask` rule does not make a cloud
   session prompt PA, an `ask` operation there is queued to PA instead: the agent
   does not run it, comments the request on the issue and assigns PA, as an
   unattended session does. Probe it first in the policy work (G7 showed only that
   nothing asks without a rule).
3. **PA's own pushes from the Mac.** Git routes github.com credentials to `gh`, now
   signed in as the agent account, so a terminal push from the Mac authenticates as
   `folotp-agent`. Accepted: PA does not push by hand.

## Implementation outline

Candidate sub-issues of #298, not created yet. Steps on one line can run in
parallel.

1. **Agent account** (PA's steps, instructions given on 2026-12-14): the account,
   2FA, private email, collaborator invitations, the classic token, `gh` signed in
   on the Mac.
2. **Probes** (done 2026-12-14): the claude.ai and ChatGPT connections now act as
   `folotp-agent`, and the token is an HTTP secret of the Codex `test-repo`
   environment. Then acceptance of this record.
3. In parallel, once accepted:
   - **Policy and renderers** (block P): the policy file, the renderers, the drift
     check in `./dev check`, the guard trimmed to what clients and GitHub cannot
     express, tests; then G7 and G9.
   - **Releases and PA's links**: first, whether the `release-tags` ruleset can admit
     the agent account (decision 13); `/dev-plugin-release` and
     `/dev-harness-release` ask, then tag and publish, with the release link as the
     queued fallback; upstream links and read-back in `/dev-file-upstream`
     (#265); owner lines of `/dev-merge-dependabot-prs`; `/dev-run-with-owner-token`
     and owner mode removed (#223).
   - **Actions identities**: App keys as Actions secrets for the triage writer and
     #268's acceptor; `pa-agent-kit`'s secrets moved into environments.
4. **Credential path**: `github-read` and the helpers on the session's credential;
   the bot modes of `gh-token.sh` retired from sessions; the commit author set in
   each client's session environment, cloud ones included; network access to the two
   GitHub hosts in Codex's permission profile; the network secrets;
   `scripts/cloud-env-setup.sh` and the cloud docs per client (#259); the settings
   baseline's invitation.
5. **Docs and records**: the AGENTS.md shared block, both review guidelines,
   `harness/gh-token.md` (renamed for GitHub access), `docs/harness-core.md` (with a
   'Guard' note on why `/steward` and `/ship` refuse the core's repositories),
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
