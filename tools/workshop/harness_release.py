"""Plan one owner-approved release step using fresh GitHub evidence and remote tag refs."""

import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

from tools.workshop.plugins import ending

ROOT = Path(__file__).resolve().parents[2]
PAGE = "https://github.com/folotp/pa-agent-kit/releases"
CD = 'cd "$HOME/Developer/pa-agent-kit" && '


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def inspect(tag, pr, runs, pages, latest, choice, notes_dir, expected_latest=None):
    """Every invocation only prints instructions. Refuse stale or inconsistent evidence."""
    if not re.fullmatch(r"harness-v[0-9]+\.[0-9]+", tag):
        raise ValueError("expected harness-vX.Y")
    if pr["state"] != "MERGED" or pr["baseRefName"] != "main":
        raise ValueError("expected a merged core PR targeting main")
    sha = pr["mergeCommit"]["oid"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("invalid merge SHA")
    git("merge-base", "--is-ancestor", sha, "origin/main")
    matching = [r for r in runs if r["headSha"] == sha and r["event"] == "push"
                and r["headBranch"] == "main" and r["workflowName"] == "Marketplace validation"]
    if not matching or max(matching, key=lambda r: r["databaseId"])["conclusion"] != "success":
        raise ValueError("Marketplace validation on the merge SHA must pass")
    ref = f"refs/tags/{tag}"
    objects = {name: oid for oid, name in (line.split() for line in
               git("ls-remote", "--tags", "origin", ref, ref + "^{}").splitlines())}
    records = [r for page in pages for r in page if r["tag_name"] == tag]
    if len(records) > 1 or (records and ref not in objects):
        raise ValueError("inconsistent tag and release records")
    command = f"/dev-harness-release {tag}"
    if not objects:
        local = git("tag", "--list", tag)
        if local and (git("cat-file", "-t", ref) != "tag" or git("rev-parse", ref + "^{}") != sha):
            raise ValueError("a different local tag exists")
        create = "" if local else f"git tag -a {tag} {sha} -m {tag} && "
        print(CD + create + f"harness/gh-token.sh owner -- git push origin {ref}:{ref}")
        ending(f"verified merged commit {sha} and CI", "approve the annotated tag push", command)
        return
    if objects.get(ref + "^{}") != sha:
        raise ValueError("remote annotated tag does not peel to the approved merge SHA")
    notes = notes_dir / f"folotp-harness-core-release-notes-{tag}.md"
    body = f"Harness core {tag} from merged PR #{int(pr['number'])} ({sha})."
    if not records:
        arg = ["--notes-file", str(notes)] if notes.is_file() else ["--notes", body]
        print(CD + shlex.join(["harness/gh-token.sh", "owner", "--", "gh", "release", "create",
                               tag, "--verify-tag", "--draft", "--title", tag, *arg]))
        print(f"Recovery: {PAGE}/new?tag={tag}. Existing tag and title: {tag}. "
              f"Body: {notes if notes.is_file() else body}. Save as draft.")
        ending(f"verified annotated tag on {sha}", "approve creating the draft", command)
        return
    release, = records
    if release["draft"]:
        make_latest = choice == "yes" or (choice == "unchanged" and latest == tag)
        rid = int(release["id"])
        print(CD + f"harness/gh-token.sh owner -- gh api -X PATCH repos/folotp/pa-agent-kit/releases/{rid} "
              f"-f tag_name={tag} -F draft=false -f make_latest={str(make_latest).lower()}")
        print(f"Recovery: {PAGE}. Edit draft ID {rid}, tag {tag}, title {release['name']!r}. "
              f"Keep the existing notes. Set as latest release: {make_latest}. Publish release.")
        expected = tag if make_latest else latest or "none"
        print(f"Read-back argument: --expected-latest {shlex.quote(expected)}")
        ending(f"verified draft {rid}; current Latest is {latest or 'none'}",
               "confirm Latest choice and approve publication", command)
        return
    if release["immutable"] is not True:
        raise ValueError("published release does not report immutable")
    if expected_latest is None:
        raise ValueError("supply --expected-latest from the approved publication plan before syncing")
    if (latest or "none") != expected_latest:
        raise ValueError(f"Latest read-back is {latest or 'none'}, expected {expected_latest}")
    ending(f"verified published tag {tag}, immutable true, Latest {latest or 'none'}",
           "sync network-config, then ha-config", f"/dev-harness-sync {tag}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--latest", choices=("yes", "no", "unchanged"), default="unchanged")
    parser.add_argument("--expected-latest", help="Latest tag (or none) recorded before publication")
    args = parser.parse_args()
    try:
        values = [json.loads((args.evidence / f"{name}.json").read_text())
                  for name in ("pr", "runs", "releases", "latest")]
        inspect(args.tag, *values, args.latest, Path.home() / "Developer", args.expected_latest)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        print(f"Release inspection incomplete: {exc}. Inspect {PAGE} and refresh evidence.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
