---
name: ui
description: Use when asked to match a design or rebuild a section of a reference page in plain HTML/CSS. Captures the reference as numbers, writes a tokenised master, and loops a measured check plus a visual judge for at most 5 rounds. Not for testing a running app (use browser) or porting to a framework.
metadata:
  triggers: "match this design, rebuild this section, html master, design pipeline, match the reference, ui pipeline"
  requires: "agent-browser"
---

# ui

Run `sekure step ui`. Opt-in: `sekure skills enable ui` links it into one project.

## Clean-room (always)
- Never copy the reference's text, images, icons, logos, fonts, scripts or markup. Use the user's copy or neutral placeholders.
- You can read the reference's copy in its screenshots. Do not paraphrase it or mirror its labels or widget text; write unrelated copy or placeholders ("Feature title", "Label").
- Rebuild the kind of widget (slot picker, avatar row, code block, calendar, form, chart), never its content: no names, times, labels, code or copy from the screenshots, not even paraphrased. Avatars are initials or generated SVG shapes, never photos. Photo or video areas become a gradient or shapes.
- Never read the reference DOM (`browser snapshot`, `get html`, `read`). Only numbers cross: `sekure ui` captures boxes, colours, sizes and font names, and you look at screenshots.
- Screenshots live under `~/.sekure/ui/<run>/`. Never commit them or copy them into the repo.

## Loop
Full procedure, manifest format and judge checklist: [references/loop.md](references/loop.md).

1. `sekure ui roots <url>`: pick the section from the labelled map. Or use a selector the user gave you.
2. `sekure ui capture <url> --selector '<sel>' [--run <run>]`. Look at `1440.png` and `map-1440.png`.
3. `sekure ui tokens <run> --out <master dir>`: writes `tokens.css` and fetches a free look-alike font into the run (`--no-font` to skip).
4. Write `master.html` + `master.css` that use only `var(--…)` tokens. Mark the section root `data-ref="root"`. Give each region a `data-ref`, and map it to the reference's `e<N>` label in `manifest.json`.
5. `sekure ui check <master dir>/master.html --run <run>`: gates plus the structural match, then side-by-side images.
6. Judge: view `compare-<width>.png` for each width. List the taste issues separately from the score; the judge never changes the score.
7. Fix the worst findings first. Stop when check passes at every width, or after round 5.

## Report
For each round: the gate results, the score per width, and the judge notes. Then the final compare image paths and what is still open.

Next: hand the master to the user. Porting to the stack is a separate step (UI-2). Then use the `verify` skill.
