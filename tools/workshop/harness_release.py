"""Plan one release step of the harness core from fresh GitHub evidence and remote tag refs.

The tag and the publication are printed as one exact command each, which the agent runs and the
client's `ask` rule stops for PA. The draft between them needs no approval. A session that does not
act as the agent account gets the same commands behind the owner wrapper, for PA's terminal."""

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

from tools.workshop.plugins import WORKSHOP as REPO, WORKSHOP_URL, agent_session, ask_next, ending, tag_release

ROOT = Path(__file__).resolve().parents[2]
PAGE = f"{WORKSHOP_URL}/releases"
# The PR's tree is tested before the merge; a run on the merge commit is started by hand on main
# (validate.yml has no push trigger, docs/protected-main.md, 'Redundant runs').
RUN_EVENTS = ("push", "workflow_dispatch", "schedule")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def inspect(tag, pr, runs, pages, latest, choice, notes_dir, expected_latest=None, owner=False):
    """Every invocation only prints instructions. Refuse stale or inconsistent evidence. `owner` prints
    the approved steps for PA's terminal instead of the session's own credential."""
    if not tag_release.HARNESS_TAG.fullmatch(tag):
        raise ValueError("expected harness-vX.Y")
    if pr["state"] != "MERGED" or pr["baseRefName"] != "main":
        raise ValueError("expected a merged core PR targeting main")
    sha = pr["mergeCommit"]["oid"]
    if not tag_release.FULL_SHA.fullmatch(sha):
        raise ValueError("invalid merge SHA")
    git("merge-base", "--is-ancestor", sha, "origin/main")
    matching = [r for r in runs if r["headSha"] == sha and r["event"] in RUN_EVENTS
                and r["headBranch"] == "main" and r["workflowName"] == "Marketplace validation"]
    if not matching or max(matching, key=lambda r: r["databaseId"])["conclusion"] != "success":
        # The bot Apps cannot start a workflow, so without the agent account PA does.
        start = (["harness/gh-token.sh", "owner", "--"] if owner else []) + [
            "gh", "api", "-X", "POST", f"repos/{REPO}/actions/workflows/validate.yml/dispatches", "-f", "ref=main"]
        raise ValueError("Marketplace validation on the merge SHA must pass: while main is at that commit, "
                         f"{'PA starts' if owner else 'start'} it with {shlex.join(start)}")
    ref = f"refs/tags/{tag}"
    objects = {name: oid for oid, name in (line.split() for line in
               git("ls-remote", "--tags", "origin", ref, ref + "^{}").splitlines())}
    records = [r for page in pages for r in page if r["tag_name"] == tag]
    if len(records) > 1 or (records and ref not in objects):
        raise ValueError("inconsistent tag and release records")
    command = f"/dev-harness-release {tag}"
    if not objects:
        tag_release.check_harness_tag(ROOT, tag, sha, "origin/main", existing=())
        ask_next(["python3", "-B", "scripts/tag-release.py", tag, "--expect-commit", sha], owner,
                 f"verified merged commit {sha} and CI", command)
        return
    if objects.get(ref + "^{}") != sha:
        raise ValueError("remote annotated tag does not peel to the approved merge SHA")
    notes = notes_dir / f"folotp-harness-core-release-notes-{tag}.md"
    body = f"Harness core {tag} from merged PR #{int(pr['number'])} ({sha})."
    if not records:
        text = ["-F", f"body=@{notes}"] if notes.is_file() else ["-f", f"body={body}"]
        create = ["gh", "api", "-X", "POST", f"repos/{REPO}/releases", "-F", "draft=true",
                  "-f", f"tag_name={tag}", "-f", f"name={tag}", *text, "--jq", "{id,tag_name,draft}"]
        print("draft: " + shlex.join((["harness/gh-token.sh", "owner", "--"] if owner else []) + create))
        print(f"Recovery: {PAGE}/new?tag={tag}. Existing tag and title: {tag}. "
              f"Body: {notes if notes.is_file() else body}. Save as draft.")
        ending(f"verified annotated tag on {sha}", "run the printed draft command" if owner else "nothing, the agent creates the draft", command)
        return
    release, = records
    if release["draft"]:
        make_latest = choice == "yes" or (choice == "unchanged" and latest == tag)
        rid = int(release["id"])
        print(f"Recovery: {PAGE}. Edit draft ID {rid}, tag {tag}, title {release['name']!r}. "
              f"Keep the existing notes. Set as latest release: {make_latest}. Publish release.")
        expected = tag if make_latest else latest or "none"
        print(f"Read-back argument: --expected-latest {shlex.quote(expected)}")
        ask_next(["python3", "-B", "scripts/publish-release.py", tag, "--release-id", str(rid), "--expect-commit", sha,
                  "--make-latest", str(make_latest).lower()], owner,
                 f"verified draft {rid}; current Latest is {latest or 'none'}, and this release becomes Latest: {make_latest}", command)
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
        # Release notes wait in PA's checkouts folder; a cloud session has none and uses the evidence directory.
        notes_dir = Path.home() / "Developer"
        notes_dir = notes_dir if notes_dir.is_dir() else args.evidence.resolve()
        inspect(args.tag, *values, args.latest, notes_dir, args.expected_latest,
                owner=not agent_session(ROOT))
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        print(f"Release inspection incomplete: {exc}. Inspect {PAGE} and refresh evidence.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
