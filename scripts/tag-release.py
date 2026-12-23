#!/usr/bin/env python3
"""Create one release tag through the Release write workflow, after PA's yes.

Merging a version bump is the release in two parts (docs/releases.md): the agent creates
`<plugin>/v<version>` on the merge commit after PA approves this command, then the workflow
drafts the release. The client's rendered `ask` rule stops this command for PA (the policy's
`release_tag` row, harness ADR 0007, decision 6), so run it exactly as /dev-plugin-release or
/dev-harness-release prints it:

    python3 -B scripts/tag-release.py <plugin> --expect-commit <sha>
    python3 -B scripts/tag-release.py harness-vX.Y --expect-commit <sha>

A Claude Code cloud session can write no tag, by `git push` or by REST, but it can start a workflow
(issue #398). So the script checks the plan here, starts `.github/workflows/release-write.yml` on `main`
with the session's own `gh` credential, and waits. The workflow runs this script again with
`--in-workflow`, which pushes the tag with a deploy key that the `release-tags` ruleset admits.

What it does, in order, and where it stops:
  1. fetches `origin`'s branches: read-only;
  2. for a plugin, reads its version at `origin/main` and finds the bump commit, the latest
     commit on `main` (first parent) that touched `plugins/<plugin>/`; that commit must be
     the one that changed the version (a later content change without a bump is refused:
     it ships new content under an old number, K5). For the harness core, takes the commit
     from `--expect-commit`, which must be a first-parent commit of `origin/main`;
  3. refuses unless the plugin is listed in the marketplace manifest, the version is
     semver and the tag is free on the remote (a local tag must stand for that commit;`release_for_tag` of
     release-plugins.py, so it applies the same rules the workflow applies);
  4. has the workflow create the tag on that commit (annotated for the core), without a local tag,
     and reads it back. `--dry-run` stops before that and changes nothing.

It tags the bump commit itself, not `main`'s tip, so another plugin's merge in between
cannot move the tag. It never publishes: publish-release.py does, after a second yes. A published
release and its tag are permanent (release immutability), so the dry run is worth reading.

Exit status: 0 tagged (or dry run ok), 1 refused or failed. Stdlib only.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
import time
from collections.abc import Callable, Container
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

_SPEC = importlib.util.spec_from_file_location("release_plugins", Path(__file__).resolve().parent / "release-plugins.py")
release_plugins = importlib.util.module_from_spec(_SPEC)
# @dataclass in that module resolves its module through sys.modules.
sys.modules[_SPEC.name] = release_plugins
_SPEC.loader.exec_module(release_plugins)
git = release_plugins.git
version_at = release_plugins.version_at


HARNESS_TAG = re.compile(r"harness-v[0-9]+\.[0-9]+")
FULL_SHA = re.compile(r"[0-9a-f]{40}")
WRITE_WORKFLOW = "release-write.yml"
REFUSED = re.compile(r"HTTP 4\d\d")  # GitHub or the cloud's proxy refused, so nothing started
WAIT_SECONDS = 100  # a client's shell call often ends at 120 s
POLL_SECONDS = 5
# The same URL forms as ORIGIN of tools/new-repo/init.py.
ORIGIN = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                    r"([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?")


def github_repo(repo: Path) -> str:
    """OWNER/NAME of `origin`: the repository that is written, whatever gh's default or GH_REPO says."""
    url = git("remote", "get-url", "origin", repo=repo).strip()
    match = ORIGIN.fullmatch(url)
    if not match:
        raise ValueError("origin is not a github.com repository")
    return match[1]


