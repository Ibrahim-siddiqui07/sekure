---
name: verify
description: Use when about to claim anything is done, fixed, or passing, or when asked "is it done?", "ship it", or "ready to merge". Runs the checks that prove it and reports exactly what passed. Not for reviewing a diff (use review).
metadata:
  triggers: "is it done, ship it, ready to merge, done yet, verify, double check"
---

# verify

Run `sekure step verify`.

Evidence before claims: "done" means a command you just ran proves it.

1. **Name the proof for each claim.** Tests, type check, lint, build, the reproduction command for a bug, or the `browser` skill for UI.
2. **Run every check now, fresh.** Read the output; don't trust the exit code alone.
3. **Report exactly** what you ran, what passed, what failed (with output), and what you could not check.
4. **Say so plainly** if anything failed or went unchecked. Never write "should work".

Details: [references/verification-before-completion.md](references/verification-before-completion.md).

Next: use the `review` skill. It is mandatory for critical paths.
