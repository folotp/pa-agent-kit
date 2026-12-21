#!/usr/bin/env python3
"""Build the review sample as a two-commit git repository (#296).

`base/` is the first commit; `head/` is copied over it for the second. Usage: make_repo.py <empty-directory>.
Prints `base <sha>` and `head <sha>`. Changes nothing outside <empty-directory>.
"""
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDENTITY = ["-c", "user.name=sample", "-c", "user.email=sample@example.invalid"]


def git(repo, *args):
    return subprocess.run(["git", *IDENTITY, "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def build(target):
    """Create the repository in `target` (new or empty) and return (base_sha, head_sha)."""
    target = Path(target)
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"refused: {target} is not empty")
    target.mkdir(parents=True, exist_ok=True)
    git(target, "init", "-q", "-b", "main")
    shas = []
    for stage, message in (("base", "base"), ("head", "add backup and report")):
        shutil.copytree(HERE / stage, target, dirs_exist_ok=True)
        git(target, "add", "-A")
        git(target, "commit", "-q", "-m", message)
        shas.append(git(target, "rev-parse", "HEAD"))
    return tuple(shas)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: make_repo.py <empty-directory>")
    base, head = build(sys.argv[1])
    print(f"base {base}\nhead {head}")
