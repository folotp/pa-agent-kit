"""Check the workshop package contains only the supported toolkit components."""

import json
import unittest
from pathlib import Path


class PackageInventoryTest(unittest.TestCase):
    def test_toolkit_package_excludes_retired_release_skill_and_executor(self):
        plugin = Path(__file__).resolve().parents[1]
        inventory = json.loads((plugin / "config/package-files.json").read_text())
        self.assertFalse(any("plugin-release" in path for path in inventory))
        self.assertFalse((plugin / "skills/plugin-release").exists())
        self.assertFalse((plugin / "agents/plugin-release-executor.md").exists())
