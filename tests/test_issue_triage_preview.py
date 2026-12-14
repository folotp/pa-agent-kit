"""`preview`, the five fixture issues, the command and the facts built from reads (ADR D3, D5, D6, D9, D17).

The fixtures are the five issues of the plan's R2 gate on folotp/test-repo. Each holds the evidence reads and,
under `preview`, the reads that `preview` adds, exactly as GitHub returned them, plus the view built from them.
The tests replay both sets offline and require the same view: no network, no model, no write.
"""

import contextlib
import copy
import io
import json
import unittest
from datetime import date

import triage_support as support
from triage_ids import covers

from issue_triage import config, derive, evidence, facts, lint, preview, queue, rules

FIXTURES = support.ROOT / "tests" / "fixtures" / "issue_triage" / "evidence"
CASES = ("owner", "near-duplicate", "spoofed", "long-body", "outsider")
EXPECTED = {  # case: (author, state now, state after reconcile, the move that raises a request, candidates)
    "owner": ("owner", "needs-triage", "ready-to-schedule", None),
    "near-duplicate": ("machine", "needs-triage", "ready-to-schedule", None),
    "spoofed": ("machine", "needs-triage", "ready-to-schedule", None),
    "long-body": ("machine", "needs-triage", "ready-to-schedule", None),
    "outsider": ("outsider", "needs-triage", "waiting-pa", "untrusted-unreviewed"),
}
STATUS_DEFINITIONS = [  # one repository's seven native statuses, ids a to g (`planning-statuses`)
    {"id": "a", "name": "Backlog", "category": {"key": "backlog"}}, {"id": "b", "name": "Todo", "category": {"key": "planned"}},
    {"id": "c", "name": "In progress", "category": {"key": "started"}}, {"id": "d", "name": "In review", "category": {"key": "started"}},
    {"id": "e", "name": "Done", "category": {"key": "completed"}}, {"id": "f", "name": "Not planned", "category": {"key": "not_planned"}},
    {"id": "g", "name": "Duplicate", "category": {"key": "duplicate"}}]


def load(case):
    fixture = json.loads((FIXTURES / ("%s.json" % case)).read_text())
    return fixture, config.parse((FIXTURES / fixture["config"]).read_text())


def replay(case):
    """The view of a fixture, rebuilt offline from its recorded reads."""
    fixture, loaded = load(case)
    bundle = evidence.gather(support.ReplayReader(fixture["reads"]), fixture["repo"], fixture["number"], loaded)
    recorded = fixture["preview"]
    extra = facts.gather(support.ReplayReader(recorded["reads"]), fixture["repo"], fixture["number"], bundle, loaded)
    built = facts.build(bundle, extra, loaded)
    return bundle, built, loaded, preview.build(bundle, built, loaded, today=date.fromisoformat(recorded["today"]))


class FixtureTests(unittest.TestCase):
    @covers("AT-SM-01", "AT-CC-02")
    def test_preview_prints_a_state_for_each_of_the_five_fixture_issues(self):
        for case in CASES:
            with self.subTest(case):
                fixture, _ = load(case)
                bundle, built, loaded, view = replay(case)
                self.assertEqual(json.loads(json.dumps(view)), fixture["preview"]["view"], "the recorded view")
                author, now, after, request = EXPECTED[case]
                self.assertEqual((view["author"], view["state"], view["state_after"]), (author, now, after))
                self.assertEqual([o["request"] for o in view["plan"] if o["request"]], [request] if request else [])
                self.assertIn("nothing was written", preview.render(view))
                self.assertIn("state: %s" % now, preview.render(view))

    @covers("AT-CC-02", "AT-SM-79")
    def test_preview_writes_nothing_in_either_mode(self):
        for mode in ("propose", "apply"):
            for case in CASES:
                fixture, loaded = load(case)
                loaded = dict(loaded, mode=mode)
                bundle = fixture["bundle"]
                extra = facts.gather(support.ReplayReader(fixture["preview"]["reads"]), fixture["repo"], fixture["number"],
                                     bundle, loaded)
                view = preview.build(bundle, facts.build(bundle, extra, loaded), loaded, today=date(2026, 12, 13))
                self.assertEqual(view["mode"], mode)
                self.assertTrue(all(w["kind"] in rules_writes() for w in view["made"] + view["proposed"]))
        reader = support.ReplayReader(load("owner")[0]["preview"]["reads"])
        self.assertFalse(hasattr(reader, "write"))  # the reader has no write operation at all

    def test_the_outsiders_issue_is_read_no_further(self):
        fixture, _ = load("outsider")
        self.assertEqual(fixture["preview"]["reads"], [])  # D8: no relationships, no development, no timeline
        _, built, _, view = replay("outsider")
        self.assertIsNone(view["lint"])
        self.assertEqual(view["plan"][0]["request"], "untrusted-unreviewed")
        self.assertTrue(view["summary"].startswith("<!-- harness-triage:summary v1 rev=1 -->\n**YOUR MOVE:"))

    @covers("AT-CO-01", "AT-DR-13")
    def test_the_near_duplicate_fixture_needs_the_duplicate_verdict_until_it_is_cited(self):
        bundle, _, loaded, view = replay("near-duplicate")
        result = lint.lint(bundle, loaded)
        self.assertTrue(any("is not cited" in reason for reason in result.reasons))
        self.assertTrue(result.model_needed)
        cited = copy.deepcopy(bundle)
        cited["issue"]["sections"]["Duplicate candidates"] = "- #33: same sync problem, different laptop"
        cited["issue"]["type"] = "Bug"
        cited["issue"]["sections"]["Deliverable"] = "implementation"
        self.assertFalse(any("is not cited" in r for r in lint.lint(cited, loaded).reasons))


def rules_writes():
    return {"summary", "assign_pa", "unassign_pa", "restore_status", "status", "plan", "close", "reopen"}


def machine(bundle):
    bundle = copy.deepcopy(bundle)
    bundle["issue"]["author"]["provenance"] = "machine"
    return bundle


