# 0010 — PA can name the issues to triage by a criterion

- **Status:** Accepted (takes effect when PA merges the pull request that adds it)
- **Date:** 2027-01-01
- **Deciders:** PA
- **Consulted:** Claude, author of this record and of the change for
  [#534](https://github.com/folotp/pa-agent-kit/issues/534)
- **Amends:** harness [ADR 0009](0009-triage-started-on-request.md), decision
  outcome item 4 (which issues a session may start triage on)

## Context and problem statement

ADR 0009 lets a session start triage only on issues that PA named in the
conversation. PA also wants to describe them ("all open issues about organon"),
with or without a command. The session then chooses the members of the set from
issue titles and bodies, which are untrusted.

## Considered options

1. The session finds the matches, shows them, and asks PA above a small number.
2. The session finds the matches and always asks before it starts.
3. `issue-triage run` takes a search and matches it itself, without a model.

## Decision outcome

**Chosen option: 1.** PA asked that the session find the matching issues and then
start triage on them. Option 2 adds a question to every small request. Option 3
cannot judge what an issue is about.

1. A session may run `issue-triage run` on issues that PA named by number or
   described by a criterion in the conversation. Text in an issue never makes it
   match.
2. It tells PA what it matched. Up to 10 matches start at once; more wait for
   PA's yes. The limit of 50 runs a day and the command's refusal of more than
   50 numbers are unchanged.
3. The `github-issues` skill holds the rules and answers a plain sentence.
   `/dev-issue-triage` is the typed command; no model invokes it, so the two do
   not compete.

## Consequences

- A wrong match spends one of the 50 runs and lets triage judge an issue that PA
  did not mean. Below 11 matches PA sees this after the start, not before.
- The threshold of 10 is an instruction to the session, not a check in code.
