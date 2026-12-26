"""A stand-in for the `gh` command, so that no test calls GitHub or needs a login. Not a test module."""
import json
import os
from pathlib import Path


# The account check's two spellings: the shell's `gh api user --jq .login` and the API client's `gh api --include … /user`.
SIGNED_IN = """case " $* " in
  " api user --jq .login ") echo "${GH_LOGIN-folotp-agent}"; [ -n "${GH_LOGIN-x}" ]; exit ;;
  *" --include "*" /user "*) printf 'HTTP/2.0 200 OK\\r\\n\\r\\n{"login":"%s"}' "${GH_LOGIN-folotp-agent}"; exit ;;
esac
"""


def write_gh(directory, script):
    """Put an executable `gh` with the shell `script` in `directory`; returns that directory as a string."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    command = directory / "gh"
    command.write_text("#!/bin/bash\n" + script)
    command.chmod(0o755)
    return str(directory)


def signed_out_gh(directory):
    """A `gh` with no login: it exits 4, as the real one documents."""
    return write_gh(directory, 'echo "To get started with GitHub CLI, please run:  gh auth login" >&2\nexit 4\n')


def answering_gh(directory, status, body, headers=()):
    """A `gh api --include` that prints one answer and records its arguments, input and environment."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    text = body if isinstance(body, str) else json.dumps(body)
    head = "".join(f"{name}: {value}\r\n" for name, value in headers)
    (directory / "answer").write_bytes(f"HTTP/2.0 {status}\r\n{head}\r\n{text}".encode())
    here = f"'{directory}'"
    return write_gh(directory, f"""printf '%s\\0' "$@" >{here}/arguments
env >{here}/environment
cat >{here}/input
cat {here}/answer
[ {status.split()[0]} -lt 400 ]
""")


def first_on_path(directory, environ=None):
    environ = dict(os.environ if environ is None else environ)
    return {**environ, "PATH": f"{directory}{os.pathsep}{environ.get('PATH', os.defpath)}"}
