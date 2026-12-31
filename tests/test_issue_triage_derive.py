"""State derivation, inconsistent combinations, review evidence, the readiness stub and the next actor (ADR D3, D17).

The enumeration test builds every combination of D3's inputs and checks `derive` against an oracle that is
written here, from the ADR's table, and shares no code with `derive.RULES`.
"""

import itertools
import unittest

import triage_support as support
from triage_ids import covers

from issue_triage import derive, readiness, statuses, vocabulary
from issue_triage.derive import Facts

STATUSES = (None, "Backlog", "Todo", "In progress", "In review", "Done", "Not planned", "Duplicate")


def oracle(f):
    """D3's table, row by row, for one combination. Returns (state, inconsistent codes)."""
    claim = f.claim or f.pr != "none"
    codes = set()
    if f.status == "In progress" and f.blocked_by_open:
        codes.add("in-progress-with-blocker")
    if f.status == "In progress" and not claim:
        codes.add("in-progress-without-claim")
    if f.status == "In review" and not f.review_evidence:
        codes.add("in-review-without-evidence")
    if f.closed and f.pa_assigned_by_writer:
        codes.add("closed-and-assigned")
    if f.closed:
        return "closed", codes
    if f.mapping == "unmanaged":
        return "unmanaged", codes
    if f.request == "open" and f.pa_assigned:
        return "waiting-pa", codes
    if not f.triaged or f.reopened or f.mapping == "unmapped" or codes:
        return "needs-triage", codes
    if f.blocked_by_open or f.sub_issues_open:
        return "blocked", codes
    if f.status in (None, "Backlog"):
        return "ready-to-schedule", codes
    if f.status == "Todo":
        return ("in-progress" if claim else "ready-for-implementation"), codes
    if f.status == "In progress":
        return "in-progress", codes
    if f.status == "In review":
        return "in-review", codes
    raise AssertionError("the oracle has no row for %r" % (f,))


def combinations():
    """Every combination of the inputs AT-SM-02 lists, plus `reopened`: 110,592 of them."""
    for (status, request, pa, blocker, steps, claim, pr, deliverable, evidence, triaged, mapping,
         reopened) in itertools.product(
            STATUSES, derive.REQUESTS, (False, True), (False, True), (False, True), (False, True), derive.PULLS,
            vocabulary.DELIVERABLE_NAMES, (False, True), (False, True), derive.MAPPINGS, (False, True)):
        yield Facts(status=status, closed=status in vocabulary.CLOSED_STATUSES, mapping=mapping, request=request,
                    request_reason="question" if request == "open" else None, pa_assigned=pa,
                    pa_assigned_by_writer=pa, blocked_by_open=blocker, sub_issues_open=steps, claim=claim, pr=pr,
                    deliverable=deliverable, review_evidence=evidence, triaged=triaged, reopened=reopened)


