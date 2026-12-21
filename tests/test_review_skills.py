"""Pins the review skills' wiring and the planted sample sites (#296)."""
import importlib.util
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".agents/skills"
SAMPLE = ROOT / "tests/fixtures/review-sample"
CONTRACT = (ROOT / "docs/protected-main.md").read_text()
NEW_SKILLS = ("dev-clean-up-diff", "dev-review-focused")


def load_builder():
    spec = importlib.util.spec_from_file_location("make_repo", SAMPLE / "make_repo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SkillWiringTest(unittest.TestCase):
    def test_each_skill_is_well_formed_and_has_a_codex_entry(self):
        for skill in NEW_SKILLS:
            with self.subTest(skill=skill):
                meta = (SKILLS / skill / "SKILL.md").read_text().split("---", 2)[1]
                self.assertIn(f"name: {skill}", meta.splitlines())
                self.assertRegex(meta, r"(?m)^description: \S")
                self.assertRegex(meta, r"(?m)^compatibility: ")
                self.assertTrue((SKILLS / skill / "agents/openai.yaml").is_file())

    def test_relative_links_in_every_skill_resolve(self):
        for skill_md in SKILLS.glob("*/SKILL.md"):
            for link in re.findall(r"\]\(((?:references/|\.\./)[^)#]+)", skill_md.read_text()):
                with self.subTest(skill=skill_md.parent.name, link=link):
                    self.assertTrue((skill_md.parent / link).exists())

    def test_contract_names_only_skills_that_exist(self):
        names = set(re.findall(r"`[/$](dev-[a-z]+(?:-[a-z]+)*)\b", CONTRACT))
        self.assertTrue(set(NEW_SKILLS) <= names)
        for name in names:
            with self.subTest(command=name):
                self.assertTrue((SKILLS / name / "SKILL.md").is_file(), name)

    def test_claude_cells_name_the_built_ins_and_the_others_the_skills(self):
        rows = {row.split("|")[1].strip(): row.split("|") for row in CONTRACT.splitlines()
                if row.startswith("| Cleanup before review") or row.startswith("| Task-shaped review")}
        for step, skill in (("Cleanup before review", "dev-clean-up-diff"), ("Task-shaped review", "dev-review-focused")):
            with self.subTest(step=step):
                _, _, claude, codex, antigravity, _ = rows[step]
                self.assertNotIn(skill, claude)
                self.assertIn(f"`${skill}", codex)
                self.assertIn(skill, antigravity)

    def test_skills_are_hidden_from_claude_and_name_their_exit(self):
        for skill in NEW_SKILLS:
            with self.subTest(skill=skill):
                text = (SKILLS / skill / "SKILL.md").read_text()
                self.assertIn("disable-model-invocation: true", text)
                self.assertIn("exit condition", text)
        self.assertIn("**Exit condition:**", CONTRACT)

    def test_skills_point_to_the_contract_instead_of_restating_it(self):
        self.assertIn("PA's alone", CONTRACT)
        for skill in NEW_SKILLS:
            with self.subTest(skill=skill):
                self.assertIn("docs/protected-main.md", (SKILLS / skill / "SKILL.md").read_text())


class SampleDiffTest(unittest.TestCase):
    """One planted defect per concern, at a known site."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.repo = Path(tmp.name) / "sample"
        cls.base, cls.head = load_builder().build(cls.repo)

    def test_diff_touches_the_three_planted_files(self):
        names = subprocess.run(["git", "-C", self.repo, "diff", "--name-only", f"{self.base}..{self.head}"],
                               check=True, capture_output=True, text=True).stdout.split()
        self.assertEqual(sorted(names), ["backup.py", "report.py", "test_backup.py"])

    def test_swallowed_failure_is_planted_in_backup(self):
        source = (self.repo / "backup.py").read_text().splitlines()
        self.assertEqual(source[source.index("        except OSError:") + 1].strip(), "pass")
        self.assertEqual(source[-1].strip(), 'return "ok"')

    def test_duplicate_helper_is_planted_in_report(self):
        body = re.search(r"return (re\.sub.*)", (self.repo / "names.py").read_text()).group(1)
        self.assertIn(body, (self.repo / "report.py").read_text())

    def test_test_that_cannot_fail_is_planted_in_test_backup(self):
        self.assertIn("copy_all([], tmp_path)", (self.repo / "test_backup.py").read_text())

    def test_builder_refuses_a_non_empty_target(self):
        with tempfile.TemporaryDirectory() as other:
            Path(other, "x").write_text("x")
            with self.assertRaisesRegex(SystemExit, "refused"):
                load_builder().build(other)


if __name__ == "__main__":
    unittest.main()
