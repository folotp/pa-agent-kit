"""Replay the one-time conversion, including read-back ordering and retry boundaries."""
import tempfile
import unittest
from pathlib import Path

from triage_github import CONFIG, DEFINITIONS, PRIORITY_FIELD, REPO, ROOT, Sim
from triage_ids import covers
from github_http import Refusal
from issue_triage import client, evidence, facts, migrate, projection


LABELS = {"types": {"devex": "Task", "infra": "Task", "chore": "Task", "automation": "Feature",
                    "integration": "Feature", "feature": "Feature", "bug": "Bug"},
          "priority": {"priority:P1": "High", "priority:P2": "Medium", "priority:P3": "Low"},
          "decision_label": "needs-adr", "upstream_label": "blocked-upstream"}


class MigrationReplay(Sim):
    def read(self, operation, repo, **options):
        if operation == "issue-fields":
            result = super().read(operation, repo, **options)
            result["items"]["definitions"] = [PRIORITY_FIELD]
            return result
        if operation == "issue-types":
            return dict(items=[dict(name=name, is_enabled=True) for name in ("Bug", "Feature", "Task")], next=None)
        if repo != REPO and operation == "issue":
            return dict(items=self.foreign[f'{repo}#{options["number"]}']["issue"], next=None)
        if operation == "issues":
            return dict(items=[self.read("issue", REPO, number=n)["items"] for n in self.issues], next=None)
        return super().read(operation, repo, **options)

    def request(self, path, *, token, data=None, expected=200, method=None, **kwargs):
        if method == "DELETE" and "/labels/" in path:
            from urllib.parse import unquote
            prefix, label = path.rsplit("/labels/", 1)
            issue = self.issues[int(prefix.rsplit("/", 1)[1])]
            issue["labels"].remove(unquote(label))
            self.log.append(("removed-label", unquote(label)))
            return [], {}
        return super().request(path, token=token, data=data, expected=expected, method=method, **kwargs)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.sim = MigrationReplay()
        self.run = migrate.Batch(self.sim, self.writer, REPO, CONFIG, LABELS, actor=self.sim.write_actor["login"])

    def writer(self, number):
        return migrate.MigrationClient("fixture", REPO, REPO.split("/")[0], client.Scope(REPO, number), api=self.sim)

    @covers("AT-CL-06")
    def test_conflict_keeps_both_values_and_all_labels(self):
        issue = self.sim.issue(1, type_name="Feature")
        issue.update(priority="Medium", labels=["bug", "priority:P3"])
        result = self.run.apply([1])
        self.assertIn("Priority", result[0]["conflicts"][0])
        self.assertIn("type", result[0]["conflicts"][1])
        self.assertEqual(("Medium", ["bug", "priority:P3"]), (issue["priority"], issue["labels"]))

    @covers("AT-BA-13", "AT-CL-07")
    def test_batch_maps_each_legacy_value_and_prepares_replacement_forms(self):
        expected = []
        for count, (label, kind) in enumerate(LABELS["types"].items(), 1):
            issue = self.sim.issue(count, type_name=None)
            priority = list(LABELS["priority"])[(count - 1) % 3]
            issue["labels"] = [label, priority, "keep"]
            expected.append((kind, LABELS["priority"][priority]))
        items = self.run.apply(range(1, 6)) + self.run.apply(range(6, len(expected) + 1))
        for item, (kind, priority) in zip(items, expected):
            issue = self.sim.issues[item["issue"]]
            self.assertEqual((kind, priority, "Backlog", ["keep"]),
                             (issue["type"]["name"], issue["priority"], issue["status"], issue["labels"]))
            self.assertTrue(item["scope_pending"])
            self.assertTrue(any("scope pending" in comment["body"] for comment in issue["comments"]))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "ISSUE_TEMPLATE"
            migrate.prepare_forms(ROOT / "harness" / "templates", output)
            self.assertEqual({"bug.yml", "incident.yml", "feature.yml", "task.yml", "config.yml"},
                             {file.name for file in output.iterdir()})

    @covers("AT-CL-07")
    def test_migrated_scope_waits_for_scheduling(self):
        issue = self.sim.issue(1, type_name=None)
        issue["labels"] = ["bug"]
        self.run.apply([1])
        bundle = evidence.gather(self.sim, REPO, 1, CONFIG)
        self.assertEqual("scope-pending", projection.for_model(bundle, [], status="Backlog")["skip"])
        self.assertIsNone(projection.for_model(bundle, [], status="Todo")["skip"])
        self.assertTrue(facts.build(bundle, facts.gather(self.sim, REPO, 1, bundle, CONFIG), CONFIG).facts.triaged)
        issue["status"] = "Todo"
        self.assertFalse(facts.build(bundle, facts.gather(self.sim, REPO, 1, bundle, CONFIG), CONFIG).facts.triaged)

    def test_conflicting_unmapped_upstream_preserves_both_blocker_labels(self):
        issue = self.sim.issue(1)
        issue["labels"] = ["needs-adr", "blocked-upstream"]
        report, = self.run.apply([1])
        self.assertTrue(report["conflicts"])
        self.assertEqual(["needs-adr", "blocked-upstream"], issue["labels"])
        self.assertFalse(issue["blocked_by"])

    def test_stale_summary_prevents_migration_writes(self):
        issue = self.sim.issue(1, type_name=None)
        issue["labels"] = ["bug"]
        self.run.apply([1])
        issue["body"] = "A new revision"
        issue["labels"] = ["priority:P3"]
        with self.assertRaisesRegex(Refusal, "reconcile the existing triage summary"):
            self.run.apply([1])
        self.assertEqual(["priority:P3"], issue["labels"])
        self.assertIsNone(issue["priority"])
        self.assertEqual(1, len(issue["comments"]))

    def test_changed_read_back_keeps_the_labels_for_retry(self):
        issue = self.sim.issue(1, type_name=None)
        issue["labels"] = ["bug"]
        writer = self.writer(1)
        writer.set_type = lambda *_: None
        self.run.writer = lambda _number: writer
        with self.assertRaisesRegex(Refusal, "read-back"):
            self.run.apply([1])
        self.assertEqual(["bug"], issue["labels"])

    @covers("AT-BA-14")
    def test_decision_tracking_cross_repo_and_existing_links(self):
        from triage_github import OWNER
        for number in range(1, 5):
            self.sim.issue(number, author=OWNER)["labels"] = ["needs-adr" if number == 1 else "blocked-upstream"]
        self.sim.foreign["other/upstream#9"] = {"issue": dict(number=9, id=58, state="open")}
        dependency = f"{REPO}#1"
        self.sim.issues[4]["blocked_by"] = [dependency]
        self.run.blockers = {2: {"issue": "other/upstream#9"}, 3: {"tracking": "Track the upstream report"},
                             4: {"keep": True}}
        self.run.apply([1, 2, 3, 4])
        self.assertEqual("other/upstream#9", self.sim.issues[2]["blocked_by"][0])
        self.assertEqual([dependency], self.sim.issues[4]["blocked_by"])
        for number in (1, 3):
            ref, = self.sim.issues[number]["blocked_by"]
            self.assertTrue(ref.startswith(REPO + "#"))
        self.assertTrue(all(not self.sim.issues[n]["labels"] for n in range(1, 5)))
        count = len(self.sim.issues)
        self.run.apply([1, 2, 3, 4])
        self.assertEqual(count, len(self.sim.issues))
