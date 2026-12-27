# PA's Marketplace (`pa-marketplace`)

PA's Marketplace. Hosts plugins for AI agents: Claude through `.claude-plugin/marketplace.json`, and ChatGPT through `.agents/plugins/marketplace.json`, which lists only plugins reviewed as portable. Gemini joins once it supports marketplaces.

## Install

```text
/plugin marketplace add folotp/pa-agent-kit
/plugin install <plugin-name>@pa-marketplace
/reload-plugins
```


Codex: `codex plugin marketplace add folotp/pa-agent-kit`, then `codex plugin add <plugin-name>@pa-marketplace` (only the plugins reviewed as portable are listed). To pin an install to the `stable` tag, see [docs/releases.md](docs/releases.md).

## Plugins

| Plugin | Version | Source | Description |
| --- | --- | --- | --- |
| [`projectionlab`](plugins/projectionlab/) | 0.1.1 | in-repo | Read-only access to ProjectionLab financial plans via the Chrome MCP. |
| [`session-telemetry`](plugins/session-telemetry/) | 0.2.2 | in-repo | Captures a structured snapshot of the current Claude session and appends one NDJSON line to the Organon vault telemetry log via Organon MCP. |
| [`organon`](plugins/organon/) | 1.5.13 | in-repo | Organon vault conventions for Claude — 8 description-triggered skills covering read and write discipline, frontmatter, markdown style, session discipline, Bases, JSON Canvas, and diagramming. |
| [`pa-toolkit`](plugins/pa-toolkit/) | 0.3.4 | in-repo | PA's personal toolkit — decision-gatekeeper agent (triages a proposed change against a domain's decision records, driven by governance profiles in the Organon vault) and six PocketSmith and Rogers skills. |
| [`harness-guard`](plugins/harness-guard/) | 0.2.1 | in-repo | Runs each checkout's own harness guard in Claude Code sessions that do not load the repository's hooks, such as project threads and cloud sessions with several repositories. It holds no rule of its own. |
| [`github-issues`](plugins/github-issues/) | 0.1.0 | in-repo | Every GitHub issue action in PA's repositories through one skill, and the hand-off to PA for repositories PA does not own. For chat clients; a harness repository loads the core's own copy. |

## Plugin sources

Every plugin lives under `plugins/<name>/` of this repository. The Claude catalog lists all of them by relative path, and the Codex catalog lists the reviewed plugins: `"source": "./plugins/<name>"` for Claude Code, `{"source": "local", "path": "./plugins/<name>"}` for Codex. The version lives in the plugin's `plugin.json`; bump it on each meaningful change so users get an Update notification (`/dev-plugin-release <name> <patch|minor|major>`).

