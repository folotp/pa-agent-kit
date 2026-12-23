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
Then it creates or moves `stable` through the REST refs API and reads it back. It forces the move
only when the approved commit is not ahead of the current one (a return to an older release).
REST has no compare-and-swap, and a cloud session has neither GraphQL nor tag pushes, which do. So
`stable` is read last: only a move by someone else in the moment between that read and the write
can be overwritten.

`--dry-run` stops before the write. It uses the session's own `gh` credential, and the
`release-tags` ruleset must admit that account. Exit status: 0 moved, already there, or dry run
ok; 1 refused or failed. Stdlib only.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

_SPEC = importlib.util.spec_from_file_location("tag_release", Path(__file__).resolve().parent / "tag-release.py")
tag_release = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = tag_release
_SPEC.loader.exec_module(tag_release)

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


def check_release(repo: Path, tag: str, commit: str, tags: dict[str, str]) -> None:
    """Raise ValueError unless `tag` is a published immutable plugin release of `commit`, on origin/main."""
    tag_release.check_approved_commit(repo, tag, commit, tags)
    # Refuses a harness core tag too: `stable` pins plugins.
    tag_release.release_plugins.release_for_tag(repo, tag, commit)
    # This endpoint does not return drafts.
    require_published(tag_release.api(repo, "GET", f"releases/tags/{tag}"), tag)


def move(repo: Path, current: str | None, commit: str) -> None:
    """Write `stable` and read it back: after an unclear answer the remote's state decides."""
    failure = None
    try:
        if current:
            body = {"sha": commit, "force": not tag_release.is_ancestor(repo, current, commit)}
            tag_release.api(repo, "PATCH", f"git/refs/tags/{STABLE}", body)
        else:
            tag_release.api(repo, "POST", "git/refs", {"ref": f"refs/tags/{STABLE}", "sha": commit})
    except (RuntimeError, ValueError) as exc:
        failure = exc
    found = tag_release.remote_tags(repo).get(STABLE)
    if found != commit:
        raise RuntimeError(f"stable stands for {found or 'nothing'} on origin, not for {commit}: "
                           f"{failure or 'origin may not show the move yet, run the inspection again'}"
                           f"{tag_release.ruleset_hint(failure)}")


def main(argv: list[str] | None = None, repo: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tag", help="<plugin>/v<version> of the published release")
    parser.add_argument("--expect-commit", required=True, help="full SHA the release tag must stand for")
    parser.add_argument("--expect-stable", required=True, help=f"full SHA stable must stand for now, or {ABSENT}")
    parser.add_argument("--dry-run", action="store_true", help="check and describe the move; change nothing")
    args = parser.parse_args(argv)
    try:
        if not tag_release.FULL_SHA.fullmatch(args.expect_commit):
            raise ValueError("--expect-commit needs the full SHA of the commit PA approved")
        if args.expect_stable != ABSENT and not tag_release.FULL_SHA.fullmatch(args.expect_stable):
            raise ValueError(f"--expect-stable needs the full SHA stable stands for now, or {ABSENT}")
        tag_release.fetch_branches(repo)
        tags = tag_release.remote_tags(repo)
        check_release(repo, args.tag, args.expect_commit, tags)
        current = tag_release.remote_tags(repo).get(STABLE)  # read last, just before the write
        if current == args.expect_commit:  # also a repeat of a move that took effect
            print(f"pin-release: stable already stands for {args.tag} ({current})")
            return 0
        if (current or ABSENT) != args.expect_stable:
            raise ValueError(f"stable stands for {current or 'nothing'} on origin, not for {args.expect_stable}: "
                             "it changed since the plan, so make a new one")
        print(f"pin-release: {args.tag} {'(dry run) ' if args.dry_run else ''}"
              f"{describe_move(repo, current, args.expect_commit)}")
        if not args.dry_run:
            move(repo, current, args.expect_commit)
            print(f"pin-release: stable now stands for {args.tag}")
    except (ValueError, RuntimeError) as exc:
        print(f"pin-release: FAIL: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
