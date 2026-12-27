"""Tests of scripts/cloud-env-setup.sh, the setup script of every cloud environment.

The script is sourced, which defines its functions without running them, and the commands that
would reach the network or change the system are replaced by shell functions. Nothing is installed:
HOME, OPT_DIR and PROFILE_DIR point at a temporary directory.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "cloud-env-setup.sh"
DOC = ROOT / "docs" / "harness-core.md"
RAW_URL = "https://raw.githubusercontent.com/folotp/pa-agent-kit/main/scripts/cloud-env-setup.sh"

# macOS's mktemp ignores TMPDIR and writes under /var/folders, which an agent's sandbox refuses (issue #470).
MKTEMP_IN_TMPDIR = 'mktemp() { command mktemp "$@" "$TMPDIR/tmp.XXXXXXXXXX"; }\n'

# Every install step succeeds without doing anything; a test then redefines the one it is about.
NO_INSTALLS = """
has_root() { :; }
write_login_path() { :; }
install_apt_tools() { :; }
install_node() { :; }
install_uv() { :; }
install_actionlint() { :; }
install_lsp_servers() { :; }
install_mise() { printf '#!/bin/sh\\necho "mise $*" >> "$CALLS"\\n' > "$BIN_DIR/mise"; chmod +x "$BIN_DIR/mise"; }
"""

# A `node` archive for install_node: `curl` writes it, and NODE_SHA256 is set to its checksum.
FAKE_NODE_ARCHIVE = """
mkdir -p "$HOME/src/node/bin"
for tool in node npm npx corepack; do
  printf '#!/bin/sh\\necho fake-%s\\n' "$tool" > "$HOME/src/node/bin/$tool"
  chmod +x "$HOME/src/node/bin/$tool"
