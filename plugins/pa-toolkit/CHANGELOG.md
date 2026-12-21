# Changelog

## 0.3.4

- Development contract (`AGENTS.md`) describes the plugin as part of the pa-marketplace workshop, names the root `plugin.json` as the version source and drops the superseded manual release steps (releases use `/dev-plugin-release`). No runtime change.

## 0.3.3

- `decision-gatekeeper` gets context-mode's Search tier: it keeps its inherited tools and `ctx_search`, and `disallowedTools` removes `ctx_index`, `ctx_execute` and `ctx_batch` (a consuming project may have no guard for them) and `ctx_purge`, `ctx_upgrade`, `ctx_stats`, `ctx_doctor` and `ctx_resume` (pa-agent-kit#132).

## 0.3.1

- Publish the portable plugin manifest, landing page and MIT license.
- Add compatibility and Codex picker labels to the six finance skills.