class DerivationTests(unittest.TestCase):
    @covers("AT-SM-02")
    def test_every_combination_has_exactly_one_state(self):
        reached, wrong = set(), []
        for facts in combinations():
            matching = [name for name, matches in derive.RULES if matches(facts)]
            self.assertTrue(matching, "no rule matches %r" % (facts,))
            result = derive.derive(facts)
            expected, codes = oracle(facts)
            if (result.state, set(result.inconsistent) - {"unknown-status"}) != (expected, codes):
                wrong.append((facts, result.state, expected))
            self.assertEqual(result.state, matching[0], "the state is the first matching rule")
            self.assertEqual(result.precedence, vocabulary.STATE_NAMES.index(result.state) + 1)
            reached.add(result.state)
        self.assertEqual(wrong[:3], [])
        self.assertEqual(reached, set(vocabulary.STATE_NAMES), "every state is reachable")

    @covers("AT-SM-02")
    def test_inconsistent_combinations_are_named(self):
        cases = (
            (Facts(status="In progress", blocked_by_open=True, claim=True, triaged=True), "in-progress-with-blocker"),
            (Facts(status="In progress", triaged=True), "in-progress-without-claim"),
            (Facts(status="In review", deliverable="verification", triaged=True, review_evidence=False),
             "in-review-without-evidence"),  # a failed verification set In review by hand
            (Facts(status="Done", closed=True, pa_assigned_by_writer=True), "closed-and-assigned"),
            (Facts(status="Todo", triaged=True, unknown_status=True), "unknown-status"),
        )
        for facts, code in cases:
            with self.subTest(code=code):
                self.assertIn(code, derive.inconsistencies(facts))
        self.assertEqual(derive.derive(cases[0][0]).state, "needs-triage")
        self.assertEqual(derive.derive(cases[3][0]).state, "closed")  # the closure wins; reconcile unassigns PA

    @covers("AT-SM-02")
    def test_a_linked_pr_is_the_active_claim(self):
        todo = Facts(status="Todo", triaged=True)
        self.assertEqual(derive.derive(todo).state, "ready-for-implementation")
        self.assertEqual(derive.derive(todo.with_(pr="draft")).state, "in-progress")
        self.assertEqual(derive.derive(todo.with_(claim=True)).state, "in-progress")

    @covers("AT-SM-03")
    def test_waiting_pa_needs_pa_assigned(self):
        asked = Facts(status="Backlog", triaged=True, request="open", request_reason="question")
        self.assertEqual(derive.derive(asked.with_(pa_assigned=True)).state, "waiting-pa")
        self.assertNotEqual(derive.derive(asked).state, "waiting-pa")  # PA unassigned themself: "seen, leave it"
        for facts in combinations():
            if derive.derive(facts).state == "waiting-pa":
                self.assertTrue(facts.pa_assigned and facts.request == "open" and facts.request_reason)

    @covers("AT-SM-05")
    def test_an_answered_request_is_not_waiting(self):
        answered = Facts(status="In progress", claim=True, triaged=True, request="answered", pa_assigned=False)
        self.assertEqual(derive.derive(answered).state, "in-progress")  # the status stays, the claim survives

    def test_the_rule_table_follows_the_adr(self):
        self.assertEqual([name for name, _ in derive.RULES], list(vocabulary.STATE_NAMES))
        rows = [row[1].strip("`") for row in support.adr_table("#", "State")]
        self.assertEqual(rows, list(vocabulary.STATE_NAMES))


class ReviewEvidenceTests(unittest.TestCase):
    def test_evidence_by_deliverable(self):
        ev = derive.review_evidence
        self.assertTrue(ev("design", pr="ready"))
        self.assertTrue(ev("design", design_comment=True))
        self.assertFalse(ev("design", pr="draft"))
        self.assertTrue(ev("implementation", pr="ready"))
        self.assertFalse(ev("implementation", pr="draft", design_comment=True))
        self.assertTrue(ev("verification", latest_result="pass"))
        self.assertFalse(ev("verification", latest_result="fail"))  # the latest result decides
        self.assertFalse(ev("operation", pr="ready", latest_result="pass"))

    @covers("AT-SM-84")
    def test_an_unknown_deliverable_takes_a_ready_pull_request_as_evidence(self):
        self.assertTrue(derive.review_evidence(None, pr="ready"))
        self.assertFalse(derive.review_evidence(None, pr="draft"))
        self.assertFalse(derive.review_evidence(None, design_comment=True, latest_result="pass"))


class ReadinessTests(unittest.TestCase):
    review = staticmethod(lambda rid, user, state: {"id": rid, "user": {"id": user}, "state": state})

    @covers("AT-SM-36")
    def test_next_actor_by_verdict(self):
        base = Facts(status="In review", pr="ready", deliverable="implementation", review_evidence=True, triaged=True)
        owner = derive.derive(base)
        self.assertEqual(owner.next_actor, derive.NextActor("owner", False))
        self.assertTrue(derive.is_pa_move(owner))
        fixing = derive.derive(base.with_(readiness="needs-implementer"))
        self.assertEqual(fixing.next_actor.actor, "implementer")
        self.assertFalse(derive.is_pa_move(fixing))
        pending = derive.derive(base.with_(readiness="pending-automated"))
        self.assertEqual(pending.next_actor.actor, "automated-reviewer")
        self.assertFalse(derive.is_pa_move(pending))
        unknown = derive.derive(base.with_(readiness="unknown"))
        self.assertEqual(unknown.next_actor, derive.NextActor("owner", True))  # errs toward the owner
        self.assertTrue(derive.is_pa_move(unknown))

    def test_a_machine_acceptor_takes_a_design_comment_or_a_verification(self):
        design = Facts(status="In review", deliverable="design", review_evidence=True, triaged=True)
        self.assertEqual(derive.derive(design).next_actor.actor, "owner")
        accepted = derive.derive(design.with_(machine_acceptor=True))
        self.assertEqual(accepted.next_actor.actor, "machine-approver")
        self.assertFalse(derive.is_pa_move(accepted))

    @covers("AT-SM-36", "AT-SM-39")
    def test_the_stub_decides_from_reviews_alone(self):
        r = self.review
        self.assertEqual(readiness.stub(7, "abc", [])["verdict"], "ready")
        self.assertEqual(readiness.stub(7, "abc", [r(1, 5, "COMMENTED")])["verdict"], "ready")
        blocked = readiness.stub(7, "abc", [r(1, 5, "CHANGES_REQUESTED")])
        self.assertEqual((blocked["verdict"], blocked["head_sha"], blocked["pr"]), ("needs-implementer", "abc", 7))
        approved_later = [r(1, 5, "CHANGES_REQUESTED"), r(2, 5, "APPROVED")]
        self.assertEqual(readiness.stub(7, "abc", approved_later)["verdict"], "ready")
        self.assertEqual(readiness.stub(7, "abc", [r(1, 5, "CHANGES_REQUESTED"), r(2, 6, "APPROVED")])["verdict"],
                         "needs-implementer")  # another reviewer's approval does not clear it
        self.assertEqual(readiness.stub(7, "abc", [r(1, 5, "CHANGES_REQUESTED"), r(2, 5, "DISMISSED")])["verdict"],
                         "ready")
        failed = readiness.stub(7, "abc", None)
        self.assertEqual(failed["verdict"], "unknown")
        self.assertTrue(failed["reasons"])

    @covers("AT-SM-39")
    def test_a_result_for_an_older_head_is_stale(self):
        result = readiness.stub(7, "old", [])
        self.assertTrue(readiness.current(result, "old"))
        self.assertFalse(readiness.current(result, "new"))
        self.assertFalse(readiness.current({"verdict": "ready"}, "new"))  # a claim of "ready" with no head
        self.assertFalse(readiness.current("ready", "new"))
        self.assertEqual(set(readiness.stub(7, "abc", [])), {"pr", "head_sha", "verdict", "reasons"})


