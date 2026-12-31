"""Cross-check the discoverable commands, the sealed core and the guard's instructions."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

import test_guard
from test_guard import ALWAYS_DENIED, RELEASES, claude, run_guard

CORE = Path(__file__).resolve().parents[1] / "harness"


class DevCommandsTest(unittest.TestCase):
    def test_index_lists_each_shipped_skill_and_its_dependencies_exist(self):
        manifest = (CORE / "core.files").read_text().splitlines()
        self.assertIn("skills/", manifest)
        with tempfile.TemporaryDirectory() as home:
            env = {**os.environ, "HOME": home, "GH_CONFIG_DIR": home}
            for args in (["list", "--check"], ["list"]):
                listing = subprocess.check_output([CORE / "commands", *args], cwd=CORE.parent,
                                                  env=env, text=True)
        for skill in (CORE / "skills").iterdir():
            with self.subTest(skill=skill.name):
                _, metadata, body = (skill / "SKILL.md").read_text().split("---", 2)
                self.assertTrue(skill.name.startswith("dev-") or re.search(r"(?m)^  audience: agents$", metadata))
                self.assertIn(f"name: {skill.name}", metadata.splitlines())
                self.assertRegex(metadata, r"(?m)^description: \S")
                self.assertEqual(len(re.findall(r"(?m)^\s+/" + re.escape(skill.name) + r"\s", listing)), 1)
                references = set(re.findall(r"(?:<core>|\.harness)/([\w./-]+)", body))
                if "./dev " in body:
                    references.add("dev")
                if skill.name != "dev-read-github-actions-log":  # it needs only gh
                    self.assertTrue(references)
                for path in references:
                    self.assertTrue(any(path == entry or entry.endswith("/") and path.startswith(entry)
                                        for entry in manifest), f"{path} is not shipped by core.files")
                    self.assertTrue((CORE / path).is_file())

    def test_failed_actions_log_recipe_reports_missing_text(self):
        skill = CORE / "skills/dev-read-github-actions-log/SKILL.md"
        recipe = re.search(r"```bash\n(failed_log=.*?)\n```", skill.read_text(), re.S)[1]
        fake_gh = 'gh() { printf "%s" "$FIXTURE_LOG"; return "$FIXTURE_STATUS"; }\n'
        for output, status, expected_status, missing in (
            ("", 0, 1, True),
            (" \t\n", 0, 1, True),
            ("job failed", 0, 0, False),
            ("", 7, 7, False),
        ):
            with self.subTest(output=output, status=status):
                result = subprocess.run(
                    ["bash", "-c", fake_gh + recipe], text=True, capture_output=True,
                    env={**os.environ, "FIXTURE_LOG": output, "FIXTURE_STATUS": str(status),
                         "run_id": "123", "repo": "fixture/project"},
                )
                self.assertEqual(result.returncode, expected_status)
                self.assertEqual("log text is missing" in result.stderr, missing)
                self.assertEqual(result.stdout, "job failed\n" if expected_status == 0 else "")

    def test_user_facing_scripts_end_with_the_next_step(self):
        # Refusals exercise the public entry points without a login, a push or a release.
        for script, args in {
            "dev": ["check", "extra"], "gate": ["unknown"],
            "git-prune-merged.sh": ["--help"], "commands": ["unknown"], "harness-sync": ["--help"],
            "git-prune-abandoned.sh": ["--help"],
        }.items():
            with self.subTest(script=script):
                run = subprocess.run([CORE / script, *args], cwd=CORE.parent, text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual([line.split(": ", 1)[0] for line in run.stdout.strip().splitlines()[-3:]],
                                 ["done", "left for PA", "next"])

    def test_every_denial_names_the_sanctioned_way(self):
        """24i's refusal rule: each reason names a /dev- command or a `command` to run."""
        sanctioned = re.compile(r"/dev-[a-z]+(-[a-z]+)*|`[^`]+`")
        results = [run_guard("claude", claude(c)) for c in ALWAYS_DENIED + test_guard.GuardTest.BRANCH_FORCE_DELETES]
        results += [run_guard("claude", claude(c, "dontAsk")) for c in RELEASES]
        results += [
            run_guard("claude", claude("git status"), path="/nonexistent"),
            run_guard("claude", "not json"),
            run_guard("gemini", claude("git status")),
            run_guard("claude", claude(["ls"])),
            run_guard("claude", claude("ls " + "x" * 200_000)),
        ]
        for result in results:
            with self.subTest(result.stderr):
                self.assertEqual(result.returncode, 2)
                self.assertRegex(result.stderr, sanctioned)
                # The two release commands exist in the workshop only.
                for name in re.findall(r"/(dev-[a-z-]+)", result.stderr):
                    self.assertTrue((CORE / "skills" / name / "SKILL.md").is_file()
                                    or name in ("dev-plugin-release", "dev-harness-release"), name)

