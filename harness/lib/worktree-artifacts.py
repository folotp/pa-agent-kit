"""Identify disposable artifacts in a NUL-delimited git status for a merged worktree."""

import csv
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


FINDER_HEADER = bytes.fromhex("0000000142756431")
VENV_IGNORE = b"# Created by venv; see https://docs.python.org/3/library/venv.html\n*\n"
UV_CACHE_HEADER = b"Signature: 8a477f597d28d172789f06886806bc55"
# The empty folder Claude Code leaves under `.claude` in a worktree a session entered.
CLAUDE_WRITES = (".claude", ".cc-writes")
ACTIVATORS = {
    "Activate.ps1", "activate", "activate.bat", "activate.csh", "activate.fish",
    "activate.nu", "activate.ps1", "activate.xsh", "activate_this.py", "deactivate.bat", "pydoc.bat",
}


def regular(path):
    """Recognize a plain file without opening a symlink or a special file."""
    return stat.S_ISREG(path.lstat().st_mode)


def metadata(path, limit):
    if not regular(path) or path.stat().st_size > limit:
        raise ValueError("unrecognized metadata")
    return path.read_bytes()


def directory(path):
    return stat.S_ISDIR(path.lstat().st_mode)


def wheel_inventory(site, env):
    """Return installed wheel paths and their recorded size and installation time."""
    files = {}
    for record in site.glob("*.dist-info/RECORD"):
        if not directory(record.parent):
            raise ValueError("linked wheel metadata")
        rows = metadata(record, 8 * 1024 * 1024).decode("utf-8").splitlines(keepends=True)
        recorded_at = record.stat().st_mtime_ns
        for name, digest, size in csv.reader(rows, strict=True):
            path = Path(os.path.abspath(site / name))
            if not path.is_relative_to(env):
                raise ValueError("wheel entry outside the environment")
            if digest and size.isascii() and size.isdecimal():
                files[path] = int(size), recorded_at
            elif path == record or path.suffix == ".pyc" and path.parent.name == "__pycache__":
                files[path] = None
            else:
                raise ValueError("unrecognized wheel entry")
    return files


def generated_venv(env):
    if not directory(env):
        return False
    config = {}
    for line in metadata(env / "pyvenv.cfg", 8192).decode("utf-8").splitlines():
        key, value = line.split(" = ", 1)
        if key in config:
            return False
        config[key] = value
    version = re.fullmatch(r"(3\.\d+)(?:\.\d+)?(?:[a-z]+\d+)?", config.get("version_info", config.get("version", "")))
    home = Path(config.get("home", ""))
    if not version or not home.is_absolute() or config.get("include-system-site-packages") != "false":
        return False
    uv = "uv" in config
    if uv and not (metadata(env / "CACHEDIR.TAG", 4096).splitlines()[:1] == [UV_CACHE_HEADER] and
                   metadata(env / ".gitignore", 128) in (b"*", b"*\n")):
        return False

    bin_dir = env / "bin"
    lib = env / "lib"
    lib_version = lib / f"python{version[1]}"
    site = lib_version / "site-packages"
    if not all(directory(path) for path in (bin_dir, lib, lib_version, site)):
        return False
    interpreter_names = {"python", "python3", f"python{version[1]}"}
    for name in interpreter_names:
        path = bin_dir / name
        if not path.is_symlink():
            return False
        target = path.readlink()
        if target.is_absolute():
            if target.parent != home or target.name not in interpreter_names:
                return False
        elif target.parts not in {(name,) for name in interpreter_names}:
            return False
        # The link must end at the interpreter that `home` names. Comparing resolved parent
        # directories fails for a Homebrew framework build: its `home` is a link farm whose
        # interpreter is itself a link into the framework, so the two parents never match.
        resolved = path.resolve(strict=True)
        try:
            if not os.path.samefile(resolved, home / resolved.name):
                return False
        except OSError:
            return False

    files = wheel_inventory(site, env)
    created = {env / "pyvenv.cfg"}
    if uv:
        created.update({env / ".gitignore", env / "CACHEDIR.TAG"})
        lock = env / ".lock"
        if lock.exists() and regular(lock) and lock.stat().st_size == 0:
            created.add(lock)
    elif (env / ".gitignore").exists():
        if metadata(env / ".gitignore", 128) != VENV_IGNORE:
            return False
        created.add(env / ".gitignore")
    include = env / "include"
    directories = {bin_dir, lib, lib_version, site, include, include / f"python{version[1]}"}
    for path in files:
        directories.update(parent for parent in path.parents if parent.is_relative_to(env))

    # Inspect the complete directory. A generated config can sit beside user data. Wheel
    # inventory checks ownership and size and keeps files edited since installation.
    # Installed payload files are never opened.
    for path in env.rglob("*"):
        if path.is_symlink():
            if path not in {bin_dir / name for name in interpreter_names} and not (
                path == env / "lib64" and path.readlink() == Path("lib")
            ):
                return False
        elif directory(path):
            if path not in directories:
                return False
        elif regular(path):
            if path in files:
                if files[path] is not None:
                    size, recorded_at = files[path]
                    actual = path.stat()
                    if actual.st_size != size or actual.st_mtime_ns > recorded_at:
                        return False
            elif path not in created and not (path.parent == bin_dir and path.name in ACTIVATORS):
                return False
        else:
            return False
    return True


