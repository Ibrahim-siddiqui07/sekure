---
name: build
description: Use when asked to build, implement, or add a feature or new behavior. Runs understand, plan, test-first, implement. Not for fixing broken behavior (use debug) or behavior-preserving cleanup (use slop).
metadata:
  triggers: "build, implement, add a feature, new feature, add support"
---

# build

Run `sekure step build`.

1. **Understand.** Restate the goal in one sentence. If two readings are plausible, ask one question. Search for existing helpers and patterns (`rg`) before writing anything, and reuse them.
2. **Check critical paths.** If a file you will touch matches a critical path from the session context, run design choices through the `panel` skill first. The change also gets the `security` skill before review.
3. **Plan.** List the files to change and the smallest change set. If the change spans more than about 5 files or adds a dependency, write the plan down and confirm it before starting.
4. **Test first.** Write a failing test for the behavior. Run it and see it fail for the right reason. Method: [references/test-driven-development.md](references/test-driven-development.md). Mocks: [references/testing-anti-patterns.md](references/testing-anti-patterns.md).
5. **Implement** the minimum that makes the test pass. Match the surrounding style. No speculative options or extra abstractions.
6. **Run** the full relevant test suite.

Sub-tasks that share no files can run in parallel subagents, each in its own git worktree.

Next: use the `verify` skill.
