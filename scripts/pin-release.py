#!/usr/bin/env python3
"""Move the marketplace-wide `stable` tag to one published plugin release, after PA's yes.

Installs pinned to `stable` (docs/releases.md) follow this tag, for every plugin at once. The
client's rendered `ask` rule stops this command for PA each time (the policy's `move_stable` row,
harness ADR 0007, decision 6), so run it exactly as `/dev-plugin-release <plugin> --move-stable`
prints it:

    python3 -B scripts/pin-release.py <plugin>/v<version> --expect-commit <sha> --expect-stable <sha|none>

`stable` is the only tag an agent may move, and this script is the only way: the policy's
`change_release_tag` row refuses every other move and every deletion. It refuses unless:
  - the tag stands on `origin` for the approved commit, which is on `origin/main` and carries that
    version of a plugin the marketplace lists;
  - GitHub shows its release as published and immutable, so the commit behind the pin is permanent;
  - `stable` still stands for the commit PA saw (`none`: it does not exist yet).
Then it starts the release-write.yml workflow on `main`, waits for it, and reads `stable` back, which
decides. The workflow runs this script again with `--in-workflow`: every check happens twice, and the
push names the `stable` that was checked, so git refuses it if someone moves the tag in between.
A re-run of that workflow run is refused: once `stable` is back where it was, it would move it again
without a new yes.
A session cannot push it itself: a Claude Code cloud session's proxy refuses every tag write (#398).

`--dry-run` stops before the write. Exit status: 0 moved, already there, or dry run ok; 1 refused or
failed. Stdlib only.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

_SPEC = importlib.util.spec_from_file_location("tag_release", Path(__file__).resolve().parent / "tag-release.py")
tag_release = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = tag_release
_SPEC.loader.exec_module(tag_release)
git = tag_release.git

STABLE = "stable"
ABSENT = "none"  # `--expect-stable` when the tag does not exist yet


def describe_move(repo: Path, current: str | None, commit: str) -> str:
    """What the change does to pinned installs, for PA to read before the yes."""
    if not current:
        return f"creates stable at {commit}"
    if tag_release.is_ancestor(repo, current, commit):
        return f"moves stable forward from {current} to {commit}"
    return f"moves stable BACK or sideways from {current} to {commit}, which does not contain it"


def require_published(release: dict | None, tag: str) -> None:
    """Raise ValueError unless `release` is the published immutable release of `tag`."""
    if not release or release["tag_name"] != tag or release["draft"] or not release.get("immutable"):
        raise ValueError(f"stable requires a published immutable release of {tag}")


def check_release(repo: Path, tag: str, commit: str) -> None:
    """Raise unless `tag` is a published immutable plugin release of `commit`, on origin/main."""
    tag_release.check_approved_commit(repo, tag, commit)
    # Refuses a harness core tag too: `stable` pins plugins.
    tag_release.release_plugins.release_for_tag(repo, tag, commit)
    # This endpoint does not return drafts.
    require_published(tag_release.api(repo, "GET", f"releases/tags/{tag}"), tag)


def read_stable(repo: Path) -> tuple[str, str | None]:
    """Return what `stable` is on `origin`, read in one call: the object the ref names (empty: no tag), which a
    push compares, and the commit it stands for. They differ for an annotated tag."""
    lines = git("ls-remote", "origin", f"refs/tags/{STABLE}", f"refs/tags/{STABLE}^{{}}", repo=repo).splitlines()
    objects = [line.split("\t")[0] for line in lines]
    return (objects[0], objects[-1]) if objects else ("", None)


def push_stable(repo: Path, observed: str, commit: str) -> None:
    """Move `stable` with the workflow's deploy key, only if it still is the `observed` object."""
    git("push", f"--force-with-lease=refs/tags/{STABLE}:{observed}", "origin", f"{commit}:refs/tags/{STABLE}", repo=repo)


def main(argv: list[str] | None = None, repo: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tag", help="<plugin>/v<version> of the published release")
    parser.add_argument("--expect-commit", required=True, help="full SHA the release tag must stand for")
    parser.add_argument("--expect-stable", required=True, help=f"full SHA stable must stand for now, or {ABSENT}")
    parser.add_argument("--dry-run", action="store_true", help="check and describe the move; change nothing")
    parser.add_argument("--in-workflow", action="store_true", help="move stable from here; only the release-write workflow passes it")
    args = parser.parse_args(argv)
    try:
        if args.in_workflow and os.environ.get("GITHUB_RUN_ATTEMPT") != "1":
            raise ValueError("a re-run would repeat a move that PA approved once: inspect again and ask PA anew")
        if not tag_release.FULL_SHA.fullmatch(args.expect_commit):
            raise ValueError("--expect-commit needs the full SHA of the commit PA approved")
        if args.expect_stable != ABSENT and not tag_release.FULL_SHA.fullmatch(args.expect_stable):
            raise ValueError(f"--expect-stable needs the full SHA stable stands for now, or {ABSENT}")
        tag_release.fetch_branches(repo)
        check_release(repo, args.tag, args.expect_commit)
        observed, current = read_stable(repo)
        if current == args.expect_commit:  # also a repeat of a move that took effect
            print(f"pin-release: stable already stands for {args.tag} ({current})")
            return 0
        if (current or ABSENT) != args.expect_stable:
            raise ValueError(f"stable stands for {current or 'nothing'} on origin, not for {args.expect_stable}: "
                             "it changed since the plan, so make a new one")
        print(f"pin-release: {args.tag} {'(dry run) ' if args.dry_run else ''}"
              f"{describe_move(repo, current, args.expect_commit)}")
        if not args.dry_run:
            problem = tag_release.write(repo, args.in_workflow, lambda: push_stable(repo, observed, args.expect_commit),
                                        operation="pin", target=args.tag, commit=args.expect_commit, stable=args.expect_stable)
            found = read_stable(repo)[1]
            if found != args.expect_commit:
                raise RuntimeError(f"stable stands for {found or 'nothing'} on origin, not for {args.expect_commit}: "
                                   f"{problem or 'tell PA'}")
            print(f"pin-release: stable now stands for {args.tag}")
    except (ValueError, RuntimeError) as exc:
        print(f"pin-release: FAIL: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