class LintTests(unittest.TestCase):
    CONFORMING = {"Scope": "Fix the sleep sync.", "Acceptance criteria": "- [ ] Resumes in a minute.",
                  "Deliverable": "implementation", "Duplicate candidates": "none: checked the newest 300 issues"}

    def bundle(self, **sections):
        bundle = machine(load("owner")[1 if False else 0]["bundle"])
        bundle["issue"]["type"] = "Bug"
        bundle["issue"]["sections"] = dict(self.CONFORMING, **sections)
        bundle["issue"]["sections"] = {k: v for k, v in bundle["issue"]["sections"].items() if v is not None}
        bundle["candidates"] = []
        return bundle

    @covers("AT-CO-01")
    def test_a_conforming_agent_issue_needs_no_model(self):
        result = lint.lint(self.bundle(), load("owner")[1])
        self.assertEqual((result.ok, result.model_needed, result.findings, result.reasons), (True, False, [], []))

    @covers("AT-CO-01")
    def test_each_contract_rule_is_checked(self):
        cases = {
            "missing-scope": {"Scope": None},
            "missing-acceptance": {"Acceptance criteria": None},
            "acceptance-not-a-list": {"Acceptance criteria": "It works."},
            "missing-deliverable": {"Deliverable": None},
            "bad-deliverable": {"Deliverable": "ship it"},
            "missing-duplicates": {"Duplicate candidates": None},
            "bad-duplicates": {"Duplicate candidates": "I looked."},
            "bad-regression-test": {"Regression test": "https://example.com/run/1"},
        }
        for code, change in cases.items():
            with self.subTest(code):
                result = lint.lint(self.bundle(**change), load("owner")[1])
                self.assertEqual([f["code"] for f in result.findings], [code])
                self.assertFalse(result.ok)
        self.assertTrue(lint.lint(self.bundle(**{"Regression test": "tests/test_sync.py::test_wake"}), load("owner")[1]).ok)
        self.assertTrue(lint.lint(self.bundle(**{"Regression test": "none: a manual check"}), load("owner")[1]).ok)
        no_type = self.bundle()
        no_type["issue"]["type"] = None
        self.assertEqual([f["code"] for f in lint.lint(no_type, load("owner")[1]).findings], ["no-type"])
        unmapped = self.bundle()
        unmapped["issue"]["type"] = "Epic"
        self.assertEqual([f["code"] for f in lint.lint(unmapped, load("owner")[1]).findings], ["unmapped-type"])

    @covers("AT-DR-13")
    def test_a_cited_candidate_skips_the_verdict_and_an_uncited_one_gets_the_full_pass(self):
        bundle = self.bundle(**{"Duplicate candidates": "- #33 checked: a different laptop"})
        bundle["candidates"] = [{"number": 33, "score": 0.7, "band": "judge"}]
        self.assertFalse(lint.lint(bundle, load("owner")[1]).model_needed)
        bundle["candidates"].append({"number": 40, "score": 0.9, "band": "judge"})
        result = lint.lint(bundle, load("owner")[1])
        self.assertTrue(result.model_needed)
        self.assertEqual(len(result.reasons), 1)
        self.assertIn("#40", result.reasons[0])
        related = self.bundle()
        related["candidates"] = [{"number": 41, "score": 0.5, "band": "related"}]
        self.assertFalse(lint.lint(related, load("owner")[1]).model_needed)  # "possibly related" costs no model

    def test_a_persons_issue_always_gets_the_full_pass(self):
        bundle = self.bundle()
        bundle["issue"]["author"]["provenance"] = "owner"
        result = lint.lint(bundle, load("owner")[1])
        self.assertEqual((result.ok, result.model_needed), (True, True))


