"""The issue writer's GitHub client (ADR 0001, D2, D7, D9): one method per write endpoint, bounded by D9's scope.

Only `apply` holds one. Every method is one additive or removal call; nothing here replaces a set (no PUT,
no `labels` or `assignees` array on an issue update, no empty array), so a write never removes what a person
set. Three rules are enforced here, below every caller, so no planning bug can widen them:

- **Scope** (D9): a write may target only the run's issue, its existing steps, its parent (row 14), or the
  other end of an edge incident to the run's issue. Anything else raises `OutOfScope` before any request.
- **Assignees** (D3, D9): the only login ever assigned or unassigned is the repository owner's.
- **Identifiers** (D7): the numeric REST `id` and node IDs of an issue come from the writer's own read of that
  issue (`resolve`), never from a plan.

Every write is counted against `MAX_WRITES`; a run that reaches it stops with `WriteRefused`. Reads for
re-reading and read-back go through the run's `github_read.Reader`, so they spend the one read budget (D11).
"""

import os
import re

from github_http import PA, GitHub, Refusal, repo_name, require_agent_account

MAX_WRITES = 60  # one run's ceiling; a normal run makes a handful


class OutOfScope(Refusal):
    """A write outside D9's scope: withheld, never sent."""


class WriteRefused(Refusal):
    """A write the client will not send (the write ceiling)."""


WORKFLOW_LOGIN = "github-actions[bot]"


def writing_account(repo, environ=None):
    """The login that a run writes to `repo` as. Only the agent account writes, or the workflow's own token in Actions.

    The summaries and comments of a run are trusted by their author, so a run under PA's login would sign the
    machine's words as the owner's. GitHub does not let a workflow's token ask who it is.

    The agent account can post in any public repository, but only PA posts in one PA does not own, whatever
    triage configuration it carries. A workflow's token already reaches its own repository alone.
    """
    if (os.environ if environ is None else environ).get("GITHUB_ACTIONS") == "true":
        return WORKFLOW_LOGIN
    if repo.split("/")[0].casefold() != PA:
        raise Refusal("%s is not one of PA's repositories: only PA posts there. Prepare the post with the "
                      "dev-file-upstream skill" % repo)
    return require_agent_account("writes triage")


class Scope:
    """D9's write scope for one run: the run's issue, its existing steps, its parent, and incident edges.

    Numbers are issues of the run's repository. An edge write is checked apart (`Client._check`): one of its
    two ends must be the run's issue, and its write goes to a repository of the owner's only.
    """

    def __init__(self, repo, run, steps=(), parent=None):
        self.repo, self.run = repo, run
        self.members = {run, *steps} | ({parent} if parent else set())

    def allows(self, repo, number):
        return repo == self.repo and number in self.members


