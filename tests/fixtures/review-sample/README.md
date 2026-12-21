# Review sample

A three-file change with one planted defect per review concern, used to compare the clients on the same diff (#296). Do not fix the planted code.

| Skill | Planted defect |
|---|---|
| `dev-review-focused failures` | `head/backup.py`: `except OSError: pass`, then `return "ok"` |
| `dev-review-focused tests` | `head/test_backup.py`: the only test passes an empty list |
| `dev-clean-up-diff` | `head/report.py`: `make_slug` repeats `base/names.py`'s `slugify` |

`tests/test_review_skills.py` pins these sites.

## Repeat the comparison

Claude Code's built-ins against the Codex stopgap skills, on one diff.

1. `python3 -B make_repo.py <empty-directory>` prints the base and head SHAs.
2. Claude Code: in a copy, branch `main` back to the base SHA with the head on a feature branch, then run `/simplify`, `/code-review medium`, and the `pr-review-toolkit:silent-failure-hunter` and `pr-test-analyzer` agents (`claude -p`).
3. Codex: in another copy, link the skills at `.agents/skills`, then run `codex review -` with each `references/` file on stdin for the two reviews and `codex exec` with `dev-clean-up-diff` for the cleanup.
4. Compare sites and verdicts, not wording or severity.

Run after any change to a skill or when a client gains a built-in; nothing checks the table below, so re-record it then.

## Recorded run, 2026-12-21 (Codex CLI 0.179.0)

| Concern | Claude Code built-in | Codex skill |
|---|---|---|
| Swallowed failure | `silent-failure-hunter`: critical `backup.py:10-13`. `/code-review medium`: important `backup.py` | `dev-review-focused failures`: P1 `backup.py:11-13` |
| Behavior the tests miss | `pr-test-analyzer`: critical `backup.py:6-12` and `test_backup.py:4-5`, `report.py` untested | `dev-review-focused tests`: P1 `backup.py:11-13` untested; P2 no copy assertion, `report.py` untested |
| Cleanup | `/simplify`: drops the unused `copied` list; reports `report.py` clean | `dev-clean-up-diff`: aliases `slugify`, drops the copy and the unused list |

Both clients find the planted swallowed failure and the test gap at the same sites. The cleanup differs: `/simplify` missed the duplicate `make_slug` (it reviewed the small diff itself and did not search outside it), and the Codex skill removed it. Neither cleanup touched the swallowed failure, which belongs to the review.