done
mkdir -p "$HOME/src/node/lib/node_modules/npm"
tar -cJf "$HOME/node.tar.xz" -C "$HOME/src" node
curl() { while [ "$1" != -o ]; do shift; done; cp "$HOME/node.tar.xz" "$2"; }
as_root() { "$@"; }
is_linux_x64() { :; }
NODE_SHA256="$(sha256sum "$HOME/node.tar.xz" | cut -d' ' -f1)"
mkdir -p "$BIN_DIR"
"""


# A `uv` package as pip leaves it, for install_uv: `pip install` itself does nothing. `$1` is the folder
# pip installed into, with its `bin` and `site` folders, and `$2` the version the binary reports.
FAKE_UV_PACKAGE = """
fake_uv() {
  mkdir -p "$1/bin" "$1/site/uv-$UV_VERSION.dist-info" "$BIN_DIR"
  printf 'Name: uv\\nVersion: %s\\n' "$UV_VERSION" > "$1/site/uv-$UV_VERSION.dist-info/METADATA"
  echo '../bin/uv,,' > "$1/site/uv-$UV_VERSION.dist-info/RECORD"
  printf '#!/bin/sh\\necho "uv %s (test)"\\n' "$2" > "$1/bin/uv"
  chmod +x "$1/bin/uv"
  export PYTHONPATH="$1/site"
}
python3() { if [ "$1" = -m ]; then return 0; fi; command python3 "$@"; }
"""

class CloudEnvSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.calls = self.tmp / "calls"
        self.cwd = self.tmp / "cwd"
        for name in ("home", "opt", "profile.d", "cwd"):
            (self.tmp / name).mkdir()

    def bash(self, body, **variables):
        """Source the script with its directories redirected, then run `body`.

        In `body`, read an array that may be empty as `${name[*]-}`: the script sets `-u`, under which
        macOS's bash 3.2 calls an empty array unbound."""
        text = f'{MKTEMP_IN_TMPDIR}source "{SCRIPT}"\nOPT_DIR="{self.tmp}/opt"\nPROFILE_DIR="{self.tmp}/profile.d"\n{body}'
        return self.run_isolated("bash", "-c", text, **variables)

    def run_isolated(self, *command, **variables):
        """Run a command that sees the temporary HOME and none of the session's other variables."""
        environment = {"HOME": str(self.tmp / "home"), "PATH": os.environ["PATH"], "CALLS": str(self.calls),
                       "TMPDIR": str(self.tmp)}
        environment.update(variables)
        return subprocess.run(command, cwd=self.cwd, env=environment, capture_output=True, text=True)

    def add_repository(self):
        """Make the current directory look like a checkout that uses the harness core."""
        (self.cwd / "mise.toml").write_text("")
        dev = self.cwd / "dev"
        dev.write_text('#!/bin/sh\necho "dev $*" >> "$CALLS"\n')
        dev.chmod(0o755)

    def recorded(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def test_sourcing_runs_nothing(self):
        result = self.bash("")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual(list((self.tmp / "home").iterdir()), [])

    def test_a_truncated_download_runs_nothing(self):
        lines = SCRIPT.read_text().splitlines(keepends=True)
        partial = self.tmp / "partial.sh"
        partial.write_text("".join(lines[:-4]))
        self.assertIn("main()", partial.read_text())
        result = self.run_isolated("bash", str(partial))
        self.assertEqual(result.stdout, "")
        self.assertEqual(list((self.tmp / "home").iterdir()), [])

    def test_a_failed_step_is_named_and_neither_stops_the_script_nor_fails_it(self):
        result = self.bash(NO_INSTALLS + "install_node() { return 1; }\ninstall_uv() { false; }\nmain")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("==> LSP servers", result.stdout)
        self.assertRegex(result.stdout, r"2 failed step\(s\): Node\.js v\S+ uv ")

    def test_without_a_repository_only_the_base_tools_are_installed(self):
        result = self.bash(NO_INSTALLS + "main")
        self.assertIn("No repository tools installed", result.stdout)
        self.assertIn("Setup finished.", result.stdout)
        self.assertEqual(self.recorded(), [])

    def test_a_harness_repository_gets_its_locked_tools(self):
        self.add_repository()
        result = self.bash(NO_INSTALLS + "main")
        self.assertIn("Setup finished.", result.stdout)
        self.assertEqual(self.recorded(), ["mise trust mise.toml", "dev setup"])

    def test_without_mise_the_repository_step_is_skipped(self):
        self.add_repository()
        result = self.bash(NO_INSTALLS + "install_mise() { return 1; }\nmain")
        self.assertRegex(result.stdout, r"1 failed step\(s\): mise ")
        self.assertEqual(self.recorded(), [])

    def test_a_download_with_another_checksum_is_removed(self):
        target = self.tmp / "file"
        result = self.bash(f'curl() {{ echo other > "{target}"; }}\ndownload_verified url {"0" * 64} "{target}"')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target.exists())

    def test_node_comes_before_the_node_of_the_image(self):
        (self.tmp / "profile.d" / "nodejs.sh").write_text('export PATH="/image/node:$PATH"\n')
        login = f'for f in "{self.tmp}"/profile.d/*.sh; do . "$f"; done; command -v node'
        result = self.bash(FAKE_NODE_ARCHIVE + "write_login_path && install_node && install_node && " + login)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["fake-node", "fake-node", f"{self.tmp}/home/.local/bin/node"])

    def test_a_global_npm_install_of_the_session_lands_on_its_path(self):
        self.bash(FAKE_NODE_ARCHIVE + "install_node")
        npmrc = next((self.tmp / "opt").glob("node-*/lib/node_modules/npm/npmrc"))
        self.assertEqual(npmrc.read_text(), f"prefix={self.tmp}/home/.local\n")

    def test_the_servers_install_beside_a_pyright_the_image_already_has(self):
        # npm refuses the whole installation when its prefix already has one of the commands.
        result = self.bash("""
mkdir -p "$BIN_DIR"
echo image > "$BIN_DIR/pyright"
npm() {
  while [ "$1" != --prefix ]; do shift; done
  [ ! -e "$2/bin/pyright" ] || return 1
  mkdir -p "$2/bin"
  for name in pyright "${LSP_COMMANDS[@]}"; do echo npm > "$2/bin/$name"; chmod +x "$2/bin/$name"; done
}
install_lsp_servers && cat "$BIN_DIR/pyright" "$BIN_DIR/pyright-langserver" "$BIN_DIR/yaml-language-server"
""")
        self.assertEqual((result.returncode, result.stdout.split()), (0, ["image", "npm", "npm"]), result.stderr)

    def test_a_node_archive_with_another_checksum_installs_nothing(self):
        result = self.bash(FAKE_NODE_ARCHIVE + f"NODE_SHA256={'0' * 64}\ninstall_node")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list((self.tmp / "opt").iterdir()), [])
        self.assertFalse((self.tmp / "home" / ".local" / "bin" / "node").is_symlink())

    def test_the_identity_report_names_variables_and_never_a_value(self):
        result = self.bash("report_agent_identity", GIT_AUTHOR_NAME="a-value")
        self.assertEqual(result.returncode, 0)
        self.assertIn("GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL", result.stdout)
        self.assertNotIn("GIT_AUTHOR_NAME", result.stdout)
        self.assertNotIn("a-value", result.stdout)

    def test_only_missing_packages_are_installed_and_one_failure_leaves_the_others(self):
        result = self.bash(
            'has_root() { :; }\nas_root() { echo "$*" >> "$CALLS"; case "$*" in *absent-one) return 1 ;; esac; }\n'
            'install_apt_tools bash absent-one absent-two\necho "failed: ${failures[*]-}"')
        self.assertEqual([call.split()[-1] for call in self.recorded()], ["-qq", "absent-one", "absent-two"])
        self.assertIn("failed: absent-one\n", result.stdout)

    def test_present_packages_need_no_package_lists(self):
        self.bash('as_root() { echo "$*" >> "$CALLS"; }\ninstall_apt_tools bash')
        self.assertEqual(self.recorded(), [])

    def test_a_verified_mise_is_not_downloaded_again(self):
        result = self.bash(
            'is_linux_x64() { :; }\ncurl() { echo curl >> "$CALLS"; return 1; }\nmkdir -p "$BIN_DIR"\n'
            'echo mise > "$BIN_DIR/mise"\nMISE_SHA256="$(sha256sum "$BIN_DIR/mise" | cut -d" " -f1)"\n'
            'install_mise || exit 1\necho changed > "$BIN_DIR/mise"\n! install_mise')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded(), ["curl"])

    def test_a_tools_folder_takes_every_install_and_leaves_the_home_folder_alone(self):
        tools = self.tmp / "tools with space"
        self.add_repository()
        result = self.bash(NO_INSTALLS + "main", CLOUD_TOOLS_DIR=str(tools))
        self.assertIn("Setup finished.", result.stdout, result.stderr)
        self.assertTrue((tools / "bin" / "mise").is_file())
        self.assertEqual(list((self.tmp / "home").iterdir()), [])
        self.assertEqual(self.recorded(), ["mise trust mise.toml", "dev setup"])

    def test_the_session_reads_the_tools_folder_from_env_sh(self):
        tools = self.tmp / "tools with space"
        self.bash(NO_INSTALLS + "main", CLOUD_TOOLS_DIR=str(tools))
        session = self.run_isolated("bash", "-c", '. "$1" && env', "bash", str(tools / "env.sh"))
        variables = dict(line.split("=", 1) for line in session.stdout.splitlines() if "=" in line)
        self.assertTrue(variables["PATH"].startswith(f"{tools}/bin:"), session.stderr)
        # pip's commands land in "$PYTHONUSERBASE/bin", which is the folder on PATH.
        self.assertEqual(variables["PYTHONUSERBASE"], str(tools))
        for name in ("MISE_DATA_DIR", "MISE_CACHE_DIR", "MISE_STATE_DIR", "MISE_CONFIG_DIR", "UV_CACHE_DIR",
                     "ORGANON_DEV_ENV_DIR", "XDG_CACHE_HOME", "XDG_STATE_HOME", "npm_config_cache", "GOPATH"):
            self.assertTrue(variables.get(name, "").startswith(f"{tools}/"), name)

    def test_a_relative_tools_folder_installs_nothing_and_does_not_fail_the_session(self):
        result = self.bash(NO_INSTALLS + "main", CLOUD_TOOLS_DIR="tools")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"1 failed step\(s\): tools folder")
        self.assertNotIn("==> Node.js", result.stdout)
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_without_root_the_steps_that_need_it_are_skipped_and_not_failed(self):
        result = self.bash(NO_INSTALLS + 'has_root() { false; }\nwrite_login_path() { echo login >> "$CALLS"; }\nmain')
        self.assertIn("Skipped: login shell PATH\n", result.stdout, result.stderr)
        self.assertIn("Setup finished.", result.stdout)
        self.assertEqual(self.recorded(), [])

    def test_missing_packages_are_left_out_without_root(self):
        result = self.bash('has_root() { false; }\nas_root() { echo "$*" >> "$CALLS"; }\n'
                           'install_apt_tools bash absent-one\necho "failed: ${failures[*]-}; skipped: ${skipped[*]-}"')
        self.assertIn("failed: ; skipped: absent-one\n", result.stdout)
        self.assertEqual(self.recorded(), [])

    def test_without_root_a_missing_jq_is_a_failure(self):
        result = self.bash('has_root() { false; }\ncommand() { return 1; }\n'
                           'install_apt_tools jq shfmt\necho "failed: ${failures[*]-}; skipped: ${skipped[*]-}"')
        self.assertIn("failed: jq; skipped: shfmt\n", result.stdout, result.stderr)

    def test_a_writable_folder_needs_no_root_for_node(self):
        result = self.bash(FAKE_NODE_ARCHIVE + 'as_root() { return 1; }\ninstall_node')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["fake-node"])

    def test_another_program_called_go_is_not_run_as_the_go_toolchain(self):
        # Fake programs only: a real `go` writes under HOME from a background process.
        other, toolchain = self.tmp / "other" / "bin", self.tmp / "goroot" / "bin"
        for directory, output in ((other, "Go: Unknown option: version"), (toolchain, "go version go1.0 linux/amd64")):
            directory.mkdir(parents=True)
            (directory / "go").write_text(f'#!/bin/sh\necho "{output}"\n')
            (directory / "go").chmod(0o755)
        path = f"{other}:{os.environ['PATH']}"
        result = self.bash(f'GO_DIR="{toolchain.parent}"\nfind_go', PATH=path)
        self.assertEqual(result.stdout, f"{toolchain}/go\n", result.stderr)
        result = self.bash(f'GO_DIR="{self.tmp}/none"\ninstall_actionlint && echo "skipped: ${{skipped[*]-}}"', PATH=path)
        self.assertIn("skipped: actionlint", result.stdout, result.stderr)

    def test_the_linked_uv_is_the_one_pip_installed(self):
        result = self.bash(FAKE_UV_PACKAGE + 'fake_uv "$HOME/pip" "$UV_VERSION"\ninstall_uv && readlink "$BIN_DIR/uv"')
        self.assertEqual(result.stdout.splitlines()[-1], f"{self.tmp}/home/pip/bin/uv", result.stderr)

    def test_a_uv_pip_put_in_the_tools_folder_is_left_in_place(self):
        result = self.bash(FAKE_UV_PACKAGE + 'BIN_DIR="$HOME/tools/bin"\nfake_uv "$HOME/tools" "$UV_VERSION"\n'
                           'install_uv && test ! -L "$BIN_DIR/uv"')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_uv_of_another_version_is_a_failure(self):
        result = self.bash(FAKE_UV_PACKAGE + 'fake_uv "$HOME/pip" 0.0.1\ninstall_uv')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expected uv", result.stderr)

    def test_the_uv_pin_is_accepted_by_the_organon_plugin(self):
        pin = re.search(r'^UV_VERSION="(\S+)"$', SCRIPT.read_text(), re.M).group(1)
        toolchain = json.loads((ROOT / "plugins" / "organon" / "config" / "toolchain.json").read_text())
        version = lambda text: tuple(int(part) for part in text.split("."))
        self.assertGreaterEqual(version(pin), version(toolchain["uv"]["minimum"]))


class PastedLineTests(unittest.TestCase):
    """The line PA pastes into an environment, as docs/harness-core.md gives it."""

    def run_line(self, curl):
        lines = [line for line in DOC.read_text().splitlines() if RAW_URL in line and "curl" in line]
        self.assertEqual(len(lines), 1, "the documentation gives the line exactly once")
        with tempfile.TemporaryDirectory() as temporary:
            return subprocess.run(["bash", "-c", f"{MKTEMP_IN_TMPDIR}{curl}\n{lines[0]}"], cwd=temporary,
                                  env={**os.environ, "TMPDIR": temporary}, capture_output=True, text=True)

    def test_it_runs_the_downloaded_script(self):
        result = self.run_line('curl() { while [ "$1" != -o ]; do shift; done; echo "echo ran" > "$2"; }')
        self.assertEqual((result.returncode, result.stdout), (0, "ran\n"))

    def test_a_failed_download_is_reported_and_does_not_block_the_session(self):
        result = self.run_line("curl() { return 22; }")
        self.assertEqual(result.returncode, 0)
        self.assertIn("continuing", result.stdout)


if __name__ == "__main__":
    unittest.main()
