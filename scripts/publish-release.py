#!/usr/bin/env python3
"""Publish one checked release draft, after PA's second yes.

The client's rendered `ask` rule stops this command for PA (the policy's `publish_release` row,
harness ADR 0007, decision 6), so run it exactly as /dev-plugin-release or /dev-harness-release
prints it, with `--make-latest` for the harness core only:

    python3 -B scripts/publish-release.py <tag> --release-id <id> --expect-commit <sha>

A published release and its tag are permanent (release immutability), so everything the skill
checked is checked again here, on what GitHub holds now. It refuses unless:
  - the release of that ID is a draft of exactly this tag;
  - the tag exists on `origin` and stands for the approved commit, which is on `origin/main`: a
    release published without its tag would create one, on whatever GitHub picks;
  - for a plugin, the version matches the plugin's manifest at that commit, and the draft holds
    every expected archive, uploaded and not empty, and nothing else.
Then it starts `.github/workflows/release-write.yml`, because a Claude Code cloud session may not
write a release (issue #398). The workflow runs this script again with `--in-workflow`, which
publishes by ID, naming the tag again so that GitHub keeps the draft on it. Both read the release back. It never creates a release. `--dry-run` stops before the publication.

It uses the session's own `gh` credential. Exit status: 0 published (or dry run ok), 1 refused or
failed. Stdlib only.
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
release_plugins = tag_release.release_plugins
plugin_zip = release_plugins.plugin_zip
git = tag_release.git


def asset_differences(repo: Path, tag: str, commit: str, release: dict) -> list[str]:
    """Names of the archives that a plugin's draft lacks or should not hold, sorted. An asset that is
    still uploading, or empty, counts as missing."""
    expected = plugin_zip.archive_names(repo, commit, tag.partition("/v")[0])
    uploaded = {asset["name"] for asset in release["assets"] if asset["state"] == "uploaded" and asset["size"] > 0}
    return sorted(expected ^ uploaded)


def check_draft(repo: Path, tag: str, commit: str, release: dict) -> list[str]:
    """Return the asset differences of `release` (none: it is complete). Raise ValueError unless it is a
    draft of `tag`, and the tag stands for `commit`, on origin/main."""
    if not release["draft"]:
        raise ValueError(f"release {release['id']} is already published")
    if release["tag_name"] != tag:
        raise ValueError(f"release {release['id']} is a draft of {release['tag_name']}, not of {tag}")
    found = tag_release.remote_tags(repo).get(tag)
    if found != commit:
        raise ValueError(f"{tag} stands for {found or 'nothing'} on origin, not for the approved commit {commit}")
    try:
        git("merge-base", "--is-ancestor", commit, "origin/main", repo=repo)
    except RuntimeError:
        raise ValueError(f"{commit} is not on origin/main") from None
    if tag_release.HARNESS_TAG.fullmatch(tag):
        return []
    release_plugins.release_for_tag(repo, tag, commit)
    return asset_differences(repo, tag, commit, release)


def read_published(repo: Path, tag: str, release_id: int, failure: Exception | None = None) -> dict:
    """The release as GitHub shows it now, which decides whether it is published."""
    release = tag_release.api(repo, "GET", f"releases/{release_id}")
    if release["draft"] or release["tag_name"] != tag:
        raise RuntimeError(f"release {release_id} was not published: {failure or 'GitHub still shows the draft'}")
    return release


def publish(repo: Path, tag: str, release_id: int, make_latest: str | None) -> dict:
    """Publish the draft with the workflow's token and read it back: an unclear answer may hide a
    write that took effect."""
    body = {"tag_name": tag, "draft": False}
    if make_latest:
        body["make_latest"] = make_latest
    failure = None
    try:
        tag_release.api(repo, "PATCH", f"releases/{release_id}", body)
    except (RuntimeError, ValueError) as exc:
        failure = exc
    return read_published(repo, tag, release_id, failure)


def main(argv: list[str] | None = None, repo: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tag", help="<plugin>/v<version> or harness-vX.Y")
    parser.add_argument("--release-id", type=int, required=True, help="ID of the checked draft")
    parser.add_argument("--expect-commit", required=True, help="full SHA the tag must stand for")
    parser.add_argument("--make-latest", choices=("true", "false"), help="whether GitHub shows it as Latest (default: GitHub's)")
    parser.add_argument("--dry-run", action="store_true", help="check the draft; publish nothing")
    parser.add_argument("--in-workflow", action="store_true", help="publish from here; only the Release write workflow passes it")
    args = parser.parse_args(argv)
    try:
        tag_release.fetch_branches(repo)
        release = tag_release.api(repo, "GET", f"releases/{args.release_id}")
        differences = check_draft(repo, args.tag, args.expect_commit, release)
        if differences:
            raise ValueError(f"the draft has asset differences: {', '.join(differences)}")
        print(f"publish-release: {'would publish' if args.dry_run else 'publishing'} {args.tag}, "
              f"release {args.release_id} at {args.expect_commit[:12]}")
        if not args.dry_run:
            if args.in_workflow:
                tag_release.require_workflow()
                release = publish(repo, args.tag, args.release_id, args.make_latest)
            else:
                tag_release.run_workflow(repo, operation="publish", target=args.tag, commit=args.expect_commit,
                                         release_id=str(args.release_id), make_latest=args.make_latest or "")
                release = read_published(repo, args.tag, args.release_id)
            print(f"publish-release: published {release['html_url']}")
            if not release.get("immutable"):
                print("publish-release: WARNING: GitHub does not report it immutable; tell PA to check the "
                      "repository's release immutability setting")
    except (ValueError, RuntimeError, plugin_zip.PackageError) as exc:
        print(f"publish-release: FAIL: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