def api(repo: Path, method: str, path: str, body: dict | None = None):
    """One REST call on `origin`'s repository with the session's `gh` credential."""
    command = ["gh", "api", "-X", method, f"repos/{github_repo(repo)}/{path}"]
    if body is not None:
        command += ["--input", "-"]
    result = subprocess.run(command, cwd=repo, input=json.dumps(body) if body is not None else None,
                            capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(f"{' '.join(command[:5])} failed: {result.stderr.strip() or result.stdout.strip()}")
    return json.loads(result.stdout) if result.stdout.strip() else None  # a dispatch answers nothing


class BumpRequired(ValueError):
    """The current manifest version has no taggable bump at the latest plugin change."""


def require_free_tag(repo: Path, tag: str, commit: str, existing: Container[str]) -> None:
    """Refuse a tag that `origin` has. A local one, left by a push that failed, must stand for `commit`."""
    if tag in existing:
        raise ValueError(f"tag {tag} already exists: a release is never retagged (immutability)")
    if git("tag", "--list", tag, repo=repo).strip():
        local = git("rev-parse", f"refs/tags/{tag}^{{commit}}", repo=repo).strip()
        if local != commit:
            raise ValueError(f"the local tag {tag} stands for {local}, not for {commit}, and origin has no such tag: "
                             f"delete it with git tag -d {tag}")


def plan_tag(repo: Path, plugin: str, rev: str, existing: Container[str]) -> tuple[str, str]:
    """Return (tag, commit) for the plugin's version at `rev`, or raise ValueError.

    `existing` are the tag names that already exist on the remote: git cannot see them
    until fetched, and a tag created there since would make the creation fail late.
    The commit is the latest first-parent commit of `rev` touching the plugin; it must have
    changed the plugin's version relative to its parent."""
    manifest = json.loads(git("show", f"{rev}:{release_plugins.MARKETPLACE}", repo=repo))
    source = {e.get("name"): e.get("source") for e in manifest.get("plugins", [])}.get(plugin)
    if not isinstance(source, str) or not source.startswith("./plugins/"):
        raise ValueError(f"{plugin!r} is not a plugin of this marketplace")
    path = source[2:]
    version = version_at(repo, rev, path)
    if not version:
        raise ValueError(f"{path} has no manifest version at {rev}")
    tag = f"{plugin}/v{version}"
    commit = git("log", "-1", "--first-parent", "--format=%H", rev, "--", path, repo=repo).strip()
    if not commit:
        raise ValueError(f"no commit on {rev} touches {path}")
    if version_at(repo, commit, path) == version_at(repo, f"{commit}^", path):
        raise BumpRequired(
            f"the latest commit touching {path} ({commit[:12]}) did not change its version "
            f"({version}): bump the version in a PR and merge it before tagging")
    require_free_tag(repo, tag, commit, existing)
    # Same rules as the workflow: manifest listing, semver, version at the commit.
    release_plugins.release_for_tag(repo, tag, commit)
    return tag, commit


def require_merge_on(repo: Path, commit: str, rev: str) -> None:
    if commit not in git("rev-list", "--first-parent", rev, repo=repo).split():
        raise ValueError(f"{commit} is not a merge commit on {rev}")


def check_harness_tag(repo: Path, tag: str, commit: str | None, rev: str, existing: Container[str]) -> None:
    """Raise ValueError unless a harness core tag may be created on `commit`. No workflow checks this
    tag afterwards, so the commit PA approved must be named and must be one that a merge put on `rev`."""
    if not commit:
        raise ValueError(f"{tag} needs --expect-commit <full merge commit SHA>")
    require_merge_on(repo, commit, rev)
    require_free_tag(repo, tag, commit, existing)


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    """Whether `newer` contains `older`. A commit this checkout does not have counts as not contained."""
    try:
        git("merge-base", "--is-ancestor", older, newer, repo=repo)
    except RuntimeError:
        return False
    return True


def check_approved_commit(repo: Path, tag: str, commit: str) -> None:
    """Raise unless `tag` stands on `origin` for the commit PA approved, and that commit is on origin/main."""
    check_tag(repo, tag, commit)
    if not is_ancestor(repo, commit, "origin/main"):
        raise ValueError(f"{commit} is not on origin/main")


def fetch_branches(repo: Path) -> None:
    """Fetch `origin`'s branches with their whole history: in a shallow clone, which cloud sessions use, the
    oldest commit looks like the one that changed every file. Not --tags: git refuses to replace a
    local copy of `stable`, which moves."""
    shallow = git("rev-parse", "--is-shallow-repository", repo=repo).strip() == "true"
    git("fetch", "--quiet", "--no-tags", *(["--unshallow"] if shallow else []), "origin", repo=repo)


def remote_tags(repo: Path) -> dict[str, str]:
    """Return {tag name: the commit it stands for} on `origin`, annotated tags peeled."""
    tags = {}
    for line in git("ls-remote", "--tags", "origin", repo=repo).splitlines():
        sha, _, ref = line.partition("\t")
        if ref.startswith("refs/tags/"):
            # The peeled line `<name>^{}` follows the annotated tag's own line and replaces it.
            tags[ref[len("refs/tags/"):].removesuffix("^{}")] = sha
    return tags


def run_workflow(repo: Path, **inputs: str) -> str | None:
    """Start the Release write workflow on `main`, wait for its end and return None, or what went wrong.
    An answer other than success can hide a write that took effect, so the caller reads GitHub back
    and only then reports it. The request word in the run's title tells this run from any other."""
    request = secrets.token_hex(8)
    problem = None
    try:
        api(repo, "POST", f"actions/workflows/{WRITE_WORKFLOW}/dispatches",
            {"ref": "main", "inputs": {**inputs, "request": request}})
        print(f"started the {WRITE_WORKFLOW} workflow, request {request}")
    except RuntimeError as exc:
        problem = str(exc)
        if REFUSED.search(problem):
            return problem
    run, deadline = None, time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            runs = api(repo, "GET", f"actions/workflows/{WRITE_WORKFLOW}/runs?event=workflow_dispatch&per_page=30")
        except (RuntimeError, ValueError) as exc:
            problem = str(exc)
        else:
            run = next((item for item in runs["workflow_runs"] if request in item["display_title"]), None)
            if run and run["status"] == "completed":
                return None if run["conclusion"] == "success" else f"the workflow ended with {run['conclusion']}: read {run['html_url']}"
        time.sleep(POLL_SECONDS)
    where = run["html_url"] if run else problem or "its run is not listed yet"
    return f"no result after {WAIT_SECONDS} s, and the workflow may still finish ({where}). Run the inspection again, not this command"


def require_workflow() -> None:
    """`--in-workflow` writes at once, so it works only inside GitHub Actions."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise ValueError("--in-workflow is for the Release write workflow only")


def write(repo: Path, in_workflow: bool, action: Callable[[], object], **inputs: str) -> str | None:
    """Run `action` in the workflow, or start the workflow that does. Return None, or what went
    wrong; the caller then reads GitHub back, which decides."""
    if not in_workflow:
        return run_workflow(repo, **inputs)
    require_workflow()
    try:
        action()
    except (RuntimeError, ValueError) as exc:
        return str(exc)
    return None


def create_tag(repo: Path, tag: str, commit: str, annotated: bool) -> None:
    """Push the tag with the workflow's deploy key, without a local tag."""
    target = commit
    if annotated:
        tagger = git("var", "GIT_COMMITTER_IDENT", repo=repo).strip()
        target = git("mktag", repo=repo, stdin=(
            f"object {commit}\ntype commit\ntag {tag}\ntagger {tagger}\n\n{tag}\n")).strip()
    try:
        git("push", "origin", f"{target}:refs/tags/{tag}", repo=repo)
    except RuntimeError as exc:
        raise RuntimeError(f"{exc}. If a ruleset refused it, PA adds 'Deploy keys' to the bypass list of "
                           "release-tags (docs/releases.md)") from None


def check_tag(repo: Path, tag: str, commit: str, problem: str | None = None) -> None:
    """Read the tag back from `origin`, which decides, whatever `problem` the write reported."""
    found = remote_tags(repo).get(tag)
    if found and found != commit:
        raise RuntimeError(f"origin shows {tag} at {found}, not at {commit}: tell PA")
    if not found:
        raise RuntimeError(f"{tag} is not on origin: {problem or 'tell PA'}")


def main(argv: list[str] | None = None, repo: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", help="plugin name, as listed in the marketplace manifest, or harness-vX.Y")
    parser.add_argument("--dry-run", action="store_true", help="print the tag and commit; create nothing")
    parser.add_argument("--expect-commit", help="refuse if the commit differs from the approved full SHA; required to tag")
    parser.add_argument("--in-workflow", action="store_true", help="push the tag from here; only the Release write workflow passes it")
    args = parser.parse_args(argv)
    harness = HARNESS_TAG.fullmatch(args.target)
    try:
        if not args.dry_run and not FULL_SHA.fullmatch(args.expect_commit or ""):
            raise ValueError("creating a tag needs --expect-commit <full SHA>, the commit PA approved")
        fetch_branches(repo)
        existing = remote_tags(repo)
        if harness:
            tag, commit = args.target, args.expect_commit
            check_harness_tag(repo, tag, commit, "origin/main", existing)
        else:
            tag, commit = plan_tag(repo, args.target, "origin/main", existing)
        if args.expect_commit and commit != args.expect_commit:
            raise ValueError(f"the approved bump was {args.expect_commit}, but the current bump is {commit}")
        print(f"tag-release: {'would create' if args.dry_run else 'creating'} {tag} on {commit[:12]}: "
              f"{git('log', '-1', '--format=%s', commit, repo=repo).strip()}")
        if not args.dry_run:
            problem = write(repo, args.in_workflow, lambda: create_tag(repo, tag, commit, annotated=bool(harness)),
                            operation="tag", target=args.target, commit=commit)
            check_tag(repo, tag, commit, problem)
            print(f"tag-release: created {tag}" + ("" if harness else "; the Release workflow now drafts it"))
    except (ValueError, RuntimeError) as exc:
        print(f"tag-release: FAIL: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