class FactsTests(unittest.TestCase):
    """`facts.build` on synthetic reads: each branch of how GitHub's data becomes D3's inputs."""

    def setUp(self):
        self.fixture, self.config = load("owner")
        self.bundle = copy.deepcopy(self.fixture["bundle"])
        self.bundle["triaged"] = True  # the derivation tests start from a triaged issue
        self.extra = {"statuses": None, "development": None, "timeline": [], "pulls": {}, "reviews": {}}
        self.statuses = {"definitions": copy.deepcopy(STATUS_DEFINITIONS)}

    def build(self, status=None, **extra):
        self.extra = {"statuses": None, "development": None, "timeline": [], "pulls": {}, "reviews": {}, **extra}
        self.extra["statuses"] = dict(self.statuses, status={"id": status} if status else None)
        return facts.build(self.bundle, self.extra, self.config)

    @covers("AT-CL-11")
    def test_a_stray_legacy_label_changes_nothing(self):
        plain = self.build("a")
        self.bundle["issue"]["labels"] = ["P1", "status: blocked", "area: legacy"]
        labelled = self.build("a")
        self.assertEqual(plain.facts, labelled.facts)  # the label is ignored: no conversion
        plan = facts_plan(labelled.facts)
        self.assertFalse([w for w in plan.made + plan.proposed if "label" in w.kind])  # and no removal

    def test_the_configured_in_review_id_reaches_the_adapter(self):
        self.statuses["definitions"][2], self.statuses["definitions"][3] = (  # In review listed first
            self.statuses["definitions"][3], self.statuses["definitions"][2])
        absent = self.build("d")
        self.assertIsNone(absent.facts.status)  # the order rule refuses the reorder
        self.assertIn("In review", absent.status_error or "")
        self.config["in_review_status_id"] = "d"
        present = self.build("d")
        self.assertEqual((present.facts.status, present.status_error), ("In review", None))
        self.config["in_review_status_id"] = "zzz"
        unknown = self.build("d")
        self.assertIsNone(unknown.facts.status)
        self.assertIn("zzz", unknown.status_error)

    def test_statuses_map_through_the_adapter(self):
        for status_id, name in (("a", "Backlog"), ("b", "Todo"), ("c", "In progress"), ("d", "In review"), ("e", "Done")):
            self.assertEqual(self.build(status_id).facts.status, name)
        self.assertIsNone(self.build(None).facts.status)
        broken = self.build("zzz")
        self.assertEqual((broken.facts.unknown_status, broken.facts.status), (True, None))
        self.assertIn("zzz", broken.status_error)
        self.assertEqual(derive.derive(broken.facts).state, "needs-triage")  # inconsistent: never a guess

    def test_blockers_steps_and_unreadable_links(self):
        self.bundle["relationships"] = {"blocked_by": [{"ref": "o/r#4", "state": "CLOSED", "readable": True}],
                                        "sub_issues": [{"ref": "o/r#5", "state": "OPEN", "readable": True},
                                                       {"ref": "o/r#6", "state": "CLOSED", "readable": True}]}
        built = self.build("b")
        self.assertEqual((built.facts.blocked_by_open, built.facts.sub_issues_open), (False, True))
        self.assertEqual((built.context["blockers"], built.context["done"], built.context["total"]), ([5], 1, 2))
        self.bundle["relationships"]["blocked_by"].append({"ref": None, "state": None, "readable": False})
        self.assertTrue(self.build("b").facts.blocked_by_open)  # one it cannot see counts as open: the safe side

    def pull(self, number=7, draft=False, user=None, base="main"):
        user = user or {"id": self.bundle["trust"]["owner_id"], "type": "User"}
        return {"user": user, "draft": draft, "head": {"sha": "h%d" % number},
                "base": {"ref": base, "repo": {"default_branch": "main"}}}

    def development(self, *numbers, branches=()):
        return {"linked_branches": [{"name": b, "oid": "x"} for b in branches],
                "pull_requests": [{"ref": "folotp/test-repo#%d" % n, "state": "OPEN", "merged": False, "draft": False,
                                   "head": "b"} for n in numbers]}

    @covers("AT-SM-26", "AT-SM-44")
    def test_a_trusted_linked_pr_is_the_claim_and_two_issues_can_share_it(self):
        self.bundle["issue"]["sections"]["Deliverable"] = "implementation"
        draft = self.build("b", development=self.development(7), pulls={7: self.pull(draft=True)}, reviews={7: []})
        self.assertEqual((draft.facts.pr, derive.derive(draft.facts).state), ("draft", "in-progress"))
        ready = self.build("d", development=self.development(7), pulls={7: self.pull()}, reviews={7: []})
        self.assertEqual((ready.facts.pr, ready.facts.review_evidence, derive.derive(ready.facts).state),
                         ("ready", True, "in-review"))
        other = copy.deepcopy(self.bundle)  # a second scheduled issue closed by the same PR derives the same way
        again = facts.build(other, dict(self.extra, statuses=dict(self.statuses, status={"id": "d"})), self.config)
        self.assertEqual(derive.derive(again.facts).state, "in-review")
        outsiders = self.build("b", development=self.development(7), pulls={7: self.pull(user={"id": 999, "type": "User"})}, reviews={7: []})
        self.assertEqual((outsiders.facts.pr, derive.derive(outsiders.facts).state), ("none", "ready-for-implementation"))
        elsewhere = self.build("b", development=self.development(7), pulls={7: self.pull(base="release")}, reviews={7: []})
        self.assertEqual(elsewhere.facts.pr, "none")  # D5: linked means it targets the default branch

    @covers("AT-SM-36", "AT-SM-39", "AT-SM-41")
    def test_readiness_follows_the_reviews_of_the_current_head(self):
        self.bundle["issue"]["sections"]["Deliverable"] = "implementation"
        base = dict(development=self.development(7), pulls={7: self.pull()})
        review = lambda state, user=5: [{"id": 1, "user": {"id": user}, "state": state}]
        cases = (([], "ready", "YOUR REVIEW: pull request (#7)"),
                 (review("CHANGES_REQUESTED"), "needs-implementer", "In review: fixing findings (#7)"),
                 (None, "unknown", "YOUR REVIEW: readiness unknown (#7)"))
        for reviews, verdict, headline in cases:
            built = self.build("d", reviews={7: reviews}, **base)
            self.assertEqual(built.facts.readiness, verdict)
            from issue_triage import summary
            self.assertEqual(summary.headline(derive.derive(built.facts), built.context), headline)
        # a new push and a new review change the headline in the same run; a resolved thread alone changes nothing
        self.assertEqual(self.build("d", reviews={7: []}, **base).facts, self.build("d", reviews={7: []}, **base).facts)
        pushed = dict(base, pulls={7: dict(self.pull(), head={"sha": "newer"})})
        self.assertEqual(self.build("d", reviews={7: review("CHANGES_REQUESTED")}, **pushed).facts.readiness, "needs-implementer")

    def test_claims_results_and_released_branches_come_from_the_summary(self):
        self.bundle["summary"] = {"data": {"claim": {"identity": "bot", "branch": "9-x", "at": "2026-12-01T00:00:00Z"},
                                           "released": ["9-x"], "deliverable": "verification",
                                           "results": [{"result": "fail"}, {"result": "pass"}],
                                           "request": {"reason": "question", "state": "open"}, "pa_assigned_by_writer": True}}
        self.bundle["issue"]["sections"].pop("Deliverable")
        self.bundle["issue"]["assignees"] = ["folotp"]
        built = self.build("d", development=self.development(branches=["9-x"]))
        self.assertFalse(built.facts.claim)  # recorded as released: it no longer counts
        self.assertTrue(built.facts.review_evidence)  # the latest result is pass
        self.assertEqual((built.facts.request, built.facts.request_reason, built.facts.pa_assigned,
                          built.facts.pa_assigned_by_writer), ("open", "question", True, True))
        released = self.build("c", development=self.development(branches=["9-x", "9-y"]))
        self.assertTrue(released.facts.claim)  # another branch is not released

    def test_reopened_since_the_last_summary(self):
        self.bundle["summary"] = {"created_at": "2026-12-12T10:00:00Z", "data": {}}
        timeline = [{"__typename": "ReopenedEvent", "createdAt": "2026-12-12T09:00:00Z"}]
        self.assertFalse(self.build("a", timeline=timeline).facts.reopened)
        timeline.append({"__typename": "ReopenedEvent", "createdAt": "2026-12-12T11:00:00Z"})
        self.assertTrue(self.build("a", timeline=timeline).facts.reopened)

    @covers("AT-SM-10", "AT-SM-13", "AT-SM-15")
    def test_the_timeline_attributes_the_status_change(self):
        change = lambda actor, auto=False, to="Todo": [{"__typename": "ProjectV2ItemStatusChangedEvent", "createdAt": "2026-12-12T12:00:00Z",
                                                       "previousStatus": "Backlog", "status": to, "wasAutomated": auto,
                                                       "actor": {"login": actor}}]
        for actor, auto, expected in (("folotp", False, "owner"), ("folotp-claude[bot]", False, "machine"),
                                      ("someone", False, "human"), ("github-actions", True, "github")):
            built = self.build("b", timeline=change(actor, auto))
            self.assertEqual(built.schedule_event["actor"], expected, actor)
        built = self.build("b", timeline=change("someone"))
        found = preview.schedule_attribution(built, self.config)
        self.assertEqual((found["outcome"].row, found["outcome"].request), (5, "unauthorized-schedule"))
        owner = preview.schedule_attribution(self.build("b", timeline=change("folotp")), self.config)
        self.assertIsNone(owner["outcome"].request)
        none = preview.schedule_attribution(self.build("b"), dict(self.config, autonomy="medium"))
        self.assertEqual((none["outcome"].request, none["outcome"].writes), (None, ()))  # unattributable, above `off`: left alone
        self.assertTrue(none["outcome"].refused)
        quiet = preview.schedule_attribution(self.build("b"), dict(self.config, autonomy="off"))
        self.assertIsNone(quiet["outcome"].request)
        self.assertIsNone(preview.schedule_attribution(self.build("a"), self.config))  # Backlog: nothing to attribute


