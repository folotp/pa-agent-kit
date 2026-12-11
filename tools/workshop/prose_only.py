#!/usr/bin/env python3
"""Tell whether a change touches prose only, so CI may skip the unit-test suites (issue #257).

Usage: python3 -B tools/workshop/prose_only.py --base <rev> [--head <rev>]

This file is the one definition of "prose-only"; docs/protected-main.md describes it and
`validate.yml` (job `changes`) calls it. A change is prose-only when it changes at least one
file and every changed path (renames count under both names):

- ends in `.md` and sits under `docs/` or `harness/docs/`;
- is not under an `adr/` folder (ADRs are compared with code constants by the checks);
- has a file name that no unit-test source mentions (`tests/*.py`, `tools/*/test_*.py`), since
  a test that names a document reads it. A document that a test reads only through a glob of
  `docs/` or `harness/docs/` would escape this rule: such a test must name its files instead.

Only the unit-test suites may be skipped on a prose-only change: `./dev check`, the cited-paths,
operator-docs and marketplace checks, shellcheck and actionlint still run, and they are the
checks that read prose. Exit status: 0 prose-only, 1 not prose-only, 2 usage or git error.
One line per path that is not prose explains why (the first ten).
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROSE_ROOTS = ("docs/", "harness/docs/")
UNIT_TEST_SOURCES = ("tests/*.py", "tools/*/test_*.py")


def changed_paths(base: str, head: str) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}"],
        capture_output=True, text=True, check=True,
    ).stdout
    return [p for p in out.split("\0") if p]


def test_text(root: Path = ROOT) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for pattern in UNIT_TEST_SOURCES for p in sorted(root.glob(pattern)))


def why_not_prose(path: str, tests: str) -> str | None:
    """None when `path` is prose no unit test reads, else the reason it is not."""
    if not path.endswith(".md"):
        return "not Markdown"
    if not path.startswith(PROSE_ROOTS):
        return "outside docs/ and harness/docs/"
    if "/adr/" in f"/{path}":
        return "an ADR, compared with code constants"
    if Path(path).name in tests:
        return "named by a unit test"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="the PR base commit")
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args()
    try:
        paths = changed_paths(args.base, args.head)
    except subprocess.CalledProcessError as error:
        print(f"prose-only: git diff failed: {error.stderr.strip()}", file=sys.stderr)
        return 2
    if not paths:
        print("prose-only: no: no changed file")
        return 1
    tests = test_text()
    reasons = [(p, r) for p in paths if (r := why_not_prose(p, tests))]
    if reasons:
        print(f"prose-only: no: {len(reasons)} of {len(paths)} changed files are not prose")
        for path, reason in reasons[:10]:
            print(f"  {path}: {reason}")
        return 1
    print(f"prose-only: yes: {len(paths)} changed files, all prose no unit test reads")
    return 0


if __name__ == "__main__":
    sys.exit(main())
