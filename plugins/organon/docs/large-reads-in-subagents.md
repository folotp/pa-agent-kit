# Large reads in subagents

Subagents (`canvas-author`, `bases-author`, `memory-audit-executor`) read in chunks, whatever the host. The rule lives in each agent file under `## Large reads`; this note records why.

## Two truncation sources

- **Connector ceiling.** `get_vault_file` cuts text past its size limit and points to `get_vault_file_partial`. Always on.
- **Host rewriting.** Some hosts replace large tool results with a summary or pointer. context-mode does this for anything over ~4 KB (#102), and since its 2.2 release it stores the full result in an index the agent can search (see "context-mode tools" below).

A subagent that read a whole note and got a pointer back had no way to recover, and reported wrong or partial findings.

## Rule

| Source | Read |
|---|---|
| Vault note | `get_vault_file_partial mode=document-map` → `mode=lines`, ≤ 40 lines/window, section by section. No `get_vault_file` on a note of unknown size. |
| Local file | `Read` with `offset`/`limit`, ≤ 150 lines/call. |
| Bash output | Page with `sed -n 'A,Bp'` or `head`. |

Result cut short or ends in a pointer → halve the window, retry. One line still cut → report failure; never guess the rest.

Measured 2026-11-07: a 52 KB note's `document-map` came back at ~3.5 KB with heading line numbers, small enough for any host.

## context-mode tools

When context-mode is installed, a result over ~4 KB comes back cut with a `ctx_search` pointer, and the full text is in a shared index. `bases-author`, `canvas-author` and `memory-audit-executor` get the Search tier of the harness core's "context-mode tools for subagents" rule (workshop `CLAUDE.md` template): `ctx_search` only, recorded in a comment above each `tools:` list. They use it to recover a cut result by the `source` its pointer names.

No agent gets Retrieve (`ctx_index`) or Process (`ctx_execute`, `ctx_batch`). These run outside the Bash sandbox: `ctx_index` accepts `path` and `url` as well as `content`, and `ctx_execute` runs code. Only a `PreToolUse` guard binding for the `ctx_*` tools refuses the same commands and paths as for `Bash`, and an agent instruction to use `content` only is not enforcement. The workshop has that binding; a project that installs this plugin may not, and the plugin ships no hooks. Repeated reads and large local output stay with chunked reads, `Bash` and paging.

The chunked reads stay the rule: some surfaces (claude.ai, Cowork, a machine without the plugin) have no context-mode, and Claude Code starts an agent with the `tools:` entries that resolve. Each agent keeps file and Organon tools that resolve everywhere. `ctx_purge`, `ctx_upgrade`, `ctx_stats`, `ctx_doctor` and `ctx_resume` are never granted.

## Related

- Issue #115 (this rule), #102 (context-mode truncation), #97 (earlier offset/limit wording, replaced).
- pa-agent-kit#132 (context-mode tiers for these agents), #131 (the tier rule), #135 (guard coverage of `ctx_execute`, `ctx_batch`, `ctx_index`).
- Main-session read routing: `skills/organon-vault-read/SKILL.md` rule 20.
