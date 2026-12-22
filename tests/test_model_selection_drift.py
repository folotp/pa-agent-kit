from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/model-selection"
PLANS = (
    "harness/docs/github-access-implementation-plan.md",
    "harness/docs/issue-triage-implementation-plan.md",
)
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MODEL = re.compile(
    r"(?<![\w.-])(?:"
    r"(?P<display>(?:claude\s+)?(?:opus|sonnet|haiku|fable)\s+\d+(?:\.\d+)+"
    r"|gpt-?\d+(?:\.\d+)*[ \t]+(?:sol|terra|astra|luna)"
    r"|gemini[ \t]+(?:\d+(?:\.\d+)*[ \t]+)?(?:neon|carbon|helium|hydrogen)"
    r"|gemini\s+\d+(?:\.\d+)*(?:\s+(?:pro|flash(?:-lite)?))?)"
    r"|(?P<id>(?:claude-[\w-]+-\d|gpt-\d|gemini-[\da-z]|antigravity-\d)[\w.-]*)"
    r"|(?:--model\b|\bcodex\b[^\n;`|&]*?[ \t]+-m\b|(?<!\w)/model\b)"
    r"(?:=|\s+)[`'\"]?(?P<flag>[\w.-]+)"
    r")(?![\w-])",
    re.IGNORECASE,
)
EFFORT = re.compile(
    r"[\s`'\",/()]+(?:(?:with|at)\s+|--effort(?:=|\s+)|model_reasoning_effort=)?"
    r"[`'\"]?(extra high|xhigh|max|high|medium|low|light)\b",
    re.IGNORECASE,
)

PROFILE = re.compile(r"\b(?i:profile)[ 	]+([A-Z])\b")
CODEX_ONLY = re.compile(r"(?:\*\*[^*\n]+\*\*\s*)?Codex\s+(?:only|cloud|local)\b", re.IGNORECASE)


def table_rows(guide, heading, columns):
    """Read the first Markdown table of the named guide section."""
    section = guide.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\|(.+)\|[ \t]*$", section, re.MULTILINE)
    for row in rows[2:]:
        cells = [cell.strip().strip("`") for cell in row.split("|")]
        if len(cells) != columns:
            raise ValueError(f"{heading}: expected {columns} cells, found {len(cells)}")
        yield cells


def model_id(match):
    if not match["display"]:
        return (match["id"] or match["flag"]).lower().rstrip(".")
    name = match["display"].lower().replace("claude ", "")
    name = re.sub(r"\s+", "-", name)
    if name.startswith(("opus-", "sonnet-", "haiku-", "fable-")):
        return "claude-" + name.replace(".", "-")
    if name in {"gemini-neon", "gemini-carbon", "gemini-hydrogen"}:
        return name.replace("gemini-", "gemini-4-", 1)
    return re.sub(r"^gpt(?=\d)", "gpt-", name)


def drift_errors(guide, plan):
    """The guide owns model choices. Diagnose stale pairs before generic duplication."""
    catalogue = {row[0] for row in table_rows(guide, "Model catalogue", 8)}
    lookup = {
        (row[0], effort): cell
        for row in table_rows(guide, "Claude Code to Codex lookup", 6)
        for effort, cell in zip(EFFORTS, row[1:])
    }
    profiles = {
        name.strip("*"): (model, effort)
        for name, _, model, effort in table_rows(guide, "Profiles", 4)
    }
    for match in MODEL.finditer(plan):
        model = model_id(match)
        effort_match = EFFORT.match(plan, match.end())
        effort = effort_match[1].lower() if effort_match else "medium"
        effort = {"extra high": "xhigh", "light": "low"}.get(effort, effort)
        if model not in catalogue:
            reason = "model missing from the catalogue"
        elif lookup.get((model, effort)) == "no mapping":
            reason = f"no mapping for {effort}"
        else:
            reason = "use a profile from the model-selection guide"
        line = plan.count("\n", 0, match.start()) + 1
        yield f"line {line}: {model}: {reason}"

    for match in PROFILE.finditer(plan):
        profile = match[1]
        line = plan.count("\n", 0, match.start()) + 1
        if profile not in profiles:
            yield f"line {line}: Profile {profile}: profile missing from the guide"
            continue
        # The session header and the profile can span multiple lines in one paragraph.
        paragraph_start = plan.rfind("\n\n", 0, match.start())
        paragraph = plan[paragraph_start + 2 if paragraph_start >= 0 else 0:match.start()]
        if CODEX_ONLY.match(paragraph) and lookup.get(profiles[profile], "no mapping") == "no mapping":
            yield f"line {line}: Profile {profile}: no mapping for the Codex session"



class ModelSelectionDriftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide = (ROOT / "harness/model-selection.md").read_text(encoding="utf-8")

    def test_plans_and_embedded_prompts_use_profiles(self):
        for path in PLANS:
            with self.subTest(path=path):
                plan = (ROOT / path).read_text(encoding="utf-8")
                self.assertEqual(list(drift_errors(self.guide, plan)), [])

    def test_refuses_unmapped_pair_in_prompt(self):
        prompt = (FIXTURES / "unmapped-pair.md").read_text(encoding="utf-8")
        self.assertEqual(
            list(drift_errors(self.guide, prompt)),
            ["line 2: claude-opus-5-5: no mapping for high"],
        )

    def test_client_selectors_and_display_names(self):
        prompt = (
            'Run claude --model "claude-opus-5-6" --effort high.\n'
            'Use /model sonnet.\n'
            'Select GPT-6 Luna at max.\n'
            'Run codex -c model_reasoning_effort=high -m "my-unlisted-model".\n'
            '`python3 -m unittest` runs tests.'
        )
        self.assertEqual(list(drift_errors(self.guide, prompt)), [
            "line 1: claude-opus-5-6: no mapping for high",
            "line 2: sonnet: model missing from the catalogue",
            "line 3: gpt-6-luna: use a profile from the model-selection guide",
            "line 4: my-unlisted-model: model missing from the catalogue",
        ])

    def test_profile_references_resolve_for_the_session(self):
        plan = (
            "Codex cloud, a task with write access to\n"
            "the repository. Profile A.\n\n"
            "Any client. Profile E.\n\n"
            "Codex only. Profile D.\n\n"
            "Claude Code only. Profile A."
        )
        self.assertEqual(list(drift_errors(self.guide, plan)), [
            "line 2: Profile A: no mapping for the Codex session",
            "line 4: Profile E: profile missing from the guide",
        ])

    def test_refuses_model_missing_from_catalogue(self):
        prompt = (FIXTURES / "unknown-model.md").read_text(encoding="utf-8")
        self.assertEqual(
            list(drift_errors(self.guide, prompt)),
            ["line 1: gpt-99-sol: model missing from the catalogue"],
        )


if __name__ == "__main__":
    unittest.main()
