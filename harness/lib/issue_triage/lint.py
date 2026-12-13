"""Deterministic validation of an agent-created issue against the creation contract (ADR D16 §2, D7, D17).

`lint` reads an evidence bundle and says whether the issue conforms, without a model. A conforming issue by
a machine identity needs no model; an issue a person wrote always gets the full pass (D16 §2), and a
candidate that scores in the `judge` band and is not cited needs the duplicate verdict. The contract is the
headings of the guide (section 5.6): `## Scope`, `## Acceptance criteria` (a Markdown list),
`## Deliverable` (one of the four), `## Duplicate candidates` (cited issues, or `none: <why>`), a mapped type,
and an optional `## Regression test` of a test identifier or path, or `none: <why>`.

Pure: it returns findings and writes nothing.
"""

import re
from collections import namedtuple

from . import scorer
from .vocabulary import DELIVERABLE_NAMES, MACHINE

Lint = namedtuple("Lint", "ok findings model_needed reasons")

LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S", re.M)
ISSUE_REF = re.compile(r"([\w.-]+/[\w.-]+)?#([1-9][0-9]{0,8})")
NONE_WITH_REASON = re.compile(r"(?i)^\s*(?:[-*+]\s+)?none\s*:\s*\S.{2,}")
BARE_URL = re.compile(r"^\s*(?:[-*+]\s+)?<?https?://\S+>?\s*$")
TEST_IDENTIFIER = re.compile(r"^\s*(?:[-*+]\s+)?`?[\w./:#\[\]-]*[\w\]]`?\s*$")


def cited(text, repo):
    """The numbers of this repository's issues a `Duplicate candidates` section cites.

    A bare `#n` is this repository's; `owner/name#n` counts only when it names `repo`, so a foreign issue with
    the same number does not clear a candidate (the scan compares this repository only).
    """
    return {int(number) for named, number in ISSUE_REF.findall(text or "") if not named or named.casefold() == repo.casefold()}


def finding(code, message):
    return {"code": code, "message": message}


def check_sections(sections, findings, repo):
    if not sections.get("Scope"):
        findings.append(finding("missing-scope", "add a `## Scope` section"))
    criteria = sections.get("Acceptance criteria", "")
    if not criteria:
        findings.append(finding("missing-acceptance", "add a `## Acceptance criteria` list"))
    elif not LIST_ITEM.search(criteria):
        findings.append(finding("acceptance-not-a-list", "write the acceptance criteria as a Markdown list"))
    deliverable = sections.get("Deliverable", "").strip().casefold()
    if not deliverable:
        findings.append(finding("missing-deliverable", "add a `## Deliverable` section: %s" % ", ".join(DELIVERABLE_NAMES)))
    elif deliverable not in DELIVERABLE_NAMES:
        findings.append(finding("bad-deliverable", "the deliverable is one of: %s" % ", ".join(DELIVERABLE_NAMES)))
    duplicates = sections.get("Duplicate candidates", "")
    if not duplicates:
        findings.append(finding("missing-duplicates", "cite the duplicate candidates you checked, or write `none: <why>`"))
    elif not cited(duplicates, repo) and not NONE_WITH_REASON.match(duplicates):
        findings.append(finding("bad-duplicates", "cite issues as `#n`, or write `none: <why>`"))
    test = sections.get("Regression test")
    if test and not NONE_WITH_REASON.match(test) and (
            BARE_URL.match(test) or len(test.splitlines()) != 1 or not TEST_IDENTIFIER.match(test)):
        findings.append(finding("bad-regression-test", "name a test identifier or path, or write `none: <why>`"))


def lint(bundle, configuration):
    """`Lint(ok, findings, model_needed, reasons)` for the issue of `bundle`, by the configuration's type map."""
    issue, findings, reasons = bundle["issue"], [], []
    check_sections(issue["sections"], findings, bundle["repo"])
    if not issue["type"]:
        findings.append(finding("no-type", "set the issue's type"))
    elif issue["type"] not in configuration["types"]:
        findings.append(finding("unmapped-type", "the type %r has no mapping in the configuration" % issue["type"]))
    if not issue["title"].strip():
        findings.append(finding("no-title", "give the issue a title"))
    if issue["author"]["provenance"] != MACHINE:
        reasons.append("a person wrote it, so it always gets the full model pass")
    cites = cited(issue["sections"].get("Duplicate candidates"), bundle["repo"])
    for candidate in bundle["candidates"]:
        if candidate["band"] == scorer.JUDGE and candidate["number"] not in cites:
            reasons.append("candidate #%d scores %s and is not cited, so it needs the duplicate verdict"
                           % (candidate["number"], candidate["score"]))
    if findings:
        reasons.append("it does not conform to the creation contract")
    return Lint(not findings, findings, bool(reasons), reasons)
