# Choose a model and reasoning effort for Codex

Use this guide when choosing the settings for a Codex session or subagent you
launch. Start with the work it must do and the cost of a missed interaction.
Consider whether it mostly needs to execute a defined change, trace behavior
across a codebase, or explore and test several explanations. Confirm the exact
model ID and effort in the target launcher and session kind.

## Model families and trade-offs

| Family | Where it fits | Trade-offs to weigh |
|---|---|---|
| **Sol 6.2** (`gpt-6.2-sol`) | A broad candidate for implementation, terminal diagnosis, and work that combines editing with verification. | Independent measurements cover its effort range. Higher effort improved some scores, and the gains varied by workload. |
| **Sol 6.1** (`gpt-6.1-sol`) | Consider it when understanding existing behavior and connecting evidence across the codebase dominate the task. | In the recorded comparison, Max had a stronger Q&A score than Sol 6.2 Xhigh. Sol 6.2 Xhigh finished faster and scored higher on terminal tasks. Most Sol 6.1 effort levels lack measurements in that comparison. |
| **Terra 6.1** (`gpt-6.1-terra`) | Consider it for bounded execution with a clear expected result and cheap checks. | OpenAI positions it for speed. The measured Max configuration took longer per task than either Sol at Max in the recorded run. Evidence at lower efforts is sparse. |
| **Luna** (`gpt-6-luna`) | Consider it for small, repeatable work with an objective check and a low cost of rework. | Its measured Max run cost less per task and scored below Sol 6.2 Low on all three coding components. The comparison leaves its lower efforts unmeasured. |

## Reasoning effort

- **Low** can fit a constrained task with explicit inputs, a short path to a
  result, and tests that expose common mistakes.
- **Medium** gives room to inspect nearby callers, try an alternative, and
  verify a scoped change. More uncertain behavior can justify moving up.
- **High or Extra High** can help when several components interact, the
  agent must compare competing explanations, or a wrong assumption is
  expensive to unwind. Weigh the evidence for the dominant workload.
- **Max** is a candidate when the extra search is worth the cost and time.
  For Sol 6.2, the recorded Max run took longer than Xhigh, gained on
  repository work, tied on terminal work, and scored lower on Q&A.

Use the effort spelling accepted by the launcher. Extra High is `xhigh` in
the recorded configuration. The desktop may display `low` as Light.
When a launcher inherits a setting or exposes a narrower choice, use the
configuration it supports and disclose any material difference from the plan.

## Worked decisions

- **One known defect with a focused regression test.** Sol 6.2 Medium buys
  room to check callers and edge cases. Terra is reasonable to consider if the
  edit is mechanical and the test catches the likely failure. Sol becomes more
  attractive if the regression test passes while adjacent behavior still breaks.
- **Trace a failure across several tools and config layers.** Sol 6.2 Xhigh is
  a candidate if the work is mainly running and interpreting probes. Sol 6.1
  Max has a stronger case if synthesizing scattered codebase evidence is the
  main challenge and the longer run is acceptable.

These examples interpret the repository's 2026-12-22 evidence snapshot.
Model and client availability can change. The reported results apply to the
tested configuration and task suite.
[Model catalogue and sources](../model-selection-evidence.md#model-catalogue) ·
[Benchmark comparisons](../model-selection-evidence.md#cost-and-benchmark-evidence)
