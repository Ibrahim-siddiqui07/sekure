---
name: panel
description: Use when facing a high-stakes or hard-to-reverse decision (architecture, security design, new dependency, data migration), when asked for a second opinion or "4by1", or before agreeing with an unchecked claim. Runs four blind reviewers. Not for routine edits.
metadata:
  triggers: "4by1, second opinion, big decision, tradeoff, architecture decision, devils advocate"
---

# panel (4by1)

Run `sekure step panel`.

1. **Write a neutral brief.** State the decision, the options, the constraints, and the evidence (file paths, docs, numbers). Don't reveal which option you prefer.
2. **Dispatch the three seats.** In one message, start three subagents in parallel with the same brief: `panel-critic`, `panel-advocate` and `panel-independent`. They cannot see each other. If the Codex plugin is installed, run the independent seat through Codex so it has different blind spots.
3. **Dispatch the judge.** Send `panel-judge` the brief plus the three reports, labelled A, B and C in shuffled order and without role names.
4. **Act on the verdict.** If the judge's confidence is low, tell the user and ask.

Report: the verdict, the confidence, the strongest objection, and what would change the decision.

This costs about four agent runs. Use it for decisions, not edits.

Next: return to the skill that called the panel.
