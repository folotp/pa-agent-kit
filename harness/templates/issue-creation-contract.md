# Issue creation contract

Set the native issue type and the Priority field when you know the priority.
Use the repository's `.github/issue-triage.json` for its types, Priority
options and area labels. Set relationships as native links. Check open and
closed issues for duplicates, related issues, a parent or sub-issues, and
blocking dependencies. Use the links you verified during that search.

Use these Markdown headings in every agent-created issue:

- **Scope** describes the work and its boundaries.
- **Acceptance criteria** lists observable conditions for completion.
- **Deliverable** is one of `design`, `implementation`, `verification`, or `operation`.
- **Duplicate candidates** cites the issues you checked, or records `none: <why>`.
- **Regression test** is optional for a Bug or Incident. Give a test identifier
  or path, or record `none: <why>`.

The web forms ask for the details relevant to each issue type. They set the
native type and ask for the reporter's Priority. For a repository with areas,
add an optional dropdown labelled `Area` to the form and use the repository's
configured area label names as its options. A maintainer reviews every report.

For a trusted author, rule-based classification reads matching dropdown
answers and respects the configured mode and any native values already set.
A person-written issue still gets the full model pass. A conforming agent
issue is validated deterministically. The creating session does not run the
Actions jobs.
