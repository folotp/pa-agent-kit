#!/usr/bin/env python3
"""Draft the release of one harness core tag. No approval: a draft is not public.

The Release workflow drafts a plugin's release from its tag; the core has no such job, so
/dev-harness-release prints this command between PA's two approvals:

    python3 -B scripts/draft-release.py harness-vX.Y --expect-commit <sha> --body <text>
    python3 -B scripts/draft-release.py harness-vX.Y --expect-commit <sha> --notes <file>

It refuses unless the tag stands on `origin` for that commit, the commit is on `origin/main`, and no
release has the tag. Like the other release scripts it then starts `.github/workflows/release-write.yml`,
because a Claude Code cloud session may not write a release (issue #398), and prints the draft's ID.

Exit status: 0 drafted, 1 refused or failed. Stdlib only.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

_SPEC = importlib.util.spec_from_file_location("tag_release", Path(__file__).resolve().parent / "tag-release.py")
tag_release = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = tag_release
_SPEC.loader.exec_module(tag_release)


def release_of(repo: Path, tag: str) -> dict | None:
    """The release of `tag` among the newest 100, drafts included: GitHub's lookup by tag leaves drafts out."""
    page = tag_release.api(repo, "GET", "releases?per_page=100")
    return tag_release.release_plugins.find_release(json.dumps([page]), tag)


def main(argv: list[str] | None = None, repo: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tag", help="harness-vX.Y")
    parser.add_argument("--expect-commit", required=True, help="full SHA the tag must stand for")
    text = parser.add_mutually_exclusive_group(required=True)
    text.add_argument("--body", help="release notes")
    text.add_argument("--notes", type=Path, help="file with the release notes")
    parser.add_argument("--in-workflow", action="store_true", help="draft from here; only the Release write workflow passes it")
    args = parser.parse_args(argv)
    try:
        body = args.notes.read_text() if args.notes else args.body
        if not tag_release.HARNESS_TAG.fullmatch(args.tag):
            raise ValueError("expected harness-vX.Y: the Release workflow drafts a plugin's release")
        if not tag_release.FULL_SHA.fullmatch(args.expect_commit):
            raise ValueError("--expect-commit needs the full SHA")
        tag_release.fetch_branches(repo)
        tag_release.check_tag(repo, args.tag, args.expect_commit)
        tag_release.require_merge_on(repo, args.expect_commit, "origin/main")
        if release_of(repo, args.tag):
            raise ValueError(f"{args.tag} already has a release")
        draft = {"tag_name": args.tag, "name": args.tag, "body": body, "draft": True}
        problem = tag_release.write(repo, args.in_workflow, lambda: tag_release.api(repo, "POST", "releases", draft),
                                    operation="draft", target=args.tag, commit=args.expect_commit, notes=body)
        release = release_of(repo, args.tag)
        if not release:
            raise RuntimeError(f"no draft of {args.tag} on GitHub: {problem or 'the workflow reported success'}")
        print(f"draft-release: drafted {args.tag}, release {release['id']}")
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"draft-release: FAIL: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
