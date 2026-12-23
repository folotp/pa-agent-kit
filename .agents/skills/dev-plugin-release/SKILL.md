---
name: dev-plugin-release
description: Prepare the next workshop plugin release step from bump PR through marketplace refresh.
argument-hint: <plugin> [patch|minor|major|--move-stable]
disable-model-invocation: true
compatibility: "Requires the workshop checkout, its pinned tools, and GitHub access. Tagging and publication require PA's approval."
---

Run `./dev x python3 -B tools/workshop/plugins.py release <plugin> [patch|minor|major|--move-stable] --bot <bot>` from the workshop. Use `claude` in Claude Code, `codex` in Codex and `antigravity` in Antigravity. Ask for the plugin if absent. If PA requests a new version and omitted the increment, ask which increment when the script reports that a bump is the next step.

Relay the script's last three lines verbatim. If it plans a bump PR, obtain explicit approval before rerunning the same command with `--open-pr <approved-version>`.

A release needs PA's yes twice: once for the tag, once for the publication. At each of those steps the script prints one line that starts with `ask: `. Say what the command does, then run exactly the text after `ask: ` through the shell tool, alone and with nothing added, so that the client's rule asks PA. Do not ask for the same approval in the conversation first. If PA declines, stop. If the guard says it cannot ask here, or no prompt can reach PA, follow "When an ask cannot reach PA" in `harness/github-policy.md`. After the command, run the inspection again: after the tag, the Release workflow needs about a minute to draft the release and attach its archives.

If the script prints a line that starts with `harness/gh-token.sh owner --` instead, this session does not act as the agent account, which alone can write release tags. Show the command, ask for PA's go, and stop: PA runs it in their terminal and selects **Allow** once when Keychain asks for the owner token. A Claude Code cloud session needs no such step.

Never create the tag or the release in GitHub's new-release form: publishing from it skips the draft and its archives.

When PA requests a stable pin, pass `--move-stable` by itself after the plugin name. Explain that the pin changes the entire marketplace. Show the observed remote pin and the target release commit, and say so when the script reports that the pin moves back. Then run the command after `ask: ` as above: PA says yes to each move, and an earlier yes never covers a new one. Afterwards repeat the inspection to confirm the pin. If the script says that `stable` changed since the plan, inspect again and use the new command. Never move or delete `stable` another way: the policy refuses it.