class StatusAdapterTests(unittest.TestCase):
    @staticmethod
    def definition(status_id, name, key):
        return {"id": status_id, "name": name, "category": {"key": key}}

    def definitions(self):
        return [self.definition("a", "Backlog", "backlog"), self.definition("b", "Todo", "planned"),
                self.definition("c", "In progress", "started"), self.definition("d", "In review", "started"),
                self.definition("e", "Done", "completed"), self.definition("f", "Not planned", "not_planned"),
                self.definition("g", "Duplicate", "duplicate")]

    def test_matches_by_id_and_category_never_by_name(self):
        renamed = [dict(d, name="Statut %d" % i) for i, d in enumerate(self.definitions())]
        adapter = statuses.Adapter(renamed)
        self.assertEqual([adapter.canonical({"id": i}) for i in "abcdefg"],
                         ["Backlog", "Todo", "In progress", "In review", "Done", "Not planned", "Duplicate"])
        self.assertIsNone(adapter.canonical(None))
        self.assertEqual(adapter.status_id("In review"), "d")

    def test_it_fails_closed(self):
        adapter = statuses.Adapter(self.definitions())
        with self.assertRaises(statuses.UnknownStatus):
            adapter.canonical({"id": "zzz"})
        with self.assertRaises(statuses.UnknownStatus):
            statuses.Adapter(self.definitions()[:3] + self.definitions()[4:])  # one `started` status only
        with self.assertRaises(statuses.UnknownStatus):
            statuses.Adapter(self.definitions() + [self.definition("h", "Parked", "paused")])
        with self.assertRaises(statuses.UnknownStatus):
            statuses.Adapter([self.definitions()[0], {"id": 1}])

    def test_the_order_guess_is_guarded_and_can_be_overridden(self):
        swapped = self.definitions()
        swapped[2], swapped[3] = swapped[3], swapped[2]  # In review listed first
        with self.assertRaises(statuses.UnknownStatus):
            statuses.Adapter(swapped)
        adapter = statuses.Adapter(swapped, in_review_id="d")  # an explicit id removes the guess
        self.assertEqual((adapter.canonical({"id": "c"}), adapter.canonical({"id": "d"})),
                         ("In progress", "In review"))
        with self.assertRaises(statuses.UnknownStatus):
            statuses.Adapter(self.definitions(), in_review_id="a")  # not a `started` status

    def test_the_fixture_of_the_reader_is_accepted(self):
        import json
        data = json.loads((support.ROOT / "tests/fixtures/github_read/statuses-233.json").read_text())["data"]
        shaped = data["repository"]["planningStatuses"]["nodes"]
        adapter = statuses.Adapter(shaped)
        self.assertEqual(adapter.canonical(data["repository"]["issue"]["status"]), "Backlog")


if __name__ == "__main__":
    unittest.main()
