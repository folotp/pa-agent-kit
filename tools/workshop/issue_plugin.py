#!/usr/bin/env python3
"""Generate the skills of the `github-issues` plugin from the harness core (harness ADR 0001, D11, 'Distribution').

    python3 -B tools/workshop/issue_plugin.py --write   # copy the core's skills into plugins/github-issues/skills/
    python3 -B tools/workshop/issue_plugin.py --check   # fail when the copies differ; writes nothing

The plugin carries the skills into chat clients, which have no checkout. The core's copy is the source: edit that one
and run `--write`. The manifests, README and changelog of the plugin are written by hand.

A copy differs from its source only in its links out of the skill's folder, which would lead nowhere in an installed
plugin: they become links to the same file on GitHub.
"""

import argparse
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ("github-issues", "dev-file-upstream")
PLUGIN_SKILLS = Path("plugins/github-issues/skills")
BLOB = "https://github.com/folotp/pa-agent-kit/blob/main/"
RELATIVE_LINK = re.compile(r"\]\((\.\./[^)\s]+)\)")


def published(source, root):
    """The bytes of `source` as the plugin carries them."""
    data = source.read_bytes()
    if source.suffix != ".md":
        return data

    def absolute(match):
        path, mark, heading = match[1].partition("#")
        target = Path(os.path.normpath(source.parent / path))
        return "](%s%s%s%s)" % (BLOB, target.relative_to(root).as_posix(), mark, heading)

    return RELATIVE_LINK.sub(absolute, data.decode("utf-8")).encode("utf-8")


def expected(root):
    """{path under the plugin's skills folder: bytes} for every file of the packaged skills."""
    core = root / "harness" / "skills"
    return {source.relative_to(core): published(source, root)
            for name in SKILLS for source in sorted((core / name).rglob("*")) if source.is_file()}


def differences(root):
    """What `--write` would change, one line per file."""
    folder, wanted = root / PLUGIN_SKILLS, expected(root)
    found = {path.relative_to(folder) for path in folder.rglob("*") if path.is_file() or path.is_symlink()}
    lines = ["%s: not a file of the core's skills" % path for path in found - wanted.keys()]
    for path, data in wanted.items():
        copy = folder / path
        if path not in found:
            lines.append("%s: missing" % path)
        elif copy.is_symlink() or copy.read_bytes() != data:
            lines.append("%s: differs from harness/skills/%s" % (path, path))
    return sorted(lines)


def write(root):
    folder = root / PLUGIN_SKILLS
    if folder.exists():
        shutil.rmtree(folder)
    for path, data in expected(root).items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes(data)


def main(args):
    parser = argparse.ArgumentParser(description="The generated skills of plugins/github-issues.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    if parser.parse_args(args).write:
        write(ROOT)
        print("issue-plugin: %s written from harness/skills" % PLUGIN_SKILLS)
        return 0
    found = differences(ROOT)
    for line in found:
        print("issue-plugin: " + line, file=sys.stderr)
    if found:
        print("issue-plugin: edit harness/skills, then run python3 -B tools/workshop/issue_plugin.py --write",
              file=sys.stderr)
        return 1
    print("issue-plugin: %s matches harness/skills" % PLUGIN_SKILLS)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
