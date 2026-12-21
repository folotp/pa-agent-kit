# Behavior the tests miss

Find behavior the diff adds or changes that no test would notice if it regressed.

## Look for

1. **Untested paths:** each new branch, option, error path, refusal and edge input (empty, missing, duplicate, very large, non-ASCII) with no test that reaches it.
2. **Assertions that cannot fail:** an assertion on a mock's own return value, a loop over an empty list, a `try` that passes when nothing is raised and never asserts a raise, a comparison against a value computed by the code under test, a test that skips silently. Check by mutation: reverse, remove or off-by-one each changed condition, constant or call; if no test turns red, it is a gap.
3. **Over-mocking:** the real decision (a refusal, a parse, a version rule) replaced by a stub, so the test proves only the wiring.
4. **Regression coverage:** a fixed bug without a test that fails on the old code; a protection (gate, guard, hook, refusal) without the test that established it.
5. **Contract text:** a document, message or index that a test quotes, changed without the test following; a quoted string no test reads.

## For each candidate

- Name the behavior and the file and test that should cover it. Anchor the finding at the changed code that lacks coverage; an assertion that cannot fail is anchored at that assertion.
- Show the regression that would pass: the one-line change that leaves the suite green.
- Keep it only if that regression would matter to a user or a protection. Do not ask for tests of trivial accessors or of third-party behavior.
- Suggest the test: its input, and the assertion that distinguishes right from wrong.
