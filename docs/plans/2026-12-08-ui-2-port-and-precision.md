# UI-2: Port to the Stack, plus Precision — Implementation Plan

- **Why:** take the HTML/CSS master into the user's real stack, and make the reference check catch small mismatches. The user asked for this explicitly: "font too thick", "design doesn't match".
- **Spec:** `docs/specs/2026-12-07-ui-pipeline-design.md`. Record decisions under "UI-2 as built".
- **Rules unchanged:**
  - stdlib only, tests first, linear parsers;
  - every repo write goes through `safe_write`;
  - the always-on budget and `tests/test_content.py` must pass;
  - clean-room: only numbers come from the reference page;
  - the judge stays separate from the measured gate.

## Part A: precision (do first; it sharpens the master the port copies)
1. **Font weight and "thickness".** For each paired text region, compare the reference with the master. All of these come from canvas, measured on a Sekure-owned string in the element's computed font, so they are numbers only:
   - computed `font-weight`, which must be equal;
   - `font-style`;
   - `letter-spacing`;
   - the advance width (`measureText`);
   - **ink density**: draw the string at a fixed size on an offscreen canvas and take the fraction of pixels that are inked;
   - **stem width**: the median horizontal run length of inked pixels on the x-height row.

   Thickness fails when ink density or stem width differs by more than a named limit (start at 6%). Advance width fails at 2%. The finding names the region and says "heavier" or "lighter", and by how much.
2. **Pick the font cut by measurement, not by name.** Among the candidate free families and weights (including the text and display cuts), choose the one whose advance width, ink density and stem width are closest to the reference's. This fixes the UI-1.5 problem where Cal Sans was matched to its display cut and came out too heavy.
3. **Style match per paired region**, at each width:
   - background and text colour, ΔE ≤ 3;
   - border width and colour;
   - radius within 1 px;
   - box-shadow present on both or neither;
   - opacity;
   - icon/SVG box size within 1 px.

   Each is a named constant and is reported per region.
4. **Region image similarity: a measured check that ignores the text.**
   - Load both screenshots into a local HTML page, crop each paired region, and downscale to about 64 px.
   - Blur so text becomes texture, and compute grayscale SSIM in JS on a canvas. agent-browser `eval` returns the numbers. No Pillow.
   - Fail a region below a named SSIM limit (calibrate on the two UI-1.5 proofs; start around 0.85).
   - This catches "the design doesn't match" (wrong widget shape, missing divider, wrong icon placement) that boxes and density miss.
5. **Zoomed judge crops.** For every failing region, plus the 3 lowest-SSIM regions, `check` writes a 2× side-by-side crop. The skill tells the judge to look at those crops for small details: font weight, icon style, borders, alignment. It is still reported as a note.
6. **Regression:** the UI-1.5 cal.com master, with its display-cut font, must now fail the thickness check, and must pass after re-picking the font by measurement.

## Part B: port (UI-2 proper)
7. **Stack detection:** `sekure ui port` reads `package.json`, Next/Vite config and Tailwind config (v3 `tailwind.config.*` or v4 `@theme` in CSS). The report says which stack it found. If the stack is unknown, it stops with exit 2.
8. **Tokens to the stack:**
   - Tailwind v4: an `@theme` block;
   - Tailwind v3: a `theme.extend` snippet;
   - otherwise CSS variables.

   **Fonts:** replace the master's `file://` `@font-face` with a repo-local font under the project's public or font folder (`next/font/local` for Next), written via `safe_write`, with the licence file next to it. Never commit fonts to Sekure.
9. **The agent writes the components** (the skill's port procedure): reuse the repo's existing components where they fit, keep the `data-ref`s as `data-ref` props, and keep semantics.
10. **Render and gate:**
    - The project's dev server (detected command, with a timeout) or a static build serves a preview route showing only the ported section.
    - Capture at 1440, 768 and 390. Gate with `agent-browser diff screenshot` of the port against the master: **≤ 1% at each width**. Also run the quality gates, the Part A checks against the master, and a 1 px box tolerance.
    - Report the diff image per width, and per-region diff % (crop the diff image per `data-ref`) so a failure points at a region.
    - Up to 5 rounds.
11. **Proof:**
    - Port the pricing-cards master into a fresh Next + Tailwind v4 app in the scratchpad (`/private/tmp/claude-501/s/711239235067/scratchpad/ui-proof/port-next`).
    - Report the per-round diff %, the region findings, the final diff images at 1440 and 390, wall time and images viewed.
    - Also rerun the cal.com match with Part A on, and report the before/after for the thickness and SSIM findings.
