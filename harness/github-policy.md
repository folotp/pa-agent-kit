# GitHub approvals

The core's `github-policy.json` records each GitHub operation class and its decision. Use it alongside the repository's existing guard, Git hooks and GitHub permissions. During the transition to ADR 0007, the credential and owner procedures in `AGENTS.md` and `gh-token.md` still apply.

| Decision | Agent action |
|---|---|
| `allow` | Proceed under the client's ordinary permissions and repository rules. |
| `ask` | Get PA's approval for this operation and target before running it. |
| `pa` | Prepare the exact target and content for PA to run as PA. |
| `deny` | Stop. PA handles any required operation through the applicable owner procedure. |

## When an ask cannot reach PA

Stop the operation. On the issue for the work, post a comment with the exact operation and target, why it needs approval, and what a yes would authorize. Assign the issue to PA. Keep the work pending until PA approves that request. If the target or operation changes, ask again. Approval from an automated reviewer or classifier does not count.

Use this path in Codex cloud, in an Antigravity remote Turbo session, in a non-interactive run (`claude -p`, `codex exec`) and whenever PA cannot answer the prompt. Claude Code cloud can deliver the prompt in default and Accept Edits mode when the `ask` rule is committed on the session's starting branch. GA1 observed the prompt on desktop, iPhone, web and Duet, and PA's Allow once let the command run. If the prompt does not reach PA, use the issue queue.

Local Claude Code delivers the rendered prompt to PA in default, Accept Edits and auto mode (ADR 0007, probe G11). In auto mode the rule overrides the classifier, so the classifier does not answer it. Local Codex is not yet proven in either reviewer setting, because G11's Codex cases are still pending. Until they record who answers, treat Codex with `approvals_reviewer = "auto_review"` as a session where an `ask` cannot reach PA, and use this path.

## Updating and checking the policy

Edit `harness/github-policy.json` in the workshop. It uses JSON so the renderer can run on Python 3.9 without a dependency. Each operation carries one decision and its command forms:

- `prefixes` contains literal arguments shared by both adapters. These are the forms matched directly by the client's rule engine.
- `claude` contains Bash patterns for additional forms that Claude Code can express. Codex matches literal argument prefixes and cannot render these wildcard patterns.
- `contextual` documents commands whose decision depends on the target, fetched metadata, refspec, commits, payload or a different argument arrangement. Consult the decision for these commands and keep the existing guard or server enforcement where it applies.
- `enforced_by` identifies a denial GitHub already guarantees for the configured account in all repositories this policy covers. The renderer leaves that operation to GitHub.

The renderer projects `ask` into Claude Code `permissions.ask` and Codex `prompt`, and `pa` and client-enforced `deny` into Claude Code `permissions.deny` and Codex `forbidden`. It renders every rule a second time behind the core's bot wrapper (`<core>/gh-token.sh <bot> [--repo R] -- …`) for the `claude`, `codex` and `antigravity` bots, never for the owner mode. Codex matches the wrapper only without `--repo`. Codex already escalates each wrapper command for PA's exact approval.

The rules cover each client's shell tool only. Claude Code permission rules do not apply to shell code that an MCP tool runs, such as context-mode's `ctx_execute` and `ctx_batch`. The guard applies its own refusals there (folotp/pa-agent-kit#135), but an `ask` raises no prompt there. Run an `ask` operation through the shell tool. The gap is tracked in folotp/pa-agent-kit#335. Codex matches literal argument prefixes only, so the `claude` patterns and `contextual` forms have no Codex rule. That restriction-parity gap, and what carries those forms meanwhile, is tracked in folotp/pa-agent-kit#332. It owns those two Claude keys and the dedicated `.codex/rules/github.rules` file. Keep other Claude settings in their existing keys and other Codex rules in a separate `.rules` file. Codex loads project rules from a trusted configuration layer. Antigravity's project permission binding is pending GA5.

Run `python3 -B harness/lib/github_policy.py --write` from the workshop with PA's approval for one unsandboxed run. The generator refreshes the bindings under `harness/bindings/` and the workshop's active copies. Commit the policy and its generated files together. `./dev check` compares the two owned Claude key values and the complete Codex file in both locations. Sync consumers with the core. When a sync keeps an existing Claude configuration, it refreshes these two keys and preserves the other configuration. Conflicting owner-defined `ask` or `deny` lists require review before adoption.

For a live approval check, the harmless `gh issue close --help` command exercises the rendered `ask` without changing an issue. Start a fresh session with the generated project settings loaded, issue that command through the normal shell tool, and record whether it ran, whether a prompt appeared, and who answered it.