class Client:
    """Writes of one run, as the session's account. `owner` is the repository owner's login (PA)."""

    def __init__(self, repo, owner, scope, api=None):
        self.repo, self.owner = repo_name(repo), owner
        self.scope, self.api = scope, api or GitHub()
        self.sent = []  # (method, path) of every write sent, in order: the run's log

    # -- transport ---------------------------------------------------------------------------------------

    def _check(self, repo, number, edge_with=None):
        if repo.split("/")[0].casefold() != self.owner.casefold():
            raise OutOfScope("%s is not the owner's repository: only the owner posts there" % repo)
        if edge_with is not None:
            if edge_with != (self.scope.repo, self.scope.run) and (repo, number) != (self.scope.repo, self.scope.run):
                raise OutOfScope("an edge not incident to #%d" % self.scope.run)
            return
        if not self.scope.allows(repo, number):
            raise OutOfScope("%s#%d is outside the run's scope (D9)" % (repo, number))

    def _send(self, path, method=None, data=None, expected=200):
        if len(self.sent) >= MAX_WRITES:
            raise WriteRefused("the run reached its %d writes" % MAX_WRITES)
        self.sent.append((method or "POST", path))
        result, _ = self.api.request(path, data=data, method=method, expected=expected)
        return result

    def _graphql(self, mutation, variables):
        result = self._send("/graphql", data={"query": mutation, "variables": variables})
        if not isinstance(result, dict) or result.get("errors") or not isinstance(result.get("data"), dict):
            messages = [e.get("message", "") for e in (result or {}).get("errors") or [] if isinstance(e, dict)]
            raise Refusal("GitHub refused the mutation: %s" % ("; ".join(messages) or "no data"))
        return result["data"]

    def _issue_path(self, number, rest="", repo=None):
        return "/repos/%s/issues/%d%s" % (repo or self.repo, number, rest)

    # -- the issue -------------------------------------------------------------------------------------------

    def assign_owner(self, number):
        self._check(self.repo, number)
        return self._send(self._issue_path(number, "/assignees"), data={"assignees": [self.owner]}, expected=201)

    def unassign_owner(self, number):
        self._check(self.repo, number)
        return self._send(self._issue_path(number, "/assignees"), method="DELETE", data={"assignees": [self.owner]})

    def assign(self, number, login):
        """Refuses every login but PA's: the writer never assigns anyone else (D9)."""
        if (login or "").casefold() != self.owner.casefold():
            raise WriteRefused("the writer assigns only the owner, not %r" % login)
        return self.assign_owner(number)

    def set_status(self, number, issue_node, status_id, duplicate_node=None):
        self._check(self.repo, number)
        variables = {"issue": issue_node, "status": status_id}
        extra = ""
        if duplicate_node:
            variables["duplicate"], extra = duplicate_node, ", duplicateIssueId: $duplicate"
        mutation = ("mutation($issue: ID!, $status: ID!%s) { setIssueStatus(input: {issueId: $issue, statusId: $status%s})"
                    " { issue { number } } }" % (", $duplicate: ID" if duplicate_node else "", extra))
        return self._graphql(mutation, variables)

    def set_type(self, number, name):
        self._check(self.repo, number)
        return self._send(self._issue_path(number), method="PATCH", data={"type": name})

    def set_field(self, number, issue_node, field_id, option_id):
        """One single-select field, through `setIssueFieldValue` (D2: one field at a time, never PUT)."""
        self._check(self.repo, number)
        mutation = ("mutation($issue: ID!, $field: ID!, $option: ID!) { setIssueFieldValue(input: {issueId: $issue, "
                    "issueFields: [{fieldId: $field, singleSelectOptionId: $option}]}) { issue { number } } }")
        return self._graphql(mutation, {"issue": issue_node, "field": field_id, "option": option_id})

    def add_label(self, number, name):
        self._check(self.repo, number)
        return self._send(self._issue_path(number, "/labels"), data={"labels": [name]})

    def close(self, number, reason, duplicate_id=None):
        """Close as `completed` or `duplicate` (with the canonical issue's numeric id, D7)."""
        self._check(self.repo, number)
        data = {"state": "closed", "state_reason": reason}
        if reason == "duplicate":
            if type(duplicate_id) is not int:
                raise WriteRefused("a duplicate closure needs the canonical issue's numeric id")
            data["duplicate_issue_id"] = duplicate_id
        return self._send(self._issue_path(number), method="PATCH", data=data)

    def reopen(self, number):
        self._check(self.repo, number)
        return self._send(self._issue_path(number), method="PATCH", data={"state": "open"})

    # -- comments --------------------------------------------------------------------------------------------

    def comment(self, number, body):
        self._check(self.repo, number)
        return self._send(self._issue_path(number, "/comments"), data={"body": body}, expected=201)

    def edit_comment(self, number, comment_id, body):
        self._check(self.repo, number)
        return self._send("/repos/%s/issues/comments/%d" % (self.repo, comment_id), method="PATCH", data={"body": body})

    def pin_comment(self, number, comment_node):
        self._check(self.repo, number)
        mutation = "mutation($id: ID!) { pinIssueComment(input: {issueCommentId: $id}) { issueComment { id } } }"
        return self._graphql(mutation, {"id": comment_node})

    # -- edges (D7) ------------------------------------------------------------------------------------------

    def add_blocked_by(self, subject, blocking):
        """`subject` (repo, number) is blocked by `blocking` (repo, number, numeric id). One end is the run's issue."""
        self._check(subject[0], subject[1], edge_with=blocking[:2])
        return self._send(self._issue_path(subject[1], "/dependencies/blocked_by", subject[0]),
                          data={"issue_id": blocking[2]}, expected=201)

    def add_relates_to(self, subject, related):
        self._check(subject[0], subject[1], edge_with=related[:2])
        if subject[0] != related[0]:
            raise WriteRefused("a relates-to link stays within one repository (D7)")
        return self._send(self._issue_path(subject[1], "/relates_to", subject[0]),
                          data={"issue_id": related[2]}, expected=201)


