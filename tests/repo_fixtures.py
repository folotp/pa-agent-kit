"""Build isolated Git repositories for the workshop tests."""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
