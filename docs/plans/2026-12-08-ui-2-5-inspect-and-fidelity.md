# UI-2.5: Inspector Tools and Closing the Fidelity Gaps — Plan

- **Why:** the user compared the proofs by eye and saw differences the checks missed.
  - **Pricing:** the toggle's inactive label is grey in the reference and white in the master. The "/mo" suffix is lighter and thinner in the reference. Body copy is brighter and bolder in the master.
  - **cal.com:** card colours, avatar colours, the video tile's colours and the calendar's date pattern differ.
  - The pricing report has **no colour findings at all**: text colour is not compared per element. Weight is compared as a set when line counts differ, so "/unit" at 600 against "/mo" at 400 passes.
  - The agent also has no way to ask for an exact value.
- **Spec:** "UI-2.5 as built" in `docs/specs/2026-12-07-ui-pipeline-design.md`.
- **Rules unchanged:**
  - stdlib only, tests first, linear;
  - clean-room: only numbers cross over from the reference, never text, DOM or assets;
  - budget and `test_content` must pass;
  - no images or fonts in git.

## A. Inspector tools for the agent (numbers only)
1. **`sekure ui inspect <run> --region <id> [--width W] [--at x,y]`.**
   - Lists every element in the region, reference and master side by side, paired as in B1:
     - role and box;
     - text colour, background, border width, style and colour, radius, opacity, shadow;
     - font family, size, weight, line height and letter-spacing.
   - Shows the delta of each pair and a **suggested CSS declaration** for each mismatch, e.g. `.toggle span:first-child { color: var(--color-muted) /* want #8a8f98, have #f2f2f2 */ }`.
   - `--json` for machine use.
2. **`sekure ui pick <run> --at x,y [--width W]` (eyedropper).**
   - The sRGB colour of the reference screenshot's pixel at that point, read via a canvas in a local page.
   - `--region <id> --palette N` returns the N dominant colours of a region by area, for photos, gradients and illustrations.
   - Numbers only.
3. **`sekure ui fixlist <run>`.**
   - Turns the latest round's report into an ordered to-do list: region → element → property, have X, want Y, suggested CSS.
   - The skill's loop starts every round from it.

## B. Close the check gaps (measured, gated)
1. **Pair text by position, not order.**
   - Inside a region, pair each master text element with the reference element whose normalised box centre is nearest, at the same size role within 15%, and use each one once.
   - Unpaired ones are findings.
   - This replaces the set fallback, so "/unit" 600 against "/mo" 400 fails.
2. **Per-text colour:** the colour of each paired text element must be within ΔE ≤ 3. "Monthly" grey vs white must fail.
3. **Per-element background and border colour** for every paired box, not only the region root.
4. **Media colours.**
   - Photo, video, avatar and illustration areas in the reference get a dominant-colour palette (numbers).
   - The master's placeholder for that area (gradient, initials avatar, shapes) must use colours within ΔE ≤ 10 of the reference's top 3.
   - This keeps the warm video tile warm and the coloured avatars coloured, without copying any image.
5. **Pattern elements.**
   - Matching the *pattern* of a widget (which calendar cell is selected or highlighted, which weekday the month starts on, how many slots) is structure, not content, so it is allowed and checked through the inventory positions.
   - Copied text (names, times, labels, code) stays forbidden.
   - Update the skill's clean-room rule to say this.
6. **Regression tests from the user's examples:**
   - the pricing toggle label colour;
   - "/unit" weight against "/mo";
   - body copy brightness.

   Each must fail against the current pricing master and pass once it's fixed.

## C. The judge looks like a human does
- The skill's judge step goes region by region through the 2× zoom crops with a fixed checklist: colours, text weight and brightness, borders and outlines, icon size and style, spacing, and widget pattern.
- It writes findings in the same "have/want" format. It's still reported separately from the gate.

## D. Proof: run both loops to completion
- Run pricing and cal.com through the full loop, starting each round from `fixlist`, until every gate passes or the round limit is hit. The limit rises to 8 for sections over 150 elements; record this.
- Report:
  - per-round finding counts by kind;
  - final side-by-side and zoom paths;
  - what's left and why.
- The user's two screenshots are the acceptance test: the toggle, the price suffix, text brightness, card colours, avatar and video colours, and the calendar pattern must visibly match.