class ReviewFixTests(unittest.TestCase):
    """Regressions found by the R3 code review."""

    def test_a_headline_never_prints_a_missing_value(self):
        from issue_triage import summary
        base = derive.Facts(status="In progress", claim=True, mapping="managed", triaged=True)
        state = derive.derive(base)
        self.assertEqual(summary.headline(state, {"claimant": None, "date": ""}), "In progress: an implementer")
        review = derive.derive(base.with_(status="In review", review_evidence=True, deliverable="design"))
        line = summary.headline(review, {"pr": None, "deliverable": "design"})
        self.assertNotIn("None", line)
        self.assertNotIn("#", line)

    def test_reviews_cut_by_the_page_limit_read_as_unknown_readiness(self):
        calls = []

        class Reader:
            def read(_, operation, repo, **options):
                calls.append((operation, options.get("page")))
                return {"items": [{"id": len(calls), "user": {"id": 5}, "state": "COMMENTED"}], "next": len(calls) + 1}

        extra = {"development": {"pull_requests": []}, "pulls": {7: {"user": {"id": 1, "type": "User"}, "draft": False,
                 "head": {"sha": "h"}, "base": {"ref": "main", "repo": {"default_branch": "main"}}}}}
        self.assertEqual(facts.REVIEW_PAGES, 4)
        reviews, complete = evidence.read_pages(Reader(), "pull-reviews", "o/r", limit=facts.REVIEW_PAGES, number=7)
        self.assertEqual((len(reviews), complete), (4, False))

    def test_a_triage_step_clears_the_reopen(self):
        from issue_triage import reconcile
        reopened = derive.Facts(status="Todo", mapping="managed", triaged=False, reopened=True)
        outcome = rules.Outcome(2, (rules.Write("summary", {"state": "triaged"}),))
        projected = reconcile.project(reopened, outcome)
        self.assertEqual((projected.triaged, projected.reopened), (True, False))


class CodexRoundOneTests(unittest.TestCase):
    """Regressions from Codex's review of the R3 pull request."""

    def test_a_citation_of_another_repositorys_issue_does_not_clear_a_candidate(self):
        self.assertEqual(lint.cited("- #33 and other/repo#34 and folotp/test-repo#35", "folotp/test-repo"), {33, 35})

    def test_a_reopen_is_judged_against_the_summarys_last_edit(self):
        timeline = [{"__typename": "ReopenedEvent", "createdAt": "2026-12-12T11:00:00Z"}]
        edited = {"created_at": "2026-12-12T10:00:00Z", "updated_at": "2026-12-12T12:00:00Z"}
        self.assertFalse(facts.reopened_since(timeline, edited))
        self.assertTrue(facts.reopened_since(timeline, {"created_at": "2026-12-12T10:00:00Z"}))

    def test_a_malformed_claim_means_nothing_was_recorded(self):
        self.assertEqual(facts.claim_of({"claim": "legacy"}), {})
        self.assertEqual(facts.claim_of({"claim": {"at": "2026-12-01"}}), {"at": "2026-12-01"})

    def test_a_cut_relationship_list_marks_the_preview_incomplete(self):
        fixture, loaded = load("owner")
        bundle = copy.deepcopy(fixture["bundle"])
        bundle["relationships"] = dict(bundle.get("relationships") or {}, truncated=["blocked_by"])
        extra = {"statuses": None, "development": None, "timeline": [], "pulls": {}, "reviews": {}, "timeline_cut": True}
        built = facts.build(bundle, extra, loaded)
        self.assertEqual(built.incomplete, ("blocked_by", "timeline"))
        view = preview.build(bundle, built, loaded, today=date(2026, 12, 13))
        self.assertTrue(view["withheld"])

    def test_the_previewed_summary_records_the_revision(self):
        view = replay("owner")[3]
        self.assertIn('"revision"', view["summary"])

    def test_a_comment_read_failure_is_not_an_empty_queue_row(self):
        from github_http import RequestFailed

        class Failing:
            def read(_, operation, repo, **options):
                if operation == "issue-comments":
                    raise RequestFailed(502)
                return QueueTests().reader([QueueTests().issue(1)], {}).read(operation, repo, **options)

        with self.assertRaises(evidence.EvidenceError):
            original = config.load_remote
            config.load_remote = lambda reader, repo: {"machine_identities": []}
            try:
                queue.collect(Failing(), "folotp/test-repo", "triage", today=date(2026, 12, 13))
            finally:
                config.load_remote = original


class GreptileRoundTests(unittest.TestCase):
    """Regressions from Greptile's review of the R3 pull request."""

    def test_a_hidden_step_is_not_finished(self):
        fixture, loaded = load("owner")
        bundle = copy.deepcopy(fixture["bundle"])
        bundle["relationships"] = {"blocked_by": [], "sub_issues": [{"ref": None, "state": None, "readable": False}]}
        extra = {"statuses": None, "development": None, "timeline": [], "pulls": {}, "reviews": {}}
        built = facts.build(bundle, extra, loaded)
        self.assertTrue(built.facts.sub_issues_open)
        self.assertEqual((built.context["done"], built.context["total"]), (0, 1))

    def test_a_ready_pr_moves_only_an_in_progress_issue(self):
        claimed = derive.Facts(status="Todo", mapping="managed", triaged=True, claim=True, pr="draft", deliverable="implementation")
        ready = rules.Event("pr_ready", actor="github")
        self.assertTrue(rules.transition(claimed.with_(status="Backlog"), ready).refused)
        self.assertTrue(rules.transition(claimed.with_(closed=True), ready).refused)
        self.assertFalse(rules.transition(claimed.with_(status="In progress"), ready).refused)

    def test_the_planner_closes_a_request_whose_condition_is_gone_and_raises_a_new_one_after_an_answer(self):
        from issue_triage import reconcile
        mapped = derive.Facts(status="Todo", mapping="managed", triaged=True, request="open", request_reason="unmapped-type",
                              pa_assigned=True, pa_assigned_by_writer=True)
        plan = reconcile.plan(mapped, "apply")
        self.assertIn(4, [o.row for o in plan.steps])
        self.assertEqual((plan.facts.request, plan.facts.request_reason), ("none", None))  # it can be raised again
        answered = derive.Facts(status="Todo", mapping="managed", triaged=True, request="answered", request_reason="question",
                                deliverable="operation")
        plan = reconcile.plan(answered, "apply")
        self.assertEqual([o.request for o in plan.steps if o.request], ["owner-operation"])

    def test_an_unknown_setter_is_not_permission_to_overwrite(self):
        from issue_triage import plan as plan_module
        chosen = {"type": {"value": "Bug", "confidence": "HIGH"}}
        writes = plan_module.direct_writes(type("V", (), {"plan": chosen, "ok": True})(), {"type": ("Task", None)}, "apply")
        self.assertEqual([w for w in writes[0] if w.kind == "set_type"], [])

    def test_an_outsiders_preview_is_the_stub(self):
        view = replay("outsider")[3]
        self.assertIn('"stub"', view["summary"])


