"""The backtest replay (AT-BA-15): each issue as it was when opened, judged by a recorded answer, no network."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

from triage_ids import covers

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "workshop"))
import triage_backtest as backtest  # noqa: E402
import triage_github  # noqa: E402

OWNER, AGENT = triage_github.OWNER, triage_github.AGENT
TEXT = "The export command loses every note that has an attachment when it writes the archive to disk."
PLAN = {"schema": 1, "task": "JUDGE", "deliverable": "implementation", "readiness": {"ready": True, "missing": []},
        "type": {"value": "Bug", "rationale": "r", "confidence": "HIGH"},
        "priority": {"value": "High", "rationale": "r", "confidence": "HIGH"}}


def row(number, created, *, body=TEXT, title="Export loses notes", state="open", reason=None, closed=None,
        type_name="Task", sub_total=0, user=AGENT):
    return {"number": number, "title": title, "body": body, "state": state, "state_reason": reason,
            "created_at": "2026-11-%sT00:00:00Z" % created, "closed_at": closed and "2026-11-%sT00:00:00Z" % closed,
            "type": type_name, "labels": [], "user": user, "sub_total": sub_total}


def step(at, event, issue, reason=None):
    return {"at": "2026-11-%sT00:00:00Z" % at, "event": event, "issue": issue, "actor": OWNER["login"],
            "reason": reason}


ISSUES = [
    row(1, "01"),
    row(2, "02", state="closed", reason="completed", closed="03"),
    row(3, "04", body=TEXT + " See #2.", user=OWNER),
    row(4, "09"),
    row(10, "10", title="Parent with a later step", body="Parent one.", sub_total=2),
    row(11, "11", title="First step", body="Step one.", state="closed", reason="completed", closed="12"),
    row(12, "13", title="Second step", body="Step two."),
    row(20, "14", title="Parent closed with its step", body="Parent two.", state="closed", reason="completed",
        closed="16", sub_total=1),
    row(21, "15", title="Only step", body="Step three.", state="closed", reason="completed", closed="16"),
]
CONFIG = dict(triage_github.CONFIG, machine_identities=["folotp-agent"])
HISTORY = {
    "10": [step("11", "added", 11), step("12", "closed", 11, "completed"), step("13", "added", 12)],
    "20": [step("15", "added", 21), step("16", "closed", 21, "completed"), step("16", "closed", 20, "completed")],
}


@covers("AT-BA-15")
class Backtest(unittest.TestCase):
    def repository(self, duplicates=None, history=None):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "issues.jsonl").write_text("\n".join(map(json.dumps, ISSUES)), encoding="utf-8")
        for name, value in (("config.json", CONFIG), ("labels.json", []),
                            ("duplicates.json", duplicates or {}), ("history.json", history or HISTORY),
                            ("name.json", triage_github.REPO)):
            (root / name).write_text(json.dumps(value), encoding="utf-8")
        return backtest.load(root)

    def answer(self, repository, number, **plan):
        prepared = backtest.prepare(repository, number)
        result = {"structured_output": dict(PLAN, issue=number, **plan), "num_turns": 2, "duration_ms": 10,
                  "usage": {"input_tokens": 3, "output_tokens": 5}}
        return backtest.score(repository, prepared["meta"], result)

    def test_the_model_reads_the_issue_as_it_was_opened(self):
        prepared = backtest.prepare(self.repository(), 3)
        shown = json.loads(prepared["input"])["projection"]
        self.assertIsNone(shown["current_type"])
        self.assertEqual([1], [c["number"] for c in shown["candidates"]], "not the closed #2, nor the later #4")
        self.assertEqual({"folotp/test-repo#2": "closed"}, shown["referenced_issues"])
        before = backtest.prepare(self.repository(), 2)
        self.assertEqual("open", json.loads(before["input"])["projection"]["candidates"][0]["state"])

    def test_a_closure_the_owner_did_not_make_is_reported(self):
        duplicate = {"duplicate": {"of": 1, "verdict": "exact"},
                     "operations": [{"op": "close_duplicate", "subject": "#3", "other": "#1"}]}
        repository = self.repository()
        entry = self.answer(repository, 3, **duplicate)
        self.assertTrue(entry["closed"], entry)
        self.assertEqual([{"issue": 3, "duplicate_of": 1}], backtest.wrong_closures(repository, [entry]))
        recorded = self.repository(duplicates={"3": 1})
        self.assertEqual([], backtest.wrong_closures(recorded, [self.answer(recorded, 3, **duplicate)]))

    def test_the_cost_of_the_runs_is_totalled(self):
        repository = self.repository()
        entries = [self.answer(repository, number) for number in (1, 3)]
        total = backtest.cost(entries)["sonnet/medium"]
        self.assertEqual((2, 6, 10, 4), tuple(total[key] for key in ("runs", "input_tokens", "output_tokens", "turns")))

    def test_a_persons_type_and_priority_are_only_proposed_against(self):
        repository = self.repository()
        for number in (1, 3):
            self.assertEqual({"issue": number, "checked": True, "overwritten": []},
                             backtest.overwrite_check(repository, number))

    def test_a_parent_closed_before_its_last_step_was_added_is_a_wrong_closure(self):
        repository = self.repository()
        early, same = backtest.parent_check(repository, 10), backtest.parent_check(repository, 20)
        self.assertEqual(("early", [12]), (early["verdict"], early["added_later"]))
        self.assertEqual("same", same["verdict"])
        self.assertEqual([{"issue": 10, "parent": "early"}], backtest.wrong_closures(repository, [], [early, same]))

    def test_links_added_to_finished_work_in_one_batch_are_not_a_moment_triage_saw(self):
        history = {"10": [step("12", "closed", 11, "completed"), step("17", "added", 11), step("17", "added", 12)]}
        self.assertEqual("never", backtest.parent_check(self.repository(history=history), 10)["verdict"])

    def test_a_finished_state_that_lasted_is_seen_however_the_links_came(self):
        history = {"10": [step("10", "closed", 11, "completed"), step("10", "added", 11),
                          step("12", "closed", 12, "completed"), step("25", "added", 12)]}
        self.assertEqual("early", backtest.parent_check(self.repository(history=history), 10)["verdict"])

    def test_a_short_finished_state_is_seen_when_a_weekly_sweep_falls_in_it(self):
        # 2026-11-16 is a Monday: the step closed on the 12th is linked on the Sunday, an open one on the Tuesday.
        history = {"10": [step("12", "closed", 11, "completed"), step("15", "added", 11), step("17", "added", 12)]}
        self.assertEqual("early", backtest.parent_check(self.repository(history=history), 10)["verdict"])

    def test_a_sweep_reaches_the_parent_of_a_step_an_outsider_wrote(self):
        history = {"10": [step("12", "closed", 11, "completed"), step("12", "added", 11), step("25", "added", 12)]}
        repository = self.repository(history=history)
        repository["issues"][11] = dict(repository["issues"][11], user={"login": "stranger", "id": 99, "type": "User"})
        self.assertEqual("early", backtest.parent_check(repository, 10)["verdict"])

    def test_a_repository_with_one_issue_type_is_still_checked(self):
        repository = self.repository()
        repository["config"] = dict(repository["config"], types={"Task": repository["config"]["types"]["Task"]})
        result = backtest.overwrite_check(repository, 1)
        self.assertEqual((True, []), (result["checked"], result["overwritten"]))

    def test_a_step_linked_after_the_owner_closed_the_parent_does_not_make_that_closure_early(self):
        history = dict(HISTORY, **{"20": HISTORY["20"] + [step("17", "added", 12)]})
        self.assertEqual("same", backtest.parent_check(self.repository(history=history), 20)["verdict"])

    def test_a_parent_whose_steps_were_all_removed_is_still_checked(self):
        repository = self.repository()
        repository["history"]["10"] += [step("25", "removed", 11), step("25", "removed", 12)]
        repository["issues"][10] = dict(repository["issues"][10], sub_total=0)
        verdicts = {p["issue"]: p["verdict"] for p in backtest.checks(repository)["parents"]}
        self.assertEqual("early", verdicts[10])

    def test_a_parent_with_a_step_missing_from_the_data_is_not_passed_as_never(self):
        history = {"10": [step("11", "added", 99), step("12", "closed", 99, "completed")]}
        self.assertEqual("not_evaluated", backtest.parent_check(self.repository(history=history), 10)["verdict"])

    def test_the_scorer_bands_count_the_closures_the_owner_recorded(self):
        found = backtest.bands(self.repository(duplicates={"3": 1}), [1, 2, 3])
        self.assertEqual([[3, 1]], found["judge"]["closed_as_duplicate"])
        self.assertEqual(2, found["judge"]["pairs"])

    def test_every_check_covers_every_issue(self):
        report = backtest.checks(self.repository())
        self.assertEqual((len(ISSUES), len(ISSUES), []), (report["issues"], report["overwrite"]["checked"],
                                                          report["overwrite"]["overwritten"]))


if __name__ == "__main__":
    unittest.main()
