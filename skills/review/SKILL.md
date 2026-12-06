---
name: review
description: Use when asked to review code, a diff, or a pull request, and after verify on critical paths. Finds correctness, security, and slop defects with concrete evidence. Not for running the checks themselves (use verify).
metadata:
  triggers: "review, code review, pull request, pr review, look over"
---

# review

Run `sekure step review`.

**Scope:** the diff (`git diff <base>...HEAD`) plus the code it calls.

Check in this order:
1. **Correctness.** Wrong logic, unhandled edges (empty, null, huge, concurrent, unicode), broken contracts, and mutation of inputs.
2. **Security.** Input validated at boundaries, authorization on every entry point and object, no secrets, parameterized queries, safe deserialization. New packages must exist and be established.
3. **Slop.** Swallowed or broad exceptions, unused code, narrating comments, reinvented helpers, needless abstraction, and defensive checks for impossible states.
4. **Tests.** Do they assert the claimed behavior, or just run the code?

**Reporting:**
- Write each finding as `file:line`, then a concrete failure scenario, then the fix.
- Rank findings by severity.
- Skip nits a formatter would catch.
- When there's nothing to report, say "no findings". Don't invent issues.

If the diff touches a critical path, or the profile sets `review.model = opus`, run the review in a subagent on `opus`.

Next: if everything is clean, run `sekure step idle` and report to the user.