def facts_plan(fact_values):
    from issue_triage import reconcile
    return reconcile.plan(fact_values, "apply")


class CommandTests(unittest.TestCase):
    """The command's operations with a stand-in reader: output, exit status and that nothing is written."""

    def run_command(self, case, *args):
        command = support.load_command()
        fixture, _ = load(case)
        recorded = fixture["reads"] + fixture["preview"]["reads"]
        reader = support.ReplayReader(recorded)
        command.evidence.run_reader = lambda repo=None: (reader, fixture["repo"])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = command.main(list(args) + [str(fixture["number"])] if args[0] in ("preview", "lint") else list(args))
        return status, out.getvalue(), err.getvalue()

    def config_args(self):
        return ["--config", str(FIXTURES / "config.json")]

    def test_preview_as_text_and_json(self):
        status, out, err = self.run_command("owner", "preview", *self.config_args())
        self.assertEqual((status, err), (0, ""))
        self.assertIn("state: needs-triage (rule 4 of 9)", out)
        self.assertTrue(out.rstrip().endswith("nothing was written"))
        status, out, _ = self.run_command("outsider", "preview", "--json", *self.config_args())
        data = json.loads(out)
        self.assertEqual((status, data["state"], data["state_after"], data["issue"]), (0, "needs-triage", "waiting-pa", 36))

    def test_lint_exit_status(self):
        status, out, _ = self.run_command("owner", "lint", *self.config_args())
        self.assertEqual(status, 1)
        self.assertIn("no-type", out)
        self.assertIn("does not conform", out)

    def test_misuse_is_refused(self):
        command = support.load_command()
        for args in (["preview"], ["preview", "x"], ["preview", "5", "5"], ["lint"], ["queue", "everything"],
                     ["queue", "owner", "review"], ["preview", "5", "--json", "--json"], ["lint", "5", "--json"]):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(command.main(args), 2, args)
            self.assertIn("Usage", err.getvalue())


