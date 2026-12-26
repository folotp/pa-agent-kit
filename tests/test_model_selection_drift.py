from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/model-selection"
GUIDE_DIR = ROOT / "harness/model-selection"
PLANNING_GUIDE = GUIDE_DIR / "plan-sessions-across-ai-clients.md"
GUIDES = (
    ROOT / "harness/model-selection.md",
    PLANNING_GUIDE,
    GUIDE_DIR / "choose-a-model-for-codex.md",
    GUIDE_DIR / "choose-a-model-for-claude-code.md",
    GUIDE_DIR / "choose-a-model-for-antigravity.md",
)
EVIDENCE = ROOT / "harness/model-selection-evidence.md"
# Leave room below context-mode's 16 KiB whole-file read limit.
GUIDE_BYTE_BUDGET = 12 * 1024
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
    r"|(?:"
    r"(?:--model\b|(?<!\w)/model\b)(?:=|\s+)"
    r"|\bcodex\b[^\n;`|&]*?"
    r"(?:[ \t]+-m\b(?:=|\s+)|[ \t]+(?:-c|--config)\b(?:=|\s+)[\x27\x22]?model\s*=\s*)"
    r")[`\x27\x22]?(?P<flag>[\w.-]+)"
    r")(?![\w-])",
    re.IGNORECASE,
)
EFFORT = re.compile(
    r"[\s`'\",/()]+(?:(?:with|at)\s+|--effort(?:=|\s+)|model_reasoning_effort=)?"
    r"[`'\"]?(extra high|xhigh|max|high|medium|low|light)\b",
    re.IGNORECASE,
)

PROFILE = re.compile(r"\b(?i:profile)(?:[ \t]*\n[ \t]*|[ \t]+)([A-Z])\b")
REQUIRES_CODEX = re.compile(r"\bCodex\s+(?:only|cloud|local)\b", re.IGNORECASE)
SESSION = re.compile(r"^\*\*((?:GA|R)\d+)\b[^\n]*(?:\n(?!\s*\n)[^\n]+)*", re.MULTILINE)
PROMPT_HEADER = re.compile(r"^### ((?:GA|R)\d+)\b[^\n]*\n(?:[ \t]*\n)*([^\n]+(?:\n(?!\s*\n)[^\n]+)*)", re.MULTILINE)
CODEX_PAIR = re.compile(r"^([\w.-]+)`?\s*/\s*`?([\w-]+)$")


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


def drift_errors(guide, catalogue, plan):
    """The guide owns model choices. Diagnose stale pairs before generic duplication."""
    codex_models = {model for model, clients in catalogue.items() if clients.startswith("Codex ")}
    lookup = {
        (row[0], effort): cell
        for row in table_rows(guide, "Claude Code to Codex lookup", 6)
        for effort, cell in zip(EFFORTS, row[1:])
    }
    profiles = {
        name.strip("*"): (model, effort)
        for name, _, model, effort in table_rows(guide, "Profiles", 4)
    }
    # Join shell continuations and Markdown code-span wraps, preserving offsets for diagnostics.
    selectors = re.sub(r"\\\n", "  ", plan)
    selectors = re.sub(
        r"(?<!`)\x60([^`\n]+(?:\n[^`\n]+)+)\x60(?!`)",
        lambda match: match[0].replace("\n", " "),
        selectors,
    )
    for match in MODEL.finditer(selectors):
        model = model_id(match)
        effort_match = EFFORT.match(selectors, match.end())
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
        cell = lookup.get(profiles[profile], "no mapping")
        if cell == "no mapping":
            # A client declaration can span multiple lines or follow the profile.
            paragraph_start = plan.rfind("\n\n", 0, match.start())
            paragraph_end = plan.find("\n\n", match.end())
            paragraph = plan[
                paragraph_start + 2 if paragraph_start >= 0 else 0:
                paragraph_end if paragraph_end >= 0 else len(plan)
            ]
            if REQUIRES_CODEX.search(paragraph):
                yield f"line {line}: Profile {profile}: no mapping for the Codex session"
            continue
        target = CODEX_PAIR.fullmatch(cell)
        if not target or target[1] not in codex_models or target[2] not in EFFORTS:
            yield f"line {line}: Profile {profile}: invalid Codex mapping {cell!r}"

    # Session titles and prompt headings share the same session ID.
    sessions = {
        match[1]: set(PROFILE.findall(match[0]))
        for match in SESSION.finditer(plan)
    }
    for match in PROMPT_HEADER.finditer(plan):
        session_id, preamble = match.groups()
        prompt_profiles = set(PROFILE.findall(preamble))
        session_profiles = sessions.get(session_id)
        line = plan.count("\n", 0, match.start(2)) + 1
        if not prompt_profiles or not session_profiles:
            yield f"line {line}: {session_id}: profile required in the session declaration and launch header"
        elif prompt_profiles != session_profiles:
            yield f"line {line}: {session_id}: launch profile differs from the session declaration"


class ModelSelectionDriftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide = PLANNING_GUIDE.read_text(encoding="utf-8")
        evidence = EVIDENCE.read_text(encoding="utf-8")
        cls.catalogue = {row[0]: row[2] for row in table_rows(evidence, "Model catalogue", 8)}

    def test_guides_fit_the_read_budget(self):
        for guide in GUIDES:
            with self.subTest(guide=guide.name):
                self.assertLessEqual(
                    guide.stat().st_size, GUIDE_BYTE_BUDGET,
                    f"Keep {guide.name} within {GUIDE_BYTE_BUDGET} bytes. Move supporting detail to {EVIDENCE.name}.",
                )

    def test_shared_instructions_name_each_guide_directly(self):
        instructions = (ROOT / "harness/templates/AGENTS.shared.md").read_text(encoding="utf-8")
        for guide in GUIDES[1:]:
            workshop = guide.relative_to(ROOT).as_posix()
            with self.subTest(guide=guide.name):
                self.assertIn(f"`{workshop}`", instructions)
                self.assertIn(f"`.{workshop}`", instructions)

    def test_plans_and_embedded_prompts_use_profiles(self):
        for path in PLANS:
            with self.subTest(path=path):
                plan = (ROOT / path).read_text(encoding="utf-8")
                self.assertEqual(list(drift_errors(self.guide, self.catalogue, plan)), [])

    def test_refuses_unmapped_pair_in_prompt(self):
        prompt = (FIXTURES / "unmapped-pair.md").read_text(encoding="utf-8")
        self.assertEqual(
            list(drift_errors(self.guide, self.catalogue, prompt)),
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
        self.assertEqual(list(drift_errors(self.guide, self.catalogue, prompt)), [
            "line 1: claude-opus-5-6: no mapping for high",
            "line 2: sonnet: model missing from the catalogue",
            "line 3: gpt-6-luna: use a profile from the model-selection guide",
            "line 4: my-unlisted-model: model missing from the catalogue",
        ])

    def test_profile_references_resolve_for_the_session(self):
        plan = (
            "Codex cloud, a task with write access to\n"
            "the repository. Profile A.\n\n"
            "Any client. Profile\nE.\n\n"
            "Profile A. Five mandatory runs: Claude Code local, Codex local.\n\n"
            "Codex only. Profile D.\n\n"
            "Claude Code only. Profile A."
        )
        self.assertEqual(list(drift_errors(self.guide, self.catalogue, plan)), [
            "line 2: Profile A: no mapping for the Codex session",
            "line 4: Profile E: profile missing from the guide",
            "line 7: Profile A: no mapping for the Codex session",
        ])

    def test_refuses_wrapped_and_configured_model_selectors(self):
        continuation = "\\\n"
        prompt = (
            f'codex -c model_reasoning_effort=high {continuation}  -m "unlisted-model"\n'
            f"codex -c {continuation}  'model=\"unlisted-model\"'\n"
            "`codex\n-m unlisted-model`"
        )
        self.assertEqual(list(drift_errors(self.guide, self.catalogue, prompt)), [
            "line 1: unlisted-model: model missing from the catalogue",
            "line 3: unlisted-model: model missing from the catalogue",
            "line 5: unlisted-model: model missing from the catalogue",
        ])

    def test_codex_mapping_target_is_in_the_catalogue(self):
        for model in ("gpt-99-sol", "claude-sonnet-5-5"):
            guide = self.guide.replace("`gpt-6.2-sol` / `medium`", f"`{model}` / `medium`")
            with self.subTest(model=model):
                self.assertEqual(
                    list(drift_errors(guide, self.catalogue, "Any client. Profile D.")),
                    [f"line 1: Profile D: invalid Codex mapping '{model}` / `medium'"],
                )

    def test_launch_profile_agrees_with_its_session(self):
        plan = "**GA6. Release.** Profile B.\n\n### GA6 (#305)\n\n\nAny client. Profile C."
        self.assertEqual(
            list(drift_errors(self.guide, self.catalogue, plan)),
            ["line 6: GA6: launch profile differs from the session declaration"],
        )

    def test_requires_launch_profile_even_if_session_profile_is_removed(self):
        plan = "**GA6. Release.** Any client.\n\n### GA6 (#305)\n\nAny client."
        self.assertEqual(
            list(drift_errors(self.guide, self.catalogue, plan)),
            ["line 5: GA6: profile required in the session declaration and launch header"],
        )

    def test_refuses_model_missing_from_catalogue(self):
        prompt = (FIXTURES / "unknown-model.md").read_text(encoding="utf-8")
        self.assertEqual(
            list(drift_errors(self.guide, self.catalogue, prompt)),
            ["line 1: gpt-99-sol: model missing from the catalogue"],
        )


if __name__ == "__main__":
    unittest.main()
