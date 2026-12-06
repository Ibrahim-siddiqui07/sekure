---
name: debug
description: Use when something is broken - an error, exception, crash, failing test, regression, or "it doesn't work". Finds the root cause before changing code. Not for new features (use build) or slowness (use perf).
metadata:
  triggers: "broken, error, failing, bug, crash, exception, not working, stack trace, regression"
---

# debug

Run `sekure step debug`.

1. **Reproduce.** Get the exact error and a command that reproduces it. If you can't reproduce it yet, gather evidence (logs, inputs, versions) before touching code.
2. **Read before guessing.** Read the full stack trace, the code at each frame, and recent changes (`git log -p -- <file>`).
3. **Form one hypothesis at a time.** Test it with the smallest experiment and write down what you ruled out.
4. **Fix the root cause, not the symptom.** Never swallow the error, add a broad except, or delete the failing assertion to "fix" it.
5. **Add a regression test** that fails without the fix.
6. **Escalate after 3 failed hypotheses.** Stop and ask the advisor, or hand your notes to a stronger model.

Full method: [references/systematic-debugging.md](references/systematic-debugging.md). Tracing deep call chains: [references/root-cause-tracing.md](references/root-cause-tracing.md). Flaky timing: [references/condition-based-waiting.md](references/condition-based-waiting.md). Hardening after the fix: [references/defense-in-depth.md](references/defense-in-depth.md).

Next: use the `verify` skill.
