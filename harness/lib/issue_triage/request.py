"""`issue-triage run`: start triage on the issues that PA names (ADR 0009).

It starts the repository's own Actions workflow and does nothing else: the run judges and writes as it does after an
issue event, through the same state machine. This command calls no model and writes to no issue.

The agent account sends the dispatch, so the run's model calls have their own daily limit (`agent_requests_per_day`)
and leave the limit of automated runs alone. Whether PA asked is for the session to know: GitHub shows only the
account.
"""

import argparse
import sys

from github_http import GitHub, Refusal, RequestFailed, repo_name

from . import client, config, evidence, workflow
from .actions import issue_number
from .limits import LIMITS


def run(api, reader, repo, numbers):
    """Start triage on each of `numbers`; `(the numbers started, {number: why it did not start})`.

    Every number is checked before the first start, so a wrong one starts nothing.
    """
    branch = reader.read("repository", repo)["items"]["default_branch"]
    for number in numbers:
        if reader.read("issue", repo, number=number)["items"].get("pull_request"):
            raise Refusal("#%d is a pull request, not an issue" % number)
    started, failed = [], {}
    for number in numbers:
        try:
            workflow.start(api, repo, branch, number)
            started.append(number)
        except RequestFailed as exc:
            failed[number] = exc
    return started, failed


def command(args):
    """Run the command line; the exit status."""
    limit = LIMITS["agent_requests_per_day"]
    parser = argparse.ArgumentParser(prog="issue-triage run", allow_abbrev=False)
    parser.add_argument("numbers", type=issue_number, nargs="+", metavar="number")
    parser.add_argument("--repo", metavar="OWNER/NAME", help="one of PA's repositories; default: the checkout's")
    options = parser.parse_args(args)
    numbers = list(dict.fromkeys(options.numbers))
    if len(numbers) > limit:
        parser.error("name at most %d issues: these runs can make no more model calls in a day" % limit)
    try:
        repo = repo_name(options.repo) if options.repo else evidence.checkout_repository()
        client.writing_account(repo)
        reader, repo = evidence.run_reader(repo)
        if config.load_remote(reader, repo) is None:
            raise Refusal("%s has no %s, so triage is not installed there" % (repo, config.CONFIG_PATH))
        started, failed = run(GitHub(), reader, repo, numbers)
    except (Refusal, config.ConfigError, evidence.EvidenceError) as exc:
        print("issue-triage: run stopped, nothing started: %s" % exc, file=sys.stderr)
        return 1
    if started:
        print("Triage started on %s. The result goes in each issue's summary. Runs: "
              "https://github.com/%s/actions/workflows/%s"
              % (", ".join("#%d" % number for number in started), repo, workflow.WORKFLOW))
    for number, why in failed.items():
        print("issue-triage: triage of #%d not started: %s" % (number, why), file=sys.stderr)
    return 1 if failed else 0
