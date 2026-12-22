"""The dispatcher and gate fixtures install only the core named by the manifest."""

import os
import subprocess
import unittest

from repo_fixtures import ROOT
from test_dev import FixtureRepo
from test_gate import GOOD_GATE, MISE_LOCATIONS, ReleaseFixture, ScriptFixture


class CoreFixtureTest(unittest.TestCase):
    @unittest.skipUnless(any(os.access(path, os.X_OK) for path in MISE_LOCATIONS), "mise not in a fixed location")
    def test_core_fixtures_copy_only_manifest_files_and_mirror_bindings(self):
        source = ROOT / "harness"
        manifest = {
            line for line in map(str.strip, (source / "core.files").read_text().splitlines())
            if line and not line.startswith("#")
        }
        tracked = subprocess.check_output(["git", "-C", str(source), "ls-files", "-z"])
        expected = {
            name for name in os.fsdecode(tracked).split("\0")[:-1]
            if name in manifest or any(entry.endswith("/") and name.startswith(entry) for entry in manifest)
        }
        fixtures = {
            "dispatcher": FixtureRepo(self, 'profile = "plugin"\ntools = ["python3"]\n').dir,
            "gate settings": ScriptFixture(self, GOOD_GATE).dir,
            "gate release": ReleaseFixture(self).work,
        }
        for label, root in fixtures.items():
            with self.subTest(fixture=label):
                core = root / "harness"
                installed = {path.relative_to(core).as_posix() for path in core.rglob("*") if path.is_file()}
                self.assertEqual(installed, expected)
                for name in sorted(expected):
                    directory, _, relative = name.partition("/")
                    if directory in ("bindings", "reader-bindings"):
                        binding = (source / name).read_bytes()
                        binding = binding.replace(b"/.harness/guard", b"/harness/guard")
                        binding = binding.replace(b"/.harness/github-read", b"/harness/github-read")
                        self.assertEqual((root / relative).read_bytes(), binding, relative)
