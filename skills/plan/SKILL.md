---
name: plan
description: Use when starting something new or big enough to need a design first - a new project, feature set, or system change with open questions. Brainstorms one question at a time, then writes a spec and a step-by-step plan. Not for small changes (use build) or a single high-stakes choice (use panel).
metadata:
  triggers: "brainstorm, write a spec, write a plan, design doc, plan this out, help me design, nail it down"
---

# plan

Run `sekure step plan`.

1. **Explore first.** Read the relevant files, docs and recent commits. If the request is really several independent projects, say so and split it before going on.
2. **Ask one question at a time.** Prefer multiple choice (AskUserQuestion), and lead with your recommendation. Cover purpose, constraints and what counts as success.
3. **Propose 2-3 approaches** with their trade-offs, and recommend one. Don't re-offer choices the user has already made.
4. **Present the design in short sections.** Get approval after each one. Apply YAGNI ruthlessly.
5. **Write the spec** to `docs/specs/YYYY-MM-DD-<topic>-design.md`. Self-check it for placeholders, contradictions and ambiguity, then ask the user to review it.
6. **Write the plan** to `docs/plans/YYYY-MM-DD-<topic>.md`: bite-sized TDD steps with exact file paths, real code and exact commands. No "TBD".
7. **Run high-stakes design choices through `panel`.** Record decisions with the `vault` skill.

Full method: [references/brainstorming.md](references/brainstorming.md) and [references/writing-plans.md](references/writing-plans.md).

Next: use the `build` skill for each plan task (independent tasks can run in parallel subagents).
