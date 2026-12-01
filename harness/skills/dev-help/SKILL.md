---
name: dev-help
description: Lists dev- commands, repository agent workflows, documented manual steps and what waits for PA.
disable-model-invocation: true
---

# List the dev- commands

Run `./dev commands` from the repository root. The index reads local files and lists commands, repository agent workflows and documented manual steps. Use `./dev commands list --check` to validate the dev- command names, descriptions and uniqueness.

After PA merges a PR, run `/dev-update-local-repo` in that repository to update the main checkout and clean up eligible merged branches.

## Relay

Show PA the script's output, then its last three lines (`done:`, `left for PA:`, `next:`) verbatim: they say what happened, what is left for PA and the one next step. Do not paraphrase them or add a next step of your own.

The index states its scope: local checks only; /dev-status asks GitHub.