**Single source of truth for version.** Per the [official docs](https://code.claude.com/docs/en/plugin-marketplaces#version-resolution-and-release-channels), Claude Code resolves a plugin's version from the first of these set: `version` in `plugin.json` -> `version` in the marketplace entry -> the source's commit SHA. **Don't set `version` in both `plugin.json` and the marketplace entry** — `plugin.json` always wins silently, so a stale duplicate can mask a real bump. This marketplace keeps `version` in `plugin.json` only.

## Releases

A plugin version bump ships to installs following main when it merges. See the [release guide](docs/releases.md) for GitHub releases and the harness.

## Browse by component

| Component | Issues | Pull requests | Releases and updates |
| --- | --- | --- | --- |
| Marketplace | [Open issues](https://github.com/folotp/pa-agent-kit/issues?q=is%3Aissue+is%3Aopen+label%3A%22area%3A+marketplace%22) | [Open PRs](https://github.com/folotp/pa-agent-kit/pulls?q=is%3Apr+is%3Aopen+label%3A%22area%3A+marketplace%22) | [Marketplace changelog](docs/marketplace-changelog.md) |
| Harness core | [Open issues](https://github.com/folotp/pa-agent-kit/issues?q=is%3Aissue+is%3Aopen+label%3A%22area%3A+harness%22) | [Open PRs](https://github.com/folotp/pa-agent-kit/pulls?q=is%3Apr+is%3Aopen+label%3A%22area%3A+harness%22) | [Releases](docs/component-releases.md#harness-core) |
| Harness Guard | [Open issues](https://github.com/folotp/pa-agent-kit/issues?q=is%3Aissue+is%3Aopen+label%3A%22area%3A+plugin%2Fharness-guard%22) | [Open PRs](https://github.com/folotp/pa-agent-kit/pulls?q=is%3Apr+is%3Aopen+label%3A%22area%3A+plugin%2Fharness-guard%22) | [Changelog](plugins/harness-guard/CHANGELOG.md) |
| GitHub Issues | [Open issues](https://github.com/folotp/pa-agent-kit/issues?q=is%3Aissue+is%3Aopen+label%3A%22area%3A+plugin%2Fgithub-issues%22) | [Open PRs](https://github.com/folotp/pa-agent-kit/pulls?q=is%3Apr+is%3Aopen+label%3A%22area%3A+plugin%2Fgithub-issues%22) | [Changelog](plugins/github-issues/CHANGELOG.md) |
| Organon | [Open issues](https://github.com/folotp/pa-agent-kit/issues?q=is%3Aissue+is%3Aopen+label%3A%22area%3A+plugin%2Forganon%22) | [Open PRs](https://github.com/folotp/pa-agent-kit/pulls?q=is%3Apr+is%3Aopen+label%3A%22area%3A+plugin%2Forganon%22) | [Releases](docs/component-releases.md#organon) |
| PA Toolkit | [Open issues](https://github.com/folotp/pa-agent-kit/issues?q=is%3Aissue+is%3Aopen+label%3A%22area%3A+plugin%2Fpa-toolkit%22) | [Open PRs](https://github.com/folotp/pa-agent-kit/pulls?q=is%3Apr+is%3Aopen+label%3A%22area%3A+plugin%2Fpa-toolkit%22) | [Releases](docs/component-releases.md#pa-toolkit) |
| ProjectionLab | [Open issues](https://github.com/folotp/pa-agent-kit/issues?q=is%3Aissue+is%3Aopen+label%3A%22area%3A+plugin%2Fprojectionlab%22) | [Open PRs](https://github.com/folotp/pa-agent-kit/pulls?q=is%3Apr+is%3Aopen+label%3A%22area%3A+plugin%2Fprojectionlab%22) | [Releases](docs/component-releases.md#projectionlab) |
| Session Telemetry | [Open issues](https://github.com/folotp/pa-agent-kit/issues?q=is%3Aissue+is%3Aopen+label%3A%22area%3A+plugin%2Fsession-telemetry%22) | [Open PRs](https://github.com/folotp/pa-agent-kit/pulls?q=is%3Apr+is%3Aopen+label%3A%22area%3A+plugin%2Fsession-telemetry%22) | [Releases](docs/component-releases.md#session-telemetry) |

Remove the open-state filter to include past work. See [how component labels are applied](docs/protected-main.md#component-labels) and [how to list published releases by exact tag prefix](docs/releases.md#find-releases-by-component).

## Layout

```
.claude-plugin/
  marketplace.json          ← marketplace metadata + plugin registry
.agents/plugins/
  marketplace.json          ← Codex registry (portable plugins only)
plugins/                    ← every plugin
  <plugin-name>/
    plugin.json             ← portable manifest and version source
    .claude-plugin/
      plugin.json           ← Claude manifest
    CHANGELOG.md
    skills/<skill>/SKILL.md
    commands/<cmd>.md
    agents/<agent>.md
    hooks/hooks.json
README.md
```

Skills, commands, agents, and hooks are auto-discovered from their conventional folders inside each plugin — no explicit declaration in `plugin.json` required.

## GitHub access of the agents

Agent sessions, local and cloud, act on GitHub as the account `folotp-agent`, with the login that the client already has. This repository holds no key or token for them. A person reviews and merges. See the [GitHub access guide](harness/github-access.md) and [which actions need approval](harness/github-policy.md).

## Adding a new plugin

Run `/dev-help` in the workshop to find the available commands. Use
`/dev-plugin-create <name>` to scaffold the plugin on a feature worktree,
then complete its component stub and open a PR. Use the release procedure
to tag and publish after the PR merges. [Workshop release guide](docs/releases.md).

## License

Each plugin is MIT-licensed. See the LICENSE file in its plugin directory. The workshop tooling is private.
