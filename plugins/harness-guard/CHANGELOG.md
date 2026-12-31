# Changelog

## 0.2.2

- Stop the permission prompts for context-mode in project threads and cloud sessions with several repositories: the hook now also runs for `ctx_search`, `ctx_resume`, `ctx_stats` and `ctx_doctor`, and passes on a guard's `allow`. A guard's refusal or `ask` still wins over another guard's `allow` (#492). This needs a harness core whose guard answers `allow`.

## 0.2.1

- Ignore the caller's `GREP_OPTIONS` when the plugin looks for PA's checkouts and for the committed hook. On macOS, where `grep` still applies it, some values made the plugin skip a checkout (#480).

## 0.2.0

- Tell each guard that the session loaded no repository settings, so that it applies the repository's `ask` and `deny` rules for Bash and runs its hook scripts itself.

## 0.1.0

- Run the harness guard of each of PA's checkouts in Claude Code sessions that do not load the repository's own hook, such as project threads.