def bytecode_cache(path):
    """Recognize a `__pycache__` directory that holds only regular `*.pyc` files.

    Python regenerates these files, so the directory is disposable. A symlink, a nested
    directory, a special file or any other name fails closed: it may be someone's work.
    """
    return directory(path) and all(
        entry.suffix == ".pyc" and regular(entry) for entry in path.iterdir())


def empty_directory(path):
    """Recognize a real directory with no entries at all: removing it cannot lose any work.

    Emptiness, not provenance, is the proof. Nothing on disk shows which program made the
    folder, and an empty one holds nothing to lose whoever made it. An entry of any kind, or
    a directory the check cannot list, fails closed.
    """
    return directory(path) and next(path.iterdir(), None) is None


def is_claude_writes(relative):
    """True when the worktree-relative path itself is a `.claude/.cc-writes` folder."""
    return relative.parts[-2:] == CLAUDE_WRITES


def claude_writes_folder(relative):
    """The outermost `.claude/.cc-writes` folder that contains or equals `relative`, else None."""
    parts = relative.parts
    for index in range(len(parts) - 1):
        if parts[index:index + 2] == CLAUDE_WRITES:
            return Path(*parts[:index + 2])
    return None


def worktree_artifacts(root, status):
    candidates = set()
    for record in status.split(b"\0"):
        if not record:
            continue
        if not record.startswith(b"!! "):
            raise ValueError("tracked changes or untracked files")
        relative = Path(os.fsdecode(record[3:].rstrip(b"/")))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("invalid Git path")
        # Claude Code leaves this folder under the directory a command ran from, so a session
        # that changed directory leaves one beside the worktree-root copy (#198, #251). Any
        # `.claude/.cc-writes` inside the worktree is recognized; anything Git reports inside
        # it is folded into the folder, which must then be empty, so its contents always keep
        # the worktree. A `.cc-writes` outside a `.claude` directory is not recognized.
        folder = claude_writes_folder(relative)
        if folder:
            candidates.add(folder)
            continue
        # A venv owns everything beneath it, including its own bytecode caches. Elsewhere, Git
        # reports a wholly ignored cache as its directory, or each file when something in it is
        # not ignored; either way the whole directory is verified below.
        for marker in (".venv", "__pycache__"):
            if marker in relative.parts:
                relative = Path(*relative.parts[:relative.parts.index(marker) + 1])
                break
        else:
            if relative.name != ".DS_Store":
                raise ValueError("unrelated ignored files")
        candidates.add(relative)

    for relative in sorted(candidates):
        path = root / relative
        if path.resolve(strict=True) != path:
            raise ValueError("redirected artifact")
        if is_claude_writes(relative) or relative.name in (".venv", "__pycache__"):
            tracked = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z", "--",
                                               f":(literal){relative}"])
            if tracked:
                raise ValueError("tracked artifact")
            if is_claude_writes(relative):
                if not empty_directory(path):
                    raise ValueError("unverified Claude Code session folder")
            elif relative.name == ".venv":
                if not generated_venv(path):
                    raise ValueError("unverified virtual environment")
            elif not bytecode_cache(path):
                raise ValueError("unverified bytecode cache")
        elif not regular(path):
            raise ValueError("unverified Finder metadata")
        else:
            with path.open("rb") as source:
                if source.read(len(FINDER_HEADER)) != FINDER_HEADER:
                    raise ValueError("unverified Finder metadata")
    return sorted(candidates)


if __name__ == "__main__":
    try:
        artifacts = worktree_artifacts(Path(sys.argv[1]).resolve(strict=True), sys.stdin.buffer.read())
    except (OSError, RuntimeError, ValueError, csv.Error, subprocess.CalledProcessError):
        sys.exit(1)
    print(", ".join(repr(str(path)) for path in artifacts))
