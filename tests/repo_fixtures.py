"""Build isolated Git repositories for the workshop tests."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# A stub of `gh api graphql` for the batched pull request reads of harness/lib/branch-cleanup.sh. It
# answers in GitHub's JSON and applies the caller's own --jq program with the real jq. Fixture files
# named by the environment: GH_MERGED_PRS ("<branch> <number> <head> [<updated epoch>]" lines, newest
# first), GH_PR_COMMITS ("<number> <oid>" lines), GH_OPEN_HEADS ("<branch> <number>" lines). GH_MERGED_LIST_FAIL makes the repository-wide read fail.
GH_GRAPHQL_STUB = r"""
import json, os, subprocess, sys, time
args, fields, program = sys.argv[1:], {}, ""
for flag, value in zip(args, args[1:]):
    if flag == "-f":
        key, _, text = value.partition("=")
        fields[key] = text
    elif flag == "--jq":
        program = value
def rows(name):
    path = os.environ.get(name)
    return [line.split() for line in open(path)] if path and os.path.exists(path) else []
commits = {}
for number, oid in rows("GH_PR_COMMITS"):
    commits.setdefault(number, []).append(oid)
def node(state, branch, number, head, updated=None):
    oids = commits.get(number, [])
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(updated or time.time())))
    return {"state": state, "headRefName": branch, "number": int(number), "headRefOid": head, "updatedAt": stamp,
            "commits": {"totalCount": max(1, len(oids)), "nodes": [{"commit": {"oid": o}} for o in oids[:100]]}}
merged = [node("MERGED", *row) for row in rows("GH_MERGED_PRS")]
opened = [node("OPEN", branch, number, "0" * 40) for branch, number in rows("GH_OPEN_HEADS")]
if "b0" in fields:
    repository = {}
    for key, branch in fields.items():
        if key[0] == "b" and key[1:].isdigit():
            for alias, prs, limit in (("m", merged, 50), ("o", opened, 1)):
                repository[alias + key[1:]] = {"nodes": [p for p in prs if p["headRefName"] == branch][:limit]}
elif os.environ.get("GH_MERGED_LIST_FAIL"):
    sys.exit(1)
else:
    start = int(fields.get("after", 0))
    repository = {"pullRequests": {"nodes": merged[start:start + 100],
                  "pageInfo": {"hasNextPage": len(merged) > start + 100, "endCursor": str(start + 100)}}}
answer = json.dumps({"data": {"repository": repository}})
sys.exit(subprocess.run([os.environ["REAL_JQ"], "-r", program], input=answer, text=True).returncode)
"""


def agent_identity():
    """The name and the email that the core's agent-identity file gives every agent commit."""
    return tuple(subprocess.check_output(["git", "config", "-f", str(ROOT / "harness/agent-identity"), f"user.{field}"],
                                         text=True).strip() for field in ("name", "email"))


def install_gh_graphql_stub(bin_dir):
    """Write the stub beside a test's `gh`, which hands it `api graphql`; return its environment."""
    script = bin_dir / "gh-graphql"
    script.write_text(f"#!{sys.executable}\n{GH_GRAPHQL_STUB}")
    script.chmod(0o755)
    return {"REAL_JQ": shutil.which("jq") or "jq"}


def install_macos_grep(bin_dir):
    """Write a `grep` that applies GREP_OPTIONS, as macOS's does and GNU grep no longer does."""
    script = bin_dir / "grep"
    script.write_text("#!/usr/bin/env bash\n"
                      "options=${GREP_OPTIONS:-}\n"
                      "unset GREP_OPTIONS\n"
                      f"exec '{shutil.which('grep')}' $options \"$@\"\n")
    script.chmod(0o755)


def copy_core(destination):
    """Install tracked core files from the checkout, with client bindings at the root."""
    manifest = (ROOT / "harness/core.files").read_text().splitlines()
    paths = [
        ":(literal)harness/" + line
        for line in map(str.strip, manifest) if line and not line.startswith("#")
    ]
    tracked = subprocess.check_output(
        ["git", "-C", str(ROOT), "ls-files", "-z", "--error-unmatch", "--", *paths],
    )
    for name in os.fsdecode(tracked).split("\0")[:-1]:
        path = Path(name)
        source = ROOT / path
        if not source.is_file() or source.resolve() != source:
            raise ValueError(f"{name} is not a regular core file")
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        if path.parts[1] in ("bindings", "reader-bindings"):
            binding = destination.joinpath(*path.parts[2:])
            binding.parent.mkdir(parents=True, exist_ok=True)
            # Point the hooks and fixed reader at the workshop core. The generated policy
            # still covers command spellings for both the workshop and consumers.
            content = target.read_bytes()
            for command in (b"guard", b"github-read"):
                content = content.replace(b"/.harness/" + command, b"/harness/" + command)
            binding.write_bytes(content)
            shutil.copymode(target, binding)
        elif name == "harness/templates/codex-config.toml":
            config = destination / ".codex/config.toml"  # the workshop's own settings are this template
            config.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, config)
        elif name == "harness/templates/dev":
            launcher = destination / "dev"
            launcher.write_bytes(target.read_bytes().replace(b".harness/dev", b"harness/dev"))
            shutil.copymode(target, launcher)

    subprocess.run(
        [destination / "harness/skill-links", "--install"], cwd=destination,
        check=True, capture_output=True,
    )
    (destination / ".claude/skills").symlink_to("../.agents/skills", target_is_directory=True)


def clone_local(git, cwd, source, destination, *, bare=False):
    """Copy Git objects to avoid racing a pack write in the local source."""
    options = ("--bare",) if bare else ()
    return git(cwd, "clone", "-q", "--no-hardlinks", *options, str(source), str(destination))
