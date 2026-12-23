"""A stand-in for GitHub's REST API in release tests: a bare repository holds the tags."""
import subprocess
import tempfile
from pathlib import Path

from repo_fixtures import clone_local


def git(repo, *args, **kwargs):
    return subprocess.check_output(["git", *args], cwd=repo, text=True, **kwargs).strip()


def disposable_checkout(test):
    """Return (remote, checkout) for one test: a bare repository, and a clone that can commit."""
    directory = tempfile.TemporaryDirectory(prefix="release-")
    test.addCleanup(directory.cleanup)
    root = Path(directory.name)
    remote, repo = root / "remote.git", root / "work"
    git(root, "init", "-q", "--bare", "-b", "main", str(remote))
    clone_local(git, root, remote, repo)
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "config", "user.name", "Test")
    return remote, repo


class FakeGitHub:
    """Replaces tag-release.py's `api`. `calls` records each request; `failure` is raised once by the
    next write, after the write took effect when `applied` is true (GitHub's unclear answers)."""

    def __init__(self, remote):
        self.remote = remote
        self.releases = {}
        self.calls = []
        self.failure = None
        self.applied = False

    def api(self, _repo, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET":
            return dict(self.releases[path])
        failure, self.failure = self.failure, None
        if failure and not self.applied:
            raise RuntimeError(failure)
        response = self.write(path, body)
        if failure:
            raise RuntimeError(failure)
        return response

    def write(self, path, body):
        if path == "git/tags":
            text = (f"object {body['object']}\ntype {body['type']}\ntag {body['tag']}\n"
                    f"tagger Test <test@example.invalid> 0 +0000\n\n{body['message']}\n")
            return {"sha": git(self.remote, "mktag", input=text)}
        if path == "git/refs":
            git(self.remote, "update-ref", body["ref"], body["sha"], "")
            return {}
        if path.startswith("git/refs/tags/"):
            ref = path.removeprefix("git/")
            old = git(self.remote, "rev-parse", f"{ref}^{{commit}}")
            if not body["force"] and git(self.remote, "merge-base", old, body["sha"]) != old:
                raise RuntimeError("Update is not a fast forward (HTTP 422)")
            git(self.remote, "update-ref", ref, body["sha"])
            return {}
        self.releases[path].update(body)
        return dict(self.releases[path])
