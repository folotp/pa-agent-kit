---
name: dev-plugin-create
description: Scaffold a workshop plugin with a manifest, component stub, marketplace entry and README row.
argument-hint: <name>
disable-model-invocation: true
compatibility: "Requires a separate feature worktree of the workshop, Git, and its pinned Python environment."
---

Ask for the plugin identifier, display name, one-line description, category, tags, author name and HTTPS profile URL, license, initial version (default `0.1.0`), and first component (default skills). Tags also seed the manifest keywords. For a skill, collect its environment requirements as compatibility text and load skill-creator before generating the stub.

Ask whether the plugin needs anything one client or session kind lacks (PA's Mac, a local app or folder, the macOS Keychain, a client-only feature); see 'Clients and session kinds' in `harness/README.md`. If it does, PA approves an exception in `docs/adr/0003-same-behavior-in-every-client-and-session-kind.md` or the design changes before scaffolding. Name the clients and session kinds in the compatibility text. After scaffolding, run `new-plugin-quality-reviewer` (in Codex or Antigravity, apply its check 8 by hand).

From a separate feature worktree, pass the approved values to the scaffold command.

```text
./dev x python3 -B tools/workshop/plugins.py create <name> --display-name <name> --description <text> --category <category> --tags <tags> --author-name <name> --author-url <url> --license <license> --compatibility <requirements>
```

Quote each value that contains spaces. For a component other than a skill, use `--component commands|agents|hooks` and omit `--compatibility`. Pass `--version` when using a version other than the default. Add `--dry-run` for a preview. Relay the last three lines verbatim.
