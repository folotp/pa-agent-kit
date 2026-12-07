@AGENTS.md

## Claude Code only

<!-- Notes that no other agent needs: Claude Code hooks, agents and commands. Nothing else goes here. -->

### Worktrees in the sandbox

After creating your worktree outside the sandbox, enter it with `EnterWorktree`
and `path` set to its directory (never `name`, which creates it under the
checkout's `.claude` directory). The sandbox then lets git write that worktree's
metadata, so `add` and `commit` run sandboxed. While you are in the worktree,
the main checkout is read-only to you: leave with `ExitWorktree` and `keep`
before `/dev-update-local-repo`. See "Worktrees in the agent sandbox" in the
core README.

### context-mode tools for subagents

Choose a tier from the subagent's documented job. Record the tier and a one-line
reason next to its `tools:` or `disallowedTools:` field. The tiers are cumulative.
Use the prefix `mcp__plugin_context-mode_context-mode__` before each short
tool name in agent frontmatter.

| Tier | Tools to add | When to grant |
| --- | --- | --- |
| Search | `ctx_search` | Default for every subagent with an explicit tool list. Search the shared index for cut results and material indexed by other agents. Pass `source` when the label is known. |
| Retrieve | `ctx_index` | The job gathers or reuses reference material. Use a stable `source` such as `<agent>:<topic>` and report it to the caller. Use `path` for the project and added folders, `content` for material already in hand, and `url` when the job requires a network fetch. |
| Process | `ctx_execute`, `ctx_batch` | The job distills large logs, traces, command output or structured data. Grant it to agents that already have `Bash` when the job needs it. For an agent without `Bash`, explicitly record the decision to grant shell capability. |

Retrieve and Process require the Claude Code guard binding that covers these
tools: `ctx_index` accepts `path` and `url` whatever the agent is told to use. A
plugin subagent runs in every project that installs the plugin, which may lack
that binding: give it Search only.

Exclude `ctx_purge`, `ctx_upgrade`, `ctx_stats`, `ctx_doctor` and `ctx_resume`
from every project and plugin subagent. Purging clears the shared index and
upgrading changes the installation. The other three tools are session diagnostics.
An agent that omits `tools:` inherits the available tool pool. Use
`disallowedTools:` with the full names of those five tools and any tools above
the agent's tier. Both project and plugin agents support this field.

Keep at least one job-appropriate tool that resolves without context-mode in an
explicit `tools:` list. Claude Code can start the subagent with the remaining
tools when some entries are unavailable. A list that resolves to zero tools
can prevent startup. Keep the chunked-read instructions for agents that read
large material, since some surfaces may lack context-mode.

For a one-off higher-tier step, use a subagent already configured for that tier
or do the step in the main session. Change a specialist's tier through review.
