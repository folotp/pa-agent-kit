#!/usr/bin/env python3
"""Tell whether a change touches prose only, so CI may skip the unit-test suites (issue #257).

Usage: python3 -B tools/workshop/prose_only.py --base <rev> [--head <rev>]

The rule is `why_not_prose` below; docs/protected-main.md ('Prose-only changes') explains it
and what CI skips. A change with no changed file is not prose-only. Exit status: 0 prose-only,
1 not prose-only, 2 usage or git error. One line per path that is not prose says why (the first
ten).
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROSE_ROOTS = ("docs/", "harness/docs/")
UNIT_TEST_SOURCES = ("tests/*.py", "tools/*/test_*.py")


def changed_paths(base: str, head: str, root: Path = ROOT) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(root), "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}"],
        capture_output=True, text=True, check=True,
    ).stdout
    return [p for p in out.split("\0") if p]


def test_text(root: Path = ROOT) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for pattern in UNIT_TEST_SOURCES for p in sorted(root.glob(pattern)))


def why_not_prose(path: str, tests: str) -> str | None:
    """None when `path` is prose no unit test reads, else the reason it is not.

    Prose is a `.md` file under `docs/` or `harness/docs/`, outside `adr/`, whose file name no
    unit-test source mentions (a test that names a document reads it). Renames are passed under
    both names by `changed_paths`.
    """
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
    # Reading the test sources is needed only when a path passes the cheap checks.
    tests = test_text() if any(why_not_prose(p, "") is None for p in paths) else ""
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
