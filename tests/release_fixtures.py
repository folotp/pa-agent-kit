"""A stand-in for GitHub's REST API in release tests: a bare repository holds the tags."""
import os
import re
import subprocess
import tempfile
from pathlib import Path
from unittest import mock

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


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/release-write.yml"
RUNS = "actions/workflows/release-write.yml/runs?event=workflow_dispatch&per_page=30"


def workflow_arguments(directory, inputs):
    """The script and arguments that the release-write job for `inputs` runs, by running the step of
    release-write.yml with a `python3` that only prints them."""
    names = {"tag": "Create the tag", "draft": "Draft the release", "publish": "Publish the draft", "pin": "Move stable"}
    text = WORKFLOW.read_text()
    step = re.search(rf"- name: {names[inputs['operation']]}\n(?: +if: .*\n)? +env:\n((?: {{10}}.*\n)+) +run: (.*\n)", text)
    if not step:
        raise AssertionError(f"release-write.yml has no one-line step for {inputs['operation']}")
    env = {name: inputs.get(key, "") for name, key in re.findall(r"(\w+): \$\{\{ inputs\.(\w+) \}\}", step[1])}
    tools = Path(directory) / "workflow-bin"
    tools.mkdir(exist_ok=True)
    (tools / "python3").write_text("#!/bin/sh\nprintf '%s\\0' \"$@\"\n")
    (tools / "python3").chmod(0o755)
    out = subprocess.check_output(["bash", "-e", "-c", step[2]], text=True,
                                  env={"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", **env})
    return out.split("\0")[1:-1]


class FakeGitHub:
    """Replaces tag-release.py's `api`. `calls` records each request; `failure` is raised once by the
    next release write, after it took effect when `applied` is true (GitHub's unclear answers).
    A workflow dispatch runs `workflow(inputs)`, which returns an exit status; `conclusion` overrides it,
    and `unclear_dispatch` is raised after the run did its work."""

    def __init__(self, remote, workflow=None):
        self.remote = remote
        self.workflow = workflow
        self.releases = {}
        self.calls = []
        self.runs = []
        self.conclusion = None
        self.unclear_dispatch = None
        self.failure = None
        self.applied = False

    def api(self, _repo, method, path, body=None):
        self.calls.append((method, path, body))
        if path == RUNS:
            return {"workflow_runs": self.runs}
        if path == "releases?per_page=100":
            return [dict(item) for item in self.releases.values()]
        if method == "GET":
            return dict(self.releases[path])
        if path == "actions/workflows/release-write.yml/dispatches":
            return self.dispatch(body)
        failure, self.failure = self.failure, None
        if path == "releases":
            path = "releases/99"
        if not failure or self.applied:
            self.releases.setdefault(path, {"id": 99}).update(body)
        if failure:
            raise RuntimeError(failure)
        return dict(self.releases[path])

    def dispatch(self, body):
        assert body["ref"] == "main"
        inputs = body["inputs"]
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "GITHUB_RUN_ATTEMPT": "1"}):
            status = self.workflow(inputs)
        if self.unclear_dispatch:
            raise RuntimeError(self.unclear_dispatch)
        self.runs.insert(0, {
            "display_title": f"{inputs['operation']} {inputs['target']} ({inputs['request']})", "status": "completed",
            "conclusion": self.conclusion or ("failure" if status else "success"), "html_url": "https://example.invalid/run"})

    def writes(self):
        """The writes that reach GitHub's release and workflow endpoints."""
        return [call for call in self.calls if call[0] != "GET"]
