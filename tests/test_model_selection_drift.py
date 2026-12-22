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
    r"(?P<id>(?:claude-(?:opus|sonnet|haiku|fable)|gpt|gemini|antigravity)-\d[\w.-]*"
    r"|claude-[\w-]+-\d[\w.-]*|gemini-[a-z][\w.-]*)"
    r"|(?P<display>(?:claude\s+)?(?:opus|sonnet|haiku|fable)\s+\d+(?:\.\d+)+"
    r"|gpt-?\d+(?:\.\d+)+[ \t]+(?:sol|terra|astra|luna)"
    r"|gemini\s+\d+(?:\.\d+)+(?:\s+(?:pro|flash(?:-lite)?))?)"
    r"|(?:--model\b|(?<!\w)-m\b)(?:=|\s+)\x60?(?P<flag>[\w.-]+)"
    r")(?![\w-])",
    re.IGNORECASE,
)
EFFORT = re.compile(
    r"(?:\s|\x60|[,/()]|--effort(?:=|\s+)|model_reasoning_effort=)+"
    r"(extra high|xhigh|max|high|medium|low|light)\b",
    re.IGNORECASE,
)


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
    return re.sub(r"^gpt(?=\d)", "gpt-", name)


def drift_errors(guide, plan):
    """The guide owns model choices. Diagnose stale pairs before generic duplication."""
    catalogue = {row[0] for row in table_rows(guide, "Model catalogue", 8)}
    unmapped = {
        (row[0], effort)
        for row in table_rows(guide, "Claude Code to Codex lookup", 6)
        for effort, cell in zip(EFFORTS, row[1:])
        if cell == "no mapping"
    }
    for match in MODEL.finditer(plan):
        model = model_id(match)
        effort_match = EFFORT.match(plan, match.end())
        effort = effort_match[1].lower() if effort_match else "medium"
        effort = {"extra high": "xhigh", "light": "low"}.get(effort, effort)
        if model not in catalogue:
            reason = "model missing from the catalogue"
        elif (model, effort) in unmapped:
            reason = f"no mapping for {effort}"
        else:
            reason = "use a profile from the model-selection guide"
        line = plan.count("\n", 0, match.start()) + 1
        yield f"line {line}: {model}: {reason}"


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

    def test_refuses_model_missing_from_catalogue(self):
        prompt = (FIXTURES / "unknown-model.md").read_text(encoding="utf-8")
        self.assertEqual(
            list(drift_errors(self.guide, prompt)),
            ["line 1: gpt-99-sol: model missing from the catalogue"],
        )


if __name__ == "__main__":
    unittest.main()
