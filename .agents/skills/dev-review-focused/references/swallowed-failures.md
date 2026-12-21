# Swallowed failures

Find places where the diff lets a failure go unnoticed or reports success that did not happen.

## Look for

1. **Swallowed errors:** an empty or log-only `catch` or `except`; `|| true`, `2>/dev/null` or `set +e` over a command whose failure matters; a loop that ignores a failed item; an ignored return code or exit status; a pipeline whose failing stage is hidden (no `pipefail`).
2. **Misleading success:** an exit 0 or "done" message after a partial or skipped step; a default or fallback that turns "unavailable" into "fine"; a check that passes when its input is empty, missing or unreadable; a probe whose absence of output reads as a pass.
3. **Lost cause:** an error replaced by a generic one that drops the original, the path or the next step; a refusal without the sanctioned way (`/dev-` command or exact command).
4. **Weakened protection:** a gate, guard, hook or refusal that now lets a case through, or a regression test that no longer fails for it.
5. **Retry or cleanup that hides state:** a retry that masks a persistent failure; a `finally`, trap or cleanup that overwrites the original error or leaves half-written state.

## For each candidate

- Name the failing operation and what the caller sees when it fails.
- Give the smallest input or state that triggers it (a missing file, a non-zero exit, a network refusal, an empty list).
- Keep it only if the failure can happen in practice and the diff introduces or enables the silence. Drop style preferences and failures that are reported correctly further up.
- Suggest the loud alternative: fail with the cause, report `unverified`, or record the skip.
