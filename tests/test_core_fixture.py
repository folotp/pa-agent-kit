"""The dispatcher and gate fixtures install only the core named by the manifest."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repo_fixtures import ROOT, copy_core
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
                    if name.startswith("skills/") and name.endswith("/SKILL.md"):
                        for client in (".agents", ".claude"):
                            skill = root / client / name
                            self.assertTrue(skill.samefile(core / name), skill)

    def test_core_fixture_rejects_a_tracked_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            core = root / "harness"
            core.mkdir()
            (core / "core.files").write_text("core.files\nlinked\n")
            (core / "unlisted").write_text("outside the core\n")
            (core / "linked").symlink_to("unlisted")
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "add", "--", "harness/core.files", "harness/linked"], check=True)
            with patch("repo_fixtures.ROOT", root):
                with self.assertRaisesRegex(ValueError, "harness/linked is not a regular core file"):
                    copy_core(root / "fixture")
