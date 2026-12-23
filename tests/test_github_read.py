"""Reader operations that issue triage needs (#233, ADR 0001 D11), on recorded GitHub responses.

The files of tests/fixtures/github_read were recorded on 2026-12-12 from the public repository
folotp/pa-agent-kit with the reader's own queries (`labels.json` keeps its first three labels). The
unreadable-target cases below are derived from them by hand, because no recorded repository has a hidden
cross-repository target. `timeline-166.json` holds all 45 events of #166, so the backward query of #277
(`last:50`) returns the same nodes; only its `pageInfo` was renamed by hand to the backward fields. No test
calls the network.
"""
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from test_github_transport import CLI, Response, WebFixture

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness/lib"))
from github_http import GitHub, Refusal
from github_read import (GRAPHQL, GRAPHQL_OF_ISSUE, OPERATIONS, READS_PER_RUN, SEARCHES_PER_RUN, UNREADABLE, Budget,
                         Reader, accepted_keys, required_keys)

FIXTURES = ROOT / "tests/fixtures/github_read"
REPO = "folotp/pa-agent-kit"


def recorded(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def reader_for(*responses, budget=None):
    fixture = WebFixture()
    fixture.responses = [Response(200, response) if isinstance(response, (dict, list)) else response
                         for response in responses]
    return Reader(GitHub(fixture.connect), lambda owner: "fixture-reader-only", budget), fixture


def read_one(operation, name, **options):
    reader, fixture = reader_for(recorded(name))
    return reader.read(operation, REPO, **options), fixture


def refs(targets):
    return [target["ref"] for target in targets]


class LabelsTest(unittest.TestCase):
    def test_labels_return_name_description_and_color_by_page(self):
        reader, fixture = reader_for(recorded("labels"))
        result = reader.read("labels", REPO)
        self.assertLessEqual({"name", "description", "color"}, result["items"][0].keys())
        self.assertEqual(3, len(result["items"]))
        self.assertIsNone(result["next"])
        self.assertIn("/repos/folotp/pa-agent-kit/labels", fixture.requests[0][3])
        self.assertIn("page=1", fixture.requests[0][3])

    def test_a_next_link_gives_the_next_page(self):
        reader, _ = reader_for(Response(200, [{"name": "bug"}], {"Link": '<https://example.invalid/x>; rel="next"'}))
        self.assertEqual(2, reader.read("labels", REPO)["next"])


class RelationshipsTest(unittest.TestCase):
    def test_every_edge_gives_owner_repo_number_and_state(self):
        result, fixture = read_one("issue-relationships", "relationships-233", number=233)
        items = result["items"]
        self.assertEqual({"ref": "folotp/pa-agent-kit#166", "state": "OPEN", "readable": True}, items["parent"])
        self.assertEqual({"ref": "folotp/pa-agent-kit#231", "state": "CLOSED", "readable": True}, items["blocked_by"][0])
        self.assertEqual(["folotp/pa-agent-kit#241", "folotp/pa-agent-kit#234"], refs(items["blocking"]))
        self.assertEqual([], items["sub_issues"])
        self.assertEqual([], items["relates_to"])
        self.assertEqual([], items["truncated"])
        self.assertEqual({"owner": "folotp", "name": "pa-agent-kit", "number": 233}, fixture.requests[0][4]["variables"])

    def test_parent_sub_issues_and_relates_to(self):
        items = read_one("issue-relationships", "relationships-166", number=166)[0]["items"]
        self.assertIsNone(items["parent"])
        self.assertEqual("folotp/pa-agent-kit#177", items["sub_issues"][0]["ref"])
        self.assertEqual(4, len(items["relates_to"]))
        self.assertEqual(["folotp/pa-agent-kit#268"], refs(items["blocking"]))

    def test_a_hidden_target_is_an_explicit_unreadable_entry_beside_the_readable_ones(self):
        payload = recorded("relationships-166")
        issue = payload["data"]["repository"]["issue"]
        issue["relatesTo"]["nodes"][1] = None  # the node GitHub nulls out
        issue["issueDependenciesSummary"]["totalBlocking"] += 1  # a target the list does not return at all
        payload["errors"] = [{"type": "FORBIDDEN", "path": ["repository", "issue", "relatesTo", "nodes", 1]}]
        items = reader_for(payload)[0].read("issue-relationships", REPO, number=166)["items"]
        hidden = dict(UNREADABLE)
        self.assertEqual(hidden, items["relates_to"][1])
        self.assertEqual(3, sum(target["readable"] for target in items["relates_to"]))
        self.assertEqual([{"ref": "folotp/pa-agent-kit#268", "state": "OPEN", "readable": True}, hidden], items["blocking"])
        self.assertEqual("folotp/pa-agent-kit#177", items["sub_issues"][0]["ref"])

    def test_a_hidden_parent_is_unreadable_not_absent(self):
        payload = recorded("relationships-233")
        payload["data"]["repository"]["issue"]["parent"] = None  # the node GitHub nulls out
        payload["errors"] = [{"type": "FORBIDDEN", "path": ["repository", "issue", "parent"]}]
        items = reader_for(payload)[0].read("issue-relationships", REPO, number=233)["items"]
        self.assertEqual(UNREADABLE, items["parent"])
        self.assertEqual("folotp/pa-agent-kit#231", items["blocked_by"][0]["ref"])

    def test_a_target_the_total_counts_but_the_list_omits_is_unreadable(self):
        payload = recorded("relationships-233")
        payload["data"]["repository"]["issue"]["issueDependenciesSummary"]["totalBlockedBy"] = 3
        items = reader_for(payload)[0].read("issue-relationships", REPO, number=233)["items"]
        self.assertEqual([True, False, False], [target["readable"] for target in items["blocked_by"]])

    def test_a_long_list_is_marked_truncated_rather_than_padded_with_unreadable_entries(self):
        payload = recorded("relationships-166")
        issue = payload["data"]["repository"]["issue"]
        issue["subIssues"]["pageInfo"]["hasNextPage"] = True
        issue["subIssuesSummary"]["total"] += 40
        items = reader_for(payload)[0].read("issue-relationships", REPO, number=166)["items"]
        self.assertEqual(["sub_issues"], items["truncated"])
        self.assertTrue(all(target["readable"] for target in items["sub_issues"]))

    def test_any_other_graphql_error_is_still_a_refusal(self):
        payload = recorded("relationships-233")
        payload["errors"] = [{"type": "RATE_LIMITED"}]
        with self.assertRaisesRegex(Refusal, "refused the GraphQL read"):
            reader_for(payload)[0].read("issue-relationships", REPO, number=233)
        payload["errors"] = [{"type": "NOT_FOUND"}]
        del payload["data"]
        with self.assertRaisesRegex(Refusal, "refused the GraphQL read"):
            reader_for(payload)[0].read("issue-relationships", REPO, number=233)

    def test_a_partial_error_is_still_a_refusal_for_the_other_reads(self):
        payload = recorded("statuses-233")
        payload["errors"] = [{"type": "NOT_FOUND"}]
        with self.assertRaises(Refusal):
            reader_for(payload)[0].read("planning-statuses", REPO, number=233)


class TimelineTest(unittest.TestCase):
    def test_events_carry_actor_time_and_the_value_a_field_event_set(self):
        result, fixture = read_one("issue-timeline", "timeline-166", number=166)
        events = {}
        for event in result["items"]:
            events.setdefault(event["__typename"], event)
        self.assertEqual("folotp", events["IssueFieldChangedEvent"]["actor"]["login"])
        self.assertEqual("2026-12-06T15:22:15Z", events["IssueFieldChangedEvent"]["createdAt"])
        changed = events["IssueFieldChangedEvent"]
        self.assertEqual(("Priority", "Urgent", "Medium"),
                         (changed["issueField"]["name"], changed["previousValue"], changed["newValue"]))
        self.assertEqual("Urgent", events["IssueFieldAddedEvent"]["value"])
        self.assertEqual("COMPLETED", events["ClosedEvent"]["stateReason"])
        self.assertIn("ReopenedEvent", events)
        self.assertIn("CrossReferencedEvent", events)
        self.assertIn("LabeledEvent", events)

    def test_the_query_asks_for_every_kind_the_backtest_measures(self):
        query = GRAPHQL["issue-timeline"][0]
        for kind in ("LABELED_EVENT", "ISSUE_TYPE_ADDED_EVENT", "ISSUE_FIELD_ADDED_EVENT", "ISSUE_FIELD_REMOVED_EVENT",
                     "ASSIGNED_EVENT", "UNASSIGNED_EVENT", "CLOSED_EVENT", "REOPENED_EVENT", "CROSS_REFERENCED_EVENT"):
            self.assertIn(kind, query)

    def test_a_hidden_cross_reference_source_keeps_the_event_and_the_other_events(self):
        payload = recorded("timeline-166")
        nodes = payload["data"]["repository"]["issue"]["timelineItems"]["nodes"]
        index = next(i for i, event in enumerate(nodes) if event["__typename"] == "CrossReferencedEvent")
        nodes[index]["source"] = None  # a source in a repository the App cannot read
        payload["errors"] = [{"type": "NOT_FOUND",
                              "path": ["repository", "issue", "timelineItems", "nodes", index, "source"]}]
        result = reader_for(payload)[0].read("issue-timeline", REPO, number=166)
        events = result["items"]
        newest_first = len(nodes) - 1 - index  # the reader returns the page newest first
        self.assertEqual(UNREADABLE, events[newest_first]["source"])
        self.assertEqual("CrossReferencedEvent", events[newest_first]["__typename"])
        self.assertEqual(len(nodes), len(events))

    def test_an_apps_bot_keeps_its_rest_spelling_in_actor_and_assignee(self):
        """#290: GraphQL names an App's bot `folotp-claude`; REST and the configuration say `folotp-claude[bot]`."""
        query = GRAPHQL["issue-timeline"][0]
        self.assertIn("actor { __typename login }", query)
        self.assertIn("assignee { __typename", query)
        payload = recorded("timeline-166")
        nodes = payload["data"]["repository"]["issue"]["timelineItems"]["nodes"]
        for event in nodes:  # the recording predates `__typename` on actors: tag the App's bot as GraphQL now does
            account = event["actor"]
            account["__typename"] = "Bot" if account["login"] == "folotp-claude" else "User"
        nodes[0]["assignee"] = {"__typename": "Bot", "login": "folotp-claude[bot]"}  # never doubled
        nodes[1]["assignee"] = {"__typename": "User", "login": "folotp"}
        events = reader_for(payload)[0].read("issue-timeline", REPO, number=166)["items"]
        bots = {event["actor"]["login"] for event in events if event["actor"]["__typename"] == "Bot"}
        people = {event["actor"]["login"] for event in events if event["actor"]["__typename"] == "User"}
        self.assertEqual({"folotp-claude[bot]"}, bots)
        self.assertEqual({"folotp"}, people)
        assignees = [event["assignee"]["login"] for event in events if "assignee" in event]
        self.assertCountEqual(["folotp-claude[bot]", "folotp"], assignees)

    def test_events_come_newest_first_from_the_end_of_the_timeline(self):
        """#277: a long timeline is read from its end, so a page limit cuts the oldest events, never the newest."""
        query = GRAPHQL["issue-timeline"][0]
        self.assertIn("timelineItems(last:50,before:$before,", query)
        self.assertIn("hasPreviousPage startCursor", query)
        self.assertNotIn("first:50,after:$after,itemTypes", query)
        result, fixture = read_one("issue-timeline", "timeline-166", number=166)
        times = [event["createdAt"] for event in result["items"]]
        self.assertEqual(sorted(times, reverse=True), times)
        self.assertEqual("2026-12-12T17:19:54Z", times[0])
        self.assertIsNone(fixture.requests[0][4]["variables"]["before"])

    def test_paging_follows_the_cursor_to_older_events(self):
        payload = recorded("timeline-166")
        page = payload["data"]["repository"]["issue"]["timelineItems"]
        page["pageInfo"] = {"hasPreviousPage": True, "startCursor": "CURSOR-OLDER"}
        reader, fixture = reader_for(payload, recorded("timeline-166"))
        first = reader.read("issue-timeline", REPO, number=166)
        self.assertEqual("CURSOR-OLDER", first["next"])
        second = reader.read("issue-timeline", REPO, number=166, cursor=first["next"])
        self.assertIsNone(second["next"])
        self.assertEqual("CURSOR-OLDER", fixture.requests[1][4]["variables"]["before"])
        self.assertNotIn("after", fixture.requests[1][4]["variables"])

    def test_an_empty_timeline_has_no_next_page(self):
        payload = recorded("timeline-166")
        payload["data"]["repository"]["issue"]["timelineItems"] = {
            "nodes": [], "pageInfo": {"hasPreviousPage": False, "startCursor": None}}
        self.assertEqual({"items": [], "next": None}, reader_for(payload)[0].read("issue-timeline", REPO, number=166))


class DevelopmentTest(unittest.TestCase):
    def test_an_issue_lists_linked_branches_and_the_pull_requests_that_close_it(self):
        payload = recorded("development-issue-233")
        issue = payload["data"]["repository"]["issueOrPullRequest"]
        issue["linkedBranches"]["nodes"] = [{"ref": {"name": "feat/triage-reader", "target": {"oid": "abc123", "committedDate": "2026-12-10T08:00:00Z"}}}]
        issue["closedByPullRequestsReferences"]["nodes"] = [
            {"number": 280, "state": "OPEN", "repository": {"nameWithOwner": REPO}, "merged": False,
             "isDraft": True, "headRefName": "feat/triage-reader"}]
        item = reader_for(payload)[0].read("issue-development", REPO, number=233)["items"]
        self.assertEqual("Issue", item["kind"])
        self.assertEqual([{"name": "feat/triage-reader", "oid": "abc123", "committed_at": "2026-12-10T08:00:00Z"}],
                         item["linked_branches"])
        self.assertEqual({"ref": "folotp/pa-agent-kit#280", "state": "OPEN", "readable": True, "merged": False,
                          "draft": True, "head": "feat/triage-reader"}, item["pull_requests"][0])

    def test_an_issue_without_a_branch_has_an_empty_claim(self):
        item = read_one("issue-development", "development-issue-233", number=233)[0]["items"]
        self.assertEqual(([], []), (item["linked_branches"], item["pull_requests"]))

    def test_a_pull_request_lists_the_issues_it_closes(self):
        item = read_one("issue-development", "development-pull-250", number=250)[0]["items"]
        self.assertEqual(("PullRequest", True, "feat/triage-s1-1"), (item["kind"], item["merged"], item["head"]))
        self.assertEqual(["folotp/pa-agent-kit#231"], refs(item["closing_issues"]))

    def test_a_hidden_closing_issue_is_not_dropped(self):
        payload = recorded("development-pull-250")
        payload["data"]["repository"]["issueOrPullRequest"]["closingIssuesReferences"]["nodes"].append(None)
        payload["errors"] = [{"type": "NOT_FOUND"}]
        item = reader_for(payload)[0].read("issue-development", REPO, number=250)["items"]
        self.assertEqual([True, False], [target["readable"] for target in item["closing_issues"]])


class FieldsAndStatusesTest(unittest.TestCase):
    def test_definitions_of_a_repository_come_with_their_options(self):
        payload = recorded("fields-166")
        del payload["data"]["repository"]["issue"]
        reader, fixture = reader_for(payload)
        result = reader.read("issue-fields", REPO)
        self.assertIsNone(result["items"]["values"])
        priority = result["items"]["definitions"][0]
        self.assertEqual("Priority", priority["name"])
        self.assertEqual(["Urgent", "High", "Medium", "Low"], [option["name"] for option in priority["options"]])
        self.assertNotIn("number", fixture.requests[0][4]["variables"])

    def test_one_issue_adds_its_values(self):
        result, fixture = read_one("issue-fields", "fields-166", number=166)
        self.assertEqual([{"field": "Priority", "type": "IssueFieldSingleSelectValue", "value": "Medium"}],
                         result["items"]["values"])
        self.assertEqual(166, fixture.requests[0][4]["variables"]["number"])
        self.assertFalse(result["items"]["truncated"])

    def test_value_of_every_field_type(self):
        values = [{"__typename": "IssueFieldTextValue", "field": {"name": "Note"}, "text": "x"},
                  {"__typename": "IssueFieldNumberValue", "field": {"name": "Points"}, "number": 3},
                  {"__typename": "IssueFieldDateValue", "field": {"name": "Due"}, "date": "2026-12-31"},
                  {"__typename": "IssueFieldMultiSelectValue", "field": {"name": "Areas"},
                   "options": [{"name": "A"}, {"name": "B"}]}]
        payload = recorded("fields-166")
        payload["data"]["repository"]["issue"]["issueFieldValues"]["nodes"] = values
        shaped = reader_for(payload)[0].read("issue-fields", REPO, number=166)["items"]["values"]
        self.assertEqual(["x", 3, "2026-12-31", ["A", "B"]], [value["value"] for value in shaped])

    def test_statuses_give_definitions_and_the_issue_value(self):
        result, _ = read_one("planning-statuses", "statuses-233", number=233)
        names = [status["name"] for status in result["items"]["definitions"]]
        self.assertEqual(["Backlog", "Todo"], names[:2])
        self.assertEqual("Backlog", result["items"]["status"]["name"])
        self.assertEqual("backlog", result["items"]["status"]["category"]["key"])

    def test_statuses_without_an_issue_have_no_value(self):
        payload = recorded("statuses-233")
        del payload["data"]["repository"]["issue"]
        result = reader_for(payload)[0].read("planning-statuses", REPO)
        self.assertNotIn("status", result["items"])


class RepoVariableTest(unittest.TestCase):
    VARIABLE = {"name": "TRIAGE_AUTONOMY", "value": "low", "created_at": "2026-12-12T00:00:00Z"}

    def test_one_variable_comes_back_with_its_value(self):
        reader, fixture = reader_for(self.VARIABLE)
        result = reader.read("repo-variable", REPO, name="TRIAGE_AUTONOMY")
        self.assertEqual(self.VARIABLE, result["items"])
        self.assertIn("/repos/folotp/pa-agent-kit/actions/variables/TRIAGE_AUTONOMY", fixture.requests[0][3])

    def test_the_anonymous_try_is_refused_with_401_and_the_app_token_reads_it(self):
        reader, fixture = reader_for(Response(401, {"message": "Requires authentication"}), self.VARIABLE)
        self.assertEqual("low", reader.read("repo-variable", REPO, name="TRIAGE_AUTONOMY")["items"]["value"])
        self.assertEqual(2, len(fixture.requests))

    def test_a_variable_that_is_not_set_is_told_apart_from_one_the_reader_cannot_read(self):
        gone = lambda: Response(404, {"message": "Not Found"})  # noqa: E731  anonymous try, then the App token
        reader, _ = reader_for(gone(), gone(), gone(), {"variables": [], "total_count": 0})
        self.assertEqual({"name": "TRIAGE_AUTONOMY", "value": None, "set": False},
                         reader.read("repo-variable", REPO, name="TRIAGE_AUTONOMY")["items"])
        no = lambda: Response(403, {"message": "Resource not accessible by integration"})  # noqa: E731
        with self.assertRaises(Refusal):
            reader_for(gone(), gone(), no(), no())[0].read("repo-variable", REPO, name="TRIAGE_AUTONOMY")

    def test_the_name_is_validated_and_required(self):
        reader, _ = reader_for(self.VARIABLE)
        for bad in ("../x", "a b", "", "9X", "A" * 101, 5):
            with self.assertRaises(Refusal):
                reader.read("repo-variable", REPO, name=bad)
        with self.assertRaisesRegex(Refusal, "Missing read argument: name"):
            reader.read("repo-variable", REPO)


class UserAndTokenTest(unittest.TestCase):
    def test_the_user_operation_reads_one_profile_outside_the_repository_and_checks_the_login(self):
        reader, fixture = reader_for({"login": "a[bot]", "id": 3, "type": "Bot"})
        self.assertEqual(3, reader.read("user", REPO, login="a[bot]")["items"]["id"])
        self.assertTrue(fixture.requests[0][3].startswith("/users/a%5Bbot%5D"), fixture.requests[0][3])
        for login in ("a/b", "../x", "a b", "", "a" * 40, "-a", "a--b", None):
            with self.assertRaises(Refusal, msg=login):
                reader.read("user", REPO, login=login)
        self.assertEqual(1, len(fixture.requests))

    def test_token_first_sends_the_token_with_the_first_rest_request(self):
        fixture = WebFixture()
        fixture.responses = [Response(200, {"full_name": REPO})]
        reader = Reader(GitHub(fixture.connect), lambda owner: "fixture-reader-only", token_first=True)
        reader.read("repository", REPO)
        self.assertEqual(1, len(fixture.requests))
        self.assertIn("fixture-reader-only", json.dumps(fixture.requests[0], default=str))
        self.assertEqual(149, reader.budget.reads)


class EditorsTest(unittest.TestCase):
    """Who last edited an issue body or a comment (#272): REST carries no editor, GraphQL does."""

    EDITOR = {"__typename": "User", "login": "helper", "databaseId": 7}

    def payload(self, **issue):
        return {"data": {"repository": {"id": "R", "nameWithOwner": REPO, "isPrivate": False,
                                        "hasDiscussionsEnabled": False, "issue": issue}}}

    def test_the_issue_body_returns_its_last_edit_and_editor(self):
        issue = {"number": 272, "lastEditedAt": "2026-12-13T10:00:00Z", "editor": self.EDITOR}
        reader, fixture = reader_for(self.payload(**issue))
        self.assertEqual({"items": issue, "next": None}, reader.read("issue-editor", REPO, number=272))
        self.assertEqual(272, fixture.requests[0][4]["variables"]["number"])

    def test_an_unedited_body_has_no_editor(self):
        issue = {"number": 272, "lastEditedAt": None, "editor": None}
        reader, _ = reader_for(self.payload(**issue))
        self.assertEqual(issue, reader.read("issue-editor", REPO, number=272)["items"])

    def test_comment_editors_page_forward_100_at_a_time(self):
        nodes = [{"databaseId": 5, "lastEditedAt": "2026-12-13T10:00:00Z", "editor": self.EDITOR}]
        page = {"nodes": nodes, "pageInfo": {"hasNextPage": True, "endCursor": "NEXT"}}
        reader, fixture = reader_for(self.payload(comments=page), self.payload(
            comments={"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}))
        first = reader.read("issue-comment-editors", REPO, number=272)
        self.assertEqual({"items": nodes, "next": "NEXT"}, first)
        self.assertIn("comments(first:100,after:$after)", GRAPHQL["issue-comment-editors"][0])
        second = reader.read("issue-comment-editors", REPO, number=272, cursor="NEXT")
        self.assertEqual({"items": [], "next": None}, second)
        self.assertEqual("NEXT", fixture.requests[1][4]["variables"]["after"])

    def test_the_arguments_and_the_queries(self):
        self.assertEqual({"number"}, accepted_keys("issue-editor"))
        self.assertEqual({"cursor", "number"}, accepted_keys("issue-comment-editors"))
        for operation in ("issue-editor", "issue-comment-editors"):
            self.assertIn("number", required_keys(operation))
            self.assertNotIn("mutation", GRAPHQL[operation][0])
            self.assertIn("databaseId", GRAPHQL[operation][0])  # trust is decided on the numeric ID


class ArgumentsTest(unittest.TestCase):
    def test_which_operations_need_a_number(self):
        for operation in ("issue-timeline", "issue-relationships", "issue-development"):
            self.assertIn("number", required_keys(operation), operation)
        for operation in GRAPHQL_OF_ISSUE:
            self.assertIn("number", accepted_keys(operation))
            self.assertNotIn("number", required_keys(operation))
        self.assertEqual({"page"}, accepted_keys("labels"))
        self.assertEqual({"cursor", "number"}, accepted_keys("issue-timeline"))

    def test_a_missing_or_unexpected_argument_is_refused_before_any_request(self):
        reader, fixture = reader_for()
        for operation, options in (("issue-relationships", {}), ("issue-timeline", {"number": 1, "page": 2}),
                                   ("labels", {"number": 1}), ("issue-fields", {"cursor": "x"})):
            with self.assertRaises(Refusal, msg=operation):
                reader.read(operation, REPO, **options)
        self.assertEqual([], fixture.requests)

    def test_the_usage_text_lists_every_operation_with_its_arguments(self):
        text = CLI.usage()
        for operation in OPERATIONS:
            self.assertIn(f"  {operation}", text)
        self.assertIn("  issue-relationships number", text.splitlines())
        self.assertIn("  issue-fields [number]", text)
        self.assertIn("150 reads, 10 of them searches", text)
        self.assertNotIn(" \n", text)
        with self.assertRaisesRegex(Refusal, "Usage: github-read BOT JSON-REQUEST"):
            CLI.main(["claude"])
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(0, CLI.main(["--help"]))
        self.assertEqual(text + "\n", out.getvalue())

    def test_triage_adds_only_the_operations_the_record_names(self):
        added = {"labels", "issue-timeline", "issue-relationships", "issue-development", "issue-fields",
                 "planning-statuses", "repo-variable"}
        self.assertLessEqual(added, set(OPERATIONS))
        for refused in ("pr-readiness", "collaborator-permission", "issue-suggestions", "repo-settings"):
            self.assertNotIn(refused, OPERATIONS)

    def test_every_new_query_only_reads(self):
        for operation in ("issue-timeline", "issue-relationships", "issue-development", "issue-fields",
                          "planning-statuses"):
            for query in (GRAPHQL[operation][0], GRAPHQL_OF_ISSUE.get(operation, "")):
                self.assertTrue(query == "" or query.startswith("query("), operation)
                self.assertNotIn("mutation", query)


class BudgetTest(unittest.TestCase):
    def test_the_limits_of_the_run_are_the_adr_engineering_limits(self):
        budget = Budget()
        self.assertEqual((150, 10), (READS_PER_RUN, SEARCHES_PER_RUN))
        self.assertEqual((READS_PER_RUN, SEARCHES_PER_RUN), (budget.reads, budget.searches))

    def test_a_read_past_the_budget_is_refused_without_a_request(self):
        reader, fixture = reader_for(recorded("labels"), recorded("labels"), budget=Budget(reads=2))
        reader.read("labels", REPO)
        reader.read("labels", REPO, page=2)
        with self.assertRaisesRegex(Refusal, "read budget .* spent"):
            reader.read("labels", REPO, page=3)
        self.assertEqual(2, len(fixture.requests))

    def test_graphql_reads_spend_the_same_budget(self):
        reader, fixture = reader_for(recorded("statuses-233"), budget=Budget(reads=1))
        reader.read("planning-statuses", REPO)
        with self.assertRaises(Refusal):
            reader.read("planning-statuses", REPO)
        self.assertEqual(1, len(fixture.requests))

    def test_the_retry_with_the_app_token_is_a_second_read(self):
        reader, _ = reader_for(Response(404, {}), recorded("labels"), budget=Budget(reads=2))
        reader.read("labels", REPO)
        self.assertEqual(0, reader.budget.reads)

    def test_searches_have_their_own_smaller_limit(self):
        found = {"total_count": 0, "items": []}
        reader, fixture = reader_for(found, found, budget=Budget(reads=10, searches=2))
        for _ in range(2):
            reader.read("search-issues", REPO, text="is:open")
        with self.assertRaises(Refusal):
            reader.read("search-issues", REPO, text="is:open")
        self.assertEqual(2, len(fixture.requests))
        self.assertEqual(8, reader.budget.reads)  # a refused read spends nothing


if __name__ == "__main__":
    unittest.main()