class QueueTests(unittest.TestCase):
    OWNER = {"id": 1, "login": "folotp", "type": "User"}
    BOT = {"id": 50, "login": "folotp-claude[bot]", "type": "Bot"}

    def reader(self, issues, comments, machine=True, development=None, pulls=None):
        owner = self.OWNER
        development = development or {}
        pulls = pulls or {}
        bot = self.BOT

        class Reader:
            def read(_, operation, repo, **options):
                if operation == "repository":
                    return {"items": {"full_name": repo, "owner": owner}}
                if operation == "search-issues":
                    return {"items": {"total_count": 1, "items": [i for i in issues if any(a["login"] == "folotp" for a in i["assignees"])]}}
                if operation == "issues":
                    return {"items": issues, "next": None}
                if operation == "issue-comments":
                    return {"items": comments.get(options["number"], []), "next": None}
                if operation == "user":
                    return {"items": bot if machine else None}
                if operation == "issue-development":
                    found = development.get(options["number"], {"linked_branches": [], "pull_requests": []})
                    if found is None:
                        raise_not_found()
                    return {"items": found, "next": None}
                if operation == "pull":
                    return {"items": pulls[options["number"]], "next": None}
                if operation == "file":
                    raise_not_found()
                raise AssertionError(operation)
        return Reader()

    def issue(self, number, assignees=(), title=None):
        return {"number": number, "title": title or "issue %d" % number, "state": "open", "assignees": [
            {"login": a} for a in assignees]}

    def summary(self, cid, state, reason=None, headline="Triage is pending", **data):
        body = "<!-- harness-triage:summary v1 rev=1 -->\n**%s**\nWhy: x\nDo next: y\nSince: 2026-12-10\n\n```json\n%s\n```" % (
            headline, json.dumps(dict({"state": state, "request": {"reason": reason}}, **data)))
        return {"id": cid, "user": self.BOT, "body": body, "created_at": "2026-12-10T00:00:00Z", "updated_at": "2026-12-10T00:00:00Z"}

    def collect(self, view, issues, comments, **reads):
        from issue_triage import queue
        configuration = {"machine_identities": ["folotp-claude[bot]"]}
        original = config.load_remote
        config.load_remote = lambda reader, repo: configuration
        try:
            return queue.collect(self.reader(issues, comments, **reads), "folotp/test-repo", view, today=date(2026, 12, 13))
        finally:
            config.load_remote = original

    @covers("AT-CC-02")
    def test_the_views_group_by_the_recorded_state(self):
        issues = [self.issue(5, ["folotp"]), self.issue(4), self.issue(3), self.issue(2), self.issue(1)]
        comments = {
            5: [self.summary(10, "waiting-pa", "question", headline="YOUR MOVE: triage asked you something")],
            4: [self.summary(11, "in-review", headline="YOUR REVIEW: pull request (#9)", next_actor="owner")],
            3: [self.summary(12, "ready-for-implementation", headline="Scheduled: nobody has started")],
            2: [self.summary(13, "in-progress", claim={"at": "2026-11-20T00:00:00Z"}, headline="In progress: bot since 2026-11-20")],
            1: [],
        }
        views = {"owner": [5], "review": [4], "implement": [3], "triage": [1], "stale": [2]}
        self.assertEqual(self.collect("stale", issues, comments, development={2: self.branch(None)})[1], True)
        for view, numbers in views.items():
            rows, truncated = self.collect(view, issues, comments)
            self.assertEqual(([r.number for r in rows], truncated), (numbers, False), view)
        rows, _ = self.collect("owner", issues, comments)
        self.assertEqual(rows[0].headline, "YOUR MOVE: triage asked you something")
        self.assertEqual(rows[0].reason, "question")
        text = queue.render("owner", rows, False)
        self.assertIn("#5  YOUR MOVE", text)
        self.assertEqual(queue.as_json(rows)[0]["state"], "waiting-pa")

    def test_a_forged_summary_is_not_a_record(self):
        forged = self.summary(10, "in-review", headline="YOUR REVIEW: pull request (#9)")
        forged["user"] = self.OWNER  # not a machine identity
        rows, _ = self.collect("review", [self.issue(4)], {4: [forged]})
        self.assertEqual(rows, [])
        rows, _ = self.collect("triage", [self.issue(4)], {4: [forged]})
        self.assertEqual([r.number for r in rows], [4])

    def test_a_view_stops_at_its_cap_and_says_so(self):
        issues = [self.issue(n) for n in range(1, queue.QUEUE_ISSUES + 6)]
        rows, truncated = self.collect("triage", issues, {})
        self.assertEqual((len(rows), truncated), (queue.QUEUE_ISSUES, True))
        self.assertIn("incomplete", queue.render("triage", rows, truncated))

    def test_pull_requests_and_closed_issues_are_not_queued(self):
        listed = [dict(self.issue(1), pull_request={"url": "x"}), dict(self.issue(2), state="closed"), self.issue(3)]
        rows, _ = self.collect("triage", listed, {})
        self.assertEqual([r.number for r in rows], [3])

    CLAIM = {"identity": "folotp-claude[bot]", "branch": "2-fix", "at": "2026-11-20T00:00:00Z"}

    def branch(self, committed_at, name="2-fix", pull=None):
        pulls = [{"ref": "folotp/test-repo#%d" % pull, "state": "OPEN", "merged": False, "draft": True, "head": name}] if pull else []
        return {"linked_branches": [{"name": name, "oid": "x", "committed_at": committed_at}], "pull_requests": pulls}

    def stale(self, development, comments=(), pulls=None, number=2):
        issues = [self.issue(number)]
        recorded = [self.summary(13, "in-progress", claim=self.CLAIM, headline="In progress: bot since 2026-11-20")] + list(comments)
        return self.collect("stale", issues, {number: recorded}, development={number: development}, pulls=pulls)

    def test_an_old_claim_with_a_recent_commit_is_not_listed(self):
        self.assertEqual(self.stale(self.branch("2026-12-10T08:00:00Z")), ([], False))

    def test_an_old_claim_with_a_recent_pull_request_update_is_not_listed(self):
        rows = self.stale(self.branch("2026-11-21T08:00:00Z", pull=7), pulls={7: {"updated_at": "2026-12-11T08:00:00Z"}})
        self.assertEqual(rows, ([], False))

    def test_an_old_claim_with_a_comment_by_the_claimant_is_not_listed(self):
        comment = {"id": 99, "user": self.BOT, "body": "still on it", "created_at": "2026-12-12T08:00:00Z"}
        self.assertEqual(self.stale(self.branch("2026-11-21T08:00:00Z"), comments=[comment]), ([], False))

    def test_an_old_claim_with_no_activity_is_listed(self):
        rows, truncated = self.stale(self.branch("2026-11-21T08:00:00Z"))
        self.assertEqual(([r.number for r in rows], truncated), ([2], False))

    def test_only_the_pull_requests_of_the_claimed_branch_are_read(self):
        development = self.branch("2026-11-21T08:00:00Z")
        development["pull_requests"] = [{"ref": "folotp/test-repo#9", "state": "OPEN", "merged": False,
                                         "draft": True, "head": "someone-elses"}]
        rows, truncated = self.stale(development)  # the reader fails the test on a `pull` read it was not given
        self.assertEqual(([r.number for r in rows], truncated), ([2], False))

    def test_a_young_claim_costs_no_evidence_read(self):
        self.CLAIM = dict(self.CLAIM, at="2026-12-10T00:00:00Z")
        self.assertEqual(self.stale(None), ([], False))  # a failing development read would be reported if it were made

    def test_unreadable_evidence_is_incomplete_not_idle(self):
        for development in (None, self.branch(None)):  # the read fails; the branch tip has no readable commit time
            rows, truncated = self.stale(development)
            self.assertEqual(([r.number for r in rows], truncated), ([], True))


def raise_not_found():
    from github_http import RequestFailed
    raise RequestFailed(404)


if __name__ == "__main__":
    unittest.main()


