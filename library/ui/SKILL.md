---
name: ui
description: Use when asked to match a design or rebuild a section of a reference page in plain HTML/CSS. Captures the reference as numbers, writes a tokenised master, and loops a measured check plus a visual judge for at most 5 rounds (8 for large sections), then ports the master into a Next or Vite project. Not for testing a running app (use browser).
metadata:
  triggers: "match this design, rebuild this section, html master, design pipeline, match the reference, ui pipeline, port the master"
  requires: "agent-browser"
---

# ui

Run `sekure step ui`. Opt-in: `sekure skills enable ui` links it into one project.

## Clean-room (always)
- Never copy the reference's text, images, icons, logos, fonts, scripts or markup. Use the user's copy or neutral placeholders.
- You can read the reference's copy in its screenshots. Do not paraphrase it or mirror its labels or widget text; write unrelated copy or placeholders ("Feature title", "Label").
- Rebuild the kind of widget (slot picker, avatar row, code block, calendar, form, chart), never its content: no names, times, labels, code or copy from the screenshots, not even paraphrased. Avatars are initials or generated SVG shapes, never photos. Photo or video areas become a gradient or shapes in the reference's main colours (`sekure ui pick --region`).
- The widget's pattern is structure, so match it: which cells are selected or highlighted, which weekday the month starts on, how many slots or rows. Day numbers in a calendar grid are part of that pattern; names, times and labels are not.
- Never read the reference DOM (`browser snapshot`, `get html`, `read`). Only numbers cross: `sekure ui` captures boxes, colours, sizes and font names, and you look at screenshots.
- Screenshots live under `~/.sekure/ui/<run>/`. Never commit them or copy them into the repo.

## Loop
Full procedure, manifest format and judge checklist: [references/loop.md](references/loop.md).

1. `sekure ui roots <url>`: pick the section from the labelled map. Or use a selector the user gave you.
2. `sekure ui capture <url> --selector '<sel>' [--run <run>]`. Look at `1440.png` and `map-1440.png`.
3. `sekure ui tokens <run> --out <master dir>`: writes `tokens.css` and fetches a free look-alike font into the run (`--no-font` to skip).
4. Write `master.html` + `master.css` that use only `var(--…)` tokens. Mark the section root `data-ref="root"`. Give each region a `data-ref`, and map it to the reference's `e<N>` label in `manifest.json`.
5. `sekure ui check <master dir>/master.html --run <run>`: gates plus the structural match, then side-by-side images.
6. Judge: walk the `zoom-1440-<region>.png` crops region by region with the checklist in loop.md (colours, weight and brightness, borders, dividers and highlight bands, icons, spacing, widget pattern). Write notes as have/want, apart from the gate.
7. Start each round from `sekure ui fixlist <run>` (have/want with suggested CSS). Ask for exact numbers with `sekure ui inspect` and `sekure ui pick`. Stop when check passes at every width, or at the round limit (5, or 8 for sections over 150 elements).

## Port
Full procedure: [references/port.md](references/port.md).

1. `sekure ui port <project> --run <run>` writes the tokens, the local fonts and their licences into the project. Exit 2 means an unknown stack: stop and ask.
2. Write the components (reuse the project's own) and a preview route. Keep every `data-ref`.
3. `sekure ui port-check <project> --run <run> --master <master.html> --run-project`: it builds and serves the project, which runs the project's code, so ask the user before the first run in a project. At most 1% of pixels may differ from the master at each width, boxes must be within 1 px, and the precision checks must pass. View `port-diff-<width>.png`, fix, and stop at a pass or after round 5.

## Report
For each round: the gate results, the score per width, and the judge notes. Then the final compare image paths and what is still open. Say "passes the checks", not "matches". For the port, also give the diff % per round, the failing regions, and the final diff image paths.

Next: hand the master (and the port) to the user. Then use the `verify` skill.
