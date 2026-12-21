# Review sample

A three-file change with one planted defect per review concern, used to compare the clients on the same diff (#296). Do not fix the planted code.

| Skill | Planted defect |
|---|---|
| `dev-review-focused failures` | `head/backup.py`: `except OSError: pass`, then `return "ok"` |
| `dev-review-focused tests` | `head/test_backup.py`: the only test passes an empty list |
| `dev-clean-up-diff` | `head/report.py`: `make_slug` repeats `base/names.py`'s `slugify` |

`tests/test_review_skills.py` pins these sites.

## Repeat the comparison

1. `python3 -B make_repo.py <empty-directory>` prints the base and head SHAs.
2. In that repository, copy the skills to `.agents/skills` and link `.claude/skills` to it.
3. Run each skill against the base SHA: `/dev-review-focused failures|tests` and `/dev-clean-up-diff` in Claude Code (`claude -p`); the same names with `$` in Codex (`codex review -` with the instructions file on stdin for the two reviews, `codex exec` for the cleanup).
4. Compare sites and verdicts, not wording or severity.

Run after any change to either skill; nothing checks the table below, so re-record it then.

## Recorded run, 2026-12-21 (Codex CLI 0.179.0)

| Skill | Claude Code | Codex |
|---|---|---|
| `failures` | P0, `backup.py:11` and `:13` | P1, `backup.py:11-13` |
| `tests` | P1, `test_backup.py:4`; P1, `backup.py:11` untested | P1, `backup.py:11-13` untested; P2, no copy assertion |
| `dev-clean-up-diff` | Imports `slugify`, drops the copy and the unused `copied` list | Aliases `slugify`, drops the copy and the unused `copied` list |

Same sites, same verdict (`findings`), same cleanup; severity differs by a level. Neither cleanup touched the swallowed failure, which belongs to the review. The first Claude Code cleanup missed the duplicate because the skill searched by name; it now searches by behavior.