class TimelineReplayTests(unittest.TestCase):
    """#277 and #278: `facts.gather` and `preview` replayed on long timelines, read newest first.

    Each case replays the reads `preview` makes (the status, the development links, then the timeline pages the
    reader returns newest first, 50 a page) on the owner's fixture issue, triaged, with a summary.
    """

    REPO, NUMBER = "folotp/test-repo", 35

    def setUp(self):
        self.fixture, self.config = load("owner")
        self.bundle = copy.deepcopy(self.fixture["bundle"])
        self.bundle["triaged"] = True
        self.bundle["summary"] = {"created_at": self.at(0), "updated_at": self.at(150 * 60), "data": {}}

    @staticmethod
    def at(seconds):
        """A GitHub timestamp `seconds` after 2026-12-01T00:00:00Z."""
        from datetime import datetime, timedelta
        return (datetime(2026, 12, 1) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def event(self, kind, seconds, actor="folotp", **fields):
        return {"__typename": kind, "createdAt": self.at(seconds), "actor": {"login": actor}, **fields}

    def fillers(self, count):
        """`count` label events, one a minute from the start: the old history of a long issue."""
        return [self.event("LabeledEvent", minute * 60, label={"name": "x"}) for minute in range(count)]

    def reads(self, status, oldest_first):
        """The recorded reads of `preview`: the timeline paged as the reader returns it, newest first."""
        newest_first = list(reversed(oldest_first))
        pages = [newest_first[start:start + 50] for start in range(0, len(newest_first), 50)] or [[]]
        entries = [
            {"operation": "planning-statuses", "repo": self.REPO, "options": {"number": self.NUMBER},
             "result": {"items": {"definitions": STATUS_DEFINITIONS, "status": {"id": status}}, "next": None}},
            {"operation": "issue-development", "repo": self.REPO, "options": {"number": self.NUMBER},
             "result": {"items": {"linked_branches": [], "pull_requests": []}, "next": None}}]
        for index, page in enumerate(pages):
            options = {"number": self.NUMBER} if index == 0 else {"number": self.NUMBER, "cursor": "C%d" % index}
            entries.append({"operation": "issue-timeline", "repo": self.REPO, "options": options,
                            "result": {"items": page, "next": "C%d" % (index + 1) if index + 1 < len(pages) else None}})
        return entries

    def replay(self, status, oldest_first):
        """`(reader, built, view)`: the reader keeps the reads that were never made."""
        reader = support.ReplayReader(self.reads(status, oldest_first))
        extra = facts.gather(reader, self.REPO, self.NUMBER, self.bundle, self.config)
        built = facts.build(self.bundle, extra, self.config)
        return reader, built, preview.build(self.bundle, built, self.config, today=date(2026, 12, 13))

    def unread_pages(self, reader):
        return [entry for entry in reader.recorded if entry["operation"] == "issue-timeline"]

    def all_writes(self, view):
        return [w["kind"] for w in view["made"] + view["proposed"]] + [w["kind"] for w in (view["scheduling"] or {}).get("writes", [])]

    @covers("AT-SM-10")
    def test_the_newest_status_change_and_reopen_of_a_long_timeline_are_read(self):
        """#277: past 100 events, the owner's move and the reopen are the newest events, read first."""
        timeline = self.fillers(128) + [
            self.event("ProjectV2ItemStatusChangedEvent", 200 * 60, previousStatus="Backlog", status="Todo", wasAutomated=False),
            self.event("ReopenedEvent", 210 * 60, stateReason="REOPENED")]
        self.assertGreater(len(timeline), 100)
        reader, built, view = self.replay("b", timeline)
        self.assertEqual(len(self.unread_pages(reader)), 2)  # the first page already reaches past both
        self.assertEqual((built.schedule_event["actor"], built.schedule_event["at"]), ("owner", self.at(200 * 60)))
        self.assertTrue(built.facts.reopened)
        self.assertEqual(view["state"], "needs-triage")
        self.assertNotIn("timeline", built.incomplete)
        self.assertEqual(view["scheduling"]["request"], None)  # the owner's act: no revert, no request
        self.assertNotIn("status", self.all_writes(view))

    def test_a_reopen_older_than_the_first_page_is_read_back_to_the_summary(self):
        self.bundle["summary"]["updated_at"] = self.at(5 * 60)
        timeline = self.fillers(10) + [self.event("ReopenedEvent", 10 * 60 + 30)] + [
            self.event("LabeledEvent", (20 + minute) * 60, label={"name": "y"}) for minute in range(150)]
        reader, built, view = self.replay("a", timeline)
        self.assertEqual(self.unread_pages(reader), [])
        self.assertTrue(built.facts.reopened)
        self.assertEqual(view["incomplete"], [])

    def test_a_timeline_cut_at_the_page_limit_is_incomplete_and_never_acted_on(self):
        """#277: the newest status change may lie beyond the read: no attribution, no revert, no write."""
        self.bundle["summary"]["updated_at"] = self.at(0)
        timeline = self.fillers(400)  # 8 pages, no status change: the read cannot cover a scheduled status
        reader, built, view = self.replay("b", timeline)
        self.assertEqual(len(self.unread_pages(reader)), 8 - facts.TIMELINE_PAGES)
        self.assertIn("timeline", built.incomplete)
        self.assertIn("timeline was cut at its page limit", " ".join(view["incomplete"]))
        self.assertTrue(view["withheld"])
        self.assertIsNone(view["scheduling"])  # row 5 attributes nothing on a cut timeline
        self.assertEqual(self.all_writes(view), [])
        self.assertIn("incomplete: timeline was cut at its page limit", preview.render(view))

    def test_a_long_timeline_on_a_backlog_issue_needs_no_status_change(self):
        """Attribution is read only for a scheduled status: a Backlog issue stops at the summary."""
        timeline = self.fillers(400)
        reader, built, _ = self.replay("a", timeline)
        self.assertNotIn("timeline", built.incomplete)
        self.assertEqual(len(self.unread_pages(reader)), 3)  # pages 1 to 5 reach the summary at minute 150

    def assigned_move(self, assigner, assignee, gap=2):
        """An assignment, then GitHub's automated Backlog to Todo move `gap` seconds later, after a long history."""
        return self.fillers(120) + [
            self.event("AssignedEvent", 300 * 60, actor=assigner, assignee={"login": assignee}),
            self.event("ProjectV2ItemStatusChangedEvent", 300 * 60 + gap, actor=assigner,
                       previousStatus="Backlog", status="Todo", wasAutomated=True)]

    @covers("AT-SM-10")
    def test_the_owners_assignment_makes_githubs_move_the_owners_act(self):
        """#278: no revert is planned for the Todo that the owner's assignment caused (D3)."""
        _, built, view = self.replay("b", self.assigned_move("folotp", "someone"))
        seen = built.schedule_event
        self.assertEqual((seen["actor"], seen["via_assignment"], seen["matches_record"]), ("github", True, False))
        self.assertIsNone(view["scheduling"]["request"])
        self.assertNotIn("status", self.all_writes(view))
        self.assertIn("(the owner's act)", preview.render(view))

    @covers("AT-SM-13")
    def test_another_persons_assignment_does_not_schedule(self):
        for assigner, gap in (("someone", 2), ("folotp", 5 * 60)):  # a non-owner, or an assignment too long before
            with self.subTest(assigner=assigner, gap=gap):
                _, built, view = self.replay("b", self.assigned_move(assigner, "copilot", gap=gap))
                self.assertFalse(built.schedule_event["via_assignment"])
                self.assertEqual(view["scheduling"]["request"], "unauthorized-schedule")
                self.assertIn({"kind": "status", "value": "Backlog", "judgment": False}, view["scheduling"]["writes"])

    @covers("AT-SM-80")
    def test_the_writers_recorded_assignment_of_pa_is_restored_not_reported(self):
        """#278: the move GitHub made because the writer assigned PA matches the summary's record."""
        self.bundle["issue"]["assignees"] = ["folotp"]
        self.bundle["summary"]["data"] = {"pa_assigned_by_writer": True}
        _, built, view = self.replay("b", self.assigned_move("folotp-claude[bot]", "folotp"))
        seen = built.schedule_event
        self.assertEqual((seen["actor"], seen["matches_record"], seen["via_assignment"]), ("writer", True, False))
        self.assertIsNone(view["scheduling"]["request"])
        self.assertEqual(view["scheduling"]["writes"][0], {"kind": "status", "value": "Backlog", "judgment": False})
        self.assertIn("the writer's own assignment", preview.render(view))
        self.bundle["summary"]["data"] = {}  # no record: the same move is unexplained, and row 5 reports it
        _, unrecorded, view = self.replay("b", self.assigned_move("folotp-claude[bot]", "folotp"))
        self.assertEqual((unrecorded.schedule_event["actor"], unrecorded.schedule_event["matches_record"]), ("github", False))
        self.assertEqual(view["scheduling"]["request"], "unauthorized-schedule")


class ClaimActivityTests(unittest.TestCase):
    """#280: a claim is stale after 14 days without activity (D6), not 14 days after it was recorded.

    `facts.gather` derives the claim's last activity (newest commit of its branch, update of its pull request,
    comment by the claimant); `preview` and `queue stale` both measure the idle time from it. Replayed on a
    claim recorded 2026-11-20, 23 days before the day of the replay.
    """

    REPO, NUMBER, TODAY = "folotp/test-repo", 35, date(2026, 12, 13)
    CLAIM = {"identity": "folotp-claude[bot]", "branch": "35-fix-it", "at": "2026-11-20T00:00:00Z"}
    OLD, RECENT = "2026-11-21T08:00:00Z", "2026-12-10T08:00:00Z"

    def setUp(self):
        self.fixture, self.config = load("owner")
        self.bundle = copy.deepcopy(self.fixture["bundle"])
        self.bundle["triaged"] = True
        self.bundle["comments"] = []
        self.bundle["summary"] = {"created_at": "2026-11-20T00:00:00Z", "updated_at": "2026-11-20T00:00:00Z",
                                  "data": {"claim": dict(self.CLAIM)}}

    def development(self, committed_at, pull=None):
        pulls = [{"ref": "%s#%d" % (self.REPO, pull), "state": "OPEN", "merged": False, "draft": True,
                  "head": self.CLAIM["branch"]}] if pull else []
        return {"linked_branches": [{"name": self.CLAIM["branch"], "oid": "x", "committed_at": committed_at}],
                "pull_requests": pulls}

    def preview(self, development, pull=None, comments=()):
        """`(view, built)` of `preview` on the claim, reading exactly what `gather` and `build` need."""
        self.bundle["comments"] = [{"author": {"login": login}, "created_at": at, "role": (role or ["comment"])[0]}
                                  for login, at, *role in comments]
        reads = [("planning-statuses", {"number": self.NUMBER}, {"definitions": STATUS_DEFINITIONS, "status": {"id": "c"}}),
                 ("issue-development", {"number": self.NUMBER}, development),
                 ("issue-timeline", {"number": self.NUMBER}, [])]
        if pull:
            reads.append(("pull", {"number": pull[0]}, dict(pull[1], user={"id": 999, "type": "User"}, draft=True,
                                                          head={"sha": "h"}, base={"ref": "main", "repo": {"default_branch": "main"}})))
        reader = support.ReplayReader([
            {"operation": op, "repo": self.REPO, "options": options, "result": {"items": items, "next": None}}
            for op, options, items in reads])
        extra = facts.gather(reader, self.REPO, self.NUMBER, self.bundle, self.config)
        built = facts.build(self.bundle, extra, self.config)
        self.assertEqual(reader.recorded, [])  # no read beyond what the derivation already made
        return preview.build(self.bundle, built, self.config, today=self.TODAY), built

    @staticmethod
    def requests(view):
        return [step["request"] for step in view["plan"]]

    def test_an_old_claim_with_a_recent_commit_is_not_stale(self):
        view, built = self.preview(self.development(self.RECENT))
        self.assertEqual(built.claim_activity.at, self.RECENT)
        self.assertNotIn("stale-claim", self.requests(view))
        self.assertEqual(view["incomplete"], [])

    def test_an_old_claim_with_a_recent_pull_request_update_is_not_stale(self):
        view, _ = self.preview(self.development(self.OLD, pull=7), pull=(7, {"updated_at": self.RECENT}))
        self.assertNotIn("stale-claim", self.requests(view))

    def test_an_old_claim_with_a_comment_by_the_claimant_is_not_stale(self):
        view, built = self.preview(self.development(self.OLD), comments=[("folotp-claude[bot]", self.RECENT)])
        self.assertEqual(built.claim_activity.at, self.RECENT)
        self.assertNotIn("stale-claim", self.requests(view))

    def test_a_comment_by_someone_else_is_not_the_claims_activity(self):
        view, built = self.preview(self.development(self.OLD), comments=[("folotp", self.RECENT)])
        self.assertEqual(built.claim_activity.at, self.OLD)
        self.assertIn("stale-claim", self.requests(view))

    def test_an_old_claim_with_no_activity_is_still_stale(self):
        view, built = self.preview(self.development(self.OLD))  # only the branch's first commit, long before
        self.assertEqual(facts.idle_days(self.bundle["summary"]["data"], built.claim_activity, self.TODAY), 22)
        self.assertIn("stale-claim", self.requests(view))
        self.assertEqual(view["incomplete"], [])

    def test_the_triage_summary_by_the_claimant_identity_is_not_activity(self):
        view, built = self.preview(self.development(self.OLD), comments=[("folotp-claude[bot]", self.RECENT, "summary")])
        self.assertEqual(built.claim_activity.at, self.OLD)
        self.assertIn("stale-claim", self.requests(view))

    def test_a_branch_tip_older_than_the_claim_does_not_make_it_older(self):
        _, built = self.preview(self.development("2026-11-01T00:00:00Z"))
        self.assertEqual(facts.idle_days(self.bundle["summary"]["data"], built.claim_activity, self.TODAY), 23)

    def test_an_unreadable_branch_is_incomplete_not_idle(self):
        view, built = self.preview(self.development(None))
        self.assertEqual(built.claim_activity.unread, ("the newest commit of 35-fix-it",))
        self.assertIsNone(facts.idle_days(self.bundle["summary"]["data"], built.claim_activity, self.TODAY))
        self.assertNotIn("stale-claim", self.requests(view))
        self.assertTrue(view["withheld"])  # an incomplete read plans no write
        self.assertIn("claim's activity was not read", " ".join(view["incomplete"]))
        self.assertFalse(view["made"] or view["proposed"])