class WorkClient(Client):
    """Explicit implementer writes. Reconciliation still gets only the D9 client."""

    def create_linked_branch(self, number, node, repository, oid, name):
        self._check(self.repo, number)
        mutation = (
            "mutation($issue:ID!,$repo:ID!,$oid:GitObjectID!,$name:String!) {"
            " createLinkedBranch(input:{issueId:$issue,repositoryId:$repo,oid:$oid,name:$name}) {"
            " linkedBranch { ref { name } } } }"
        )
        data = self._graphql(mutation, {"issue": node, "repo": repository, "oid": oid, "name": name})
        linked = (data.get("createLinkedBranch") or {}).get("linkedBranch") or {}
        # V27: losing the race is HTTP 200 with a null linkedBranch. Subsequent visibility of
        # that ref is evidence that *someone* won. It cannot turn this response into a win.
        if (linked.get("ref") or {}).get("name") != name:
            raise WriteRefused("linked branch claim failed; another claimant may hold the branch")

    def create_step(self, number, title, body, type_name):
        self._check(self.repo, number)
        return self._send("/repos/%s/issues" % self.repo, data={
            "title": title, "body": body, "type": type_name,
        }, expected=201)

    def add_step(self, parent, step_id):
        self._check(self.repo, parent)
        return self._send(self._issue_path(parent, "/sub_issues"), data={"sub_issue_id": step_id}, expected=201)

    def create_reservation_commit(self, number, tree, parent, message):
        """An unreferenced commit that records who reserved an operation; GitHub stamps its date (#317).

        It reuses the default branch's tree, so no file changes. It is only reachable from the reservation ref.
        """
        self._check(self.repo, number)
        created = self._send("/repos/%s/git/commits" % self.repo,
                             data={"message": message, "tree": tree, "parents": [parent]}, expected=201)
        sha = (created or {}).get("sha", "") if isinstance(created, dict) else ""
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise WriteRefused("GitHub did not return the reservation commit")
        return sha

    def reserve_operation(self, number, repository, oid, ref):
        """An existing reservation cannot win. Leave ownership visible if the creator is interrupted."""
        self._check(self.repo, number)
        mutation = ("mutation($repo:ID!,$ref:String!,$oid:GitObjectID!) {"
                    " createRef(input:{repositoryId:$repo,name:$ref,oid:$oid}) { ref { name } } }")
        data = self._graphql(mutation, {"repo": repository, "ref": ref, "oid": oid})
        name = ((data.get("createRef") or {}).get("ref") or {}).get("name")
        if name != ref.removeprefix("refs/heads/"):
            raise WriteRefused("the operation reservation could not be acquired")


class ActionClient(WorkClient):
    """The writes of one explicit issue action (`actions`)."""

    def create_issue(self, title, body, type_name):
        """A new issue of the run's repository, under the scope that the action was given."""
        return self.create_step(self.scope.run, title, body, type_name)

    def edit_text(self, number, changes):
        """Replace the title, the body or both. No other key is accepted: labels and assignees would be replaced whole."""
        self._check(self.repo, number)
        if not changes or changes.keys() - {"title", "body"}:
            raise WriteRefused("an edit changes only the title and the body")
        return self._send(self._issue_path(number), method="PATCH", data=dict(changes))
