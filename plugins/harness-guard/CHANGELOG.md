# Changelog

## 0.2.1

- Ignore the caller's `GREP_OPTIONS` when the plugin looks for PA's checkouts and for the committed hook. On macOS, where `grep` still applies it, some values made the plugin skip a checkout (#480).

## 0.2.0

- Tell each guard that the session loaded no repository settings, so that it applies the repository's `ask` and `deny` rules for Bash and runs its hook scripts itself.

## 0.1.0

- Run the harness guard of each of PA's checkouts in Claude Code sessions that do not load the repository's own hook, such as project threads.
