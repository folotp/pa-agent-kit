"""Shared helpers of tests/test_issue_triage_*.py: paths, the core package and the decision record's tables."""

import functools
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT / "harness"
COMMAND = HARNESS / "issue-triage"
ADR = HARNESS / "docs" / "adr" / "0001-issue-triage-and-state-machine.md"
ADR_ANSWER = HARNESS / "docs" / "adr" / "0012-room-for-the-judge-to-finish-its-answer.md"  # amends ADR: two limits
ADR_REQUESTS = HARNESS / "docs" / "adr" / "0009-triage-started-on-request.md"  # amends ADR: one more limit
GUIDE = HARNESS / "issue-triage.md"
ACCEPTANCE = HARNESS / "docs" / "issue-triage-acceptance.md"

sys.path.insert(0, str(HARNESS / "lib"))
from issue_triage import tables  # noqa: E402


@functools.lru_cache(maxsize=None)
def adr_text():
    return ADR.read_text()


@functools.lru_cache(maxsize=None)
def adr_tables():
    return tables.find_tables(adr_text())


def adr_table(*header_start):
    """The rows of the one ADR table whose header begins with `header_start`."""
    found = [rows for header, rows in adr_tables() if header[:len(header_start)] == list(header_start)]
    assert len(found) == 1, "expected one ADR table starting %r, found %d" % (header_start, len(found))
    return found[0]


def adr_reason_codes():
    """The reason codes the ADR lists under D3 "Reason codes", in its order."""
    section = adr_text().split("**Reason codes.**", 1)[1].split("### D4.", 1)[0]
    bullets = section.split("\n\n", 1)[1]  # after the paragraph that introduces the list
    return re.findall(r"`([a-z]+(?:-[a-z]+)*)`", bullets)


plain = tables.plain


class ReplayReader:
    """Answers each read with the recorded one, in order; any other read is a failure of the test."""

    def __init__(self, recorded):
        self.recorded = list(recorded)

    def read(self, operation, repo, **options):
        from github_http import RequestFailed
        entry = self.recorded.pop(0)
        assert (entry["operation"], entry["repo"], entry["options"]) == (operation, repo, options), entry
        if "error" in entry:
            raise RequestFailed(entry["error"])
        return entry["result"]


def load_command():
    """The `harness/issue-triage` script as a module, so a test can call its functions with a stand-in reader."""
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("issue_triage_command", str(COMMAND))
    spec = importlib.util.spec_from_loader("issue_triage_command", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module
