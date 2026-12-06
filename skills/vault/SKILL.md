---
name: vault
description: Use when asked what the project knows, to record a decision or a gotcha, or to remember something about this codebase. Reads and writes the docs/brain vault. Not for personal notes outside the repo.
metadata:
  triggers: "what do we know, record decision, record a decision, gotcha, remember this, project notes"
---

# vault

The vault is `docs/brain/`. It is Obsidian-compatible and committed with the code.

**Reading:** open `docs/brain/index.md` first, then only the notes it points to.

**Writing:**
- **Decision:** `docs/brain/decisions/YYYY-MM-DD title.md` with the decision, why, the options considered, and when to revisit.
- **Gotcha:** `docs/brain/gotchas/<short-name>.md` with the symptom, the cause and the fix.
- Link each new note from `index.md` and use `[[wikilinks]]`.
- Search before creating a note. Update an existing note rather than adding a duplicate.
- Never store secrets, credentials or personal data.

**When the user corrects you** on something that will come up again, propose a gotcha note. Write it only after they agree.

Next: return to the previous step.
