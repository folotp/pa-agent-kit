# 0011 — The judge sees every trusted comment, also those before the last summary

- **Status:** Accepted (takes effect when PA merges the pull request that adds it)
- **Date:** 2027-01-01
- **Deciders:** PA
- **Consulted:** Claude, author of this record and of the change for
  [#540](https://github.com/folotp/pa-agent-kit/issues/540)
- **Amends:** harness [ADR 0001](0001-issue-triage-and-state-machine.md), D16 §4:
  which comments the judgment projection holds, what is cut first, and the order
  in which references are inspected

## Context and problem statement

ADR 0001 gives the model the trusted comments "since the last summary". The
summary itself is not in the input. So when triage judges an issue again, what
was said before its first summary is gone: the model can ask what an older
comment settled, or follow a decision in the body that an older comment
replaced. #493 showed it: a comment replaced the decision in the body one day
before the first summary, and the next input no longer held that comment.

The judge is told that the newest comment wins over older text (#536). That
helps only when the comment is in the input.

## Decision drivers

- An answer that PA gave once is not asked again.
- The input keeps its 16 KB limit, and nothing that it holds today is lost to
  make room for older text.
- Comments are untrusted data. Who is trusted (D8) does not change.
- An event that brings no new content still costs no model run.

## Considered options

1. Add the earlier comments, in the space that the rest of the input leaves.
2. Add the earlier comments and keep the cutting order of ADR 0001 (the body
   first, then the oldest comments).
3. Put the content of triage's last summary in the input instead.

## Decision outcome

**Chosen option: 1.** Option 2 lets a long discussion push out the body. Option 3
carries only what the model wrote down, not what PA said.

1. **The projection holds every trusted comment, whatever its age.** Triage's
   summaries and spoofed markers stay out. So do comments by an outsider, or
   last edited by one (D8).
2. **Triage's own old questions are included.** They are trusted comments, and
   PA's reply often makes sense only next to its question.
3. **Earlier comments are cut first.** "Earlier" means up to the comment of the
   newest valid summary, or up to the point that a deferred or retried judgment
   recorded. They use only the space that the rest leaves, so the order is now:

   | Order | What is cut |
   |---|---|
   | 1 | Earlier comments, the oldest first |
   | 2 and later | As in ADR 0001: the body, the oldest of the other comments, the lowest-scoring candidates, the longest section, then issue context |

   The projection names this cut `earlier_comments`.
4. **No gap.** When an earlier comment does not fit, all older ones are left out
   too, even if they are small. An old decision must not show without the newer
   comment that may have replaced it.
5. **References are inspected in this order:** the title, the body, then the
   comments from the newest to the oldest. Earlier comments then never take one
   of the 12 references from newer text. The issues that only a dropped comment
   mentions leave with it. A referenced issue that was transferred or deleted has
   an unknown state, as a hidden one already had; before, it stopped the run.

The 16 KB limit, the trust rules, the prompt and the models do not change. The
projection keeps its version, because its layout is the same: the `input_hash`
of an issue without earlier comments does not change.

### Positive consequences

- A second judgment knows what the first one knew.
- A comment posted while triage was writing its first summary is no longer lost.

### Negative consequences and accepted trade-offs

- An issue judged before this change that has earlier comments gets one new
  judgment at its next event, within the daily limits. No job judges them in
  bulk.
- A second judgment can use more input tokens, up to the same 16 KB.
- When the rest of the input already fills 16 KB, no earlier comment is shown,
  as before. Naming the cut then takes about 20 bytes from the body.
- One very long comment can hide the older ones behind it (item 4).
- An edit to an earlier comment, also by a collaborator, now changes the input,
  so the issue can be judged again at its next event. This was already true of
  the comments after the summary.

## Links

- [#540](https://github.com/folotp/pa-agent-kit/issues/540), the finding
- [#536](https://github.com/folotp/pa-agent-kit/issues/536), when the judge asks
- [#522](https://github.com/folotp/pa-agent-kit/issues/522), the judgment that the daily cap defers
