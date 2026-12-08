# UI-2.6: Lines, Bands and Hidden Paint, Proven General: Plan

- **Why:** the user reviewed the cal.com proof after UI-2.5 reported a pass, and found two misses.
  - **Code block (embeds card):** the reference highlights one line with a full-width grey bar. The master has none.
  - **Step cards (workflows card):** the reference separates each card's header from its body with a 1 px line. The master has none.
- **What the capture shows:** both misses are general blind spots, not quirks of cal.com.
  - **The step-card divider** is `box-shadow` (offset 0 1px 0 0, white at 7.8% opacity) on the body element, which also holds text (`t=1`).
    - The capture records it (`bs`, `bsc`). The checks ignore it twice: offset shadows are not treated as edges, and box pairing skips boxes that hold text.
  - **The highlight bar** is in no captured element. The code line's box (586x22) has a transparent background and no image or shadow.
    - So the paint comes from something the capture doesn't record: a pseudo-element, a node it filters out, or something else.
  - **Other gaps from the same reading:**
    - `bw`/`bc` keep only the widest border side, so a full border passes against a bottom-only one.
    - `bs` has no `inset` flag.
    - The orange status dot (a UI-2.5 leftover) is also pseudo-element paint.
- **User's instruction:** "make it good instead of hard coding stuff."
  - The goal is a checker that catches this class of miss however a page draws it, with evidence that it does.
  - The cal.com master changes only through the loop, driven by findings. No hand edits, and no rules keyed to cal.com.
- **Rules unchanged:**
  - stdlib only, tests first, linear;
  - clean-room: numbers only cross over;
  - budget and `test_content` must pass;
  - no images or fonts in git.
- **Out of scope:** the CPython 3.12/3.14 `ast.parse` slowdown in slop (tracked in HANDOFF).

## 0. Find where the bar comes from first
- On the live reference, at the centre of the highlighted line, run `document.elementsFromPoint`.
- For each hit, read `getComputedStyle(el)` and `getComputedStyle(el, '::before' | '::after')`: content, background colour and image, box-shadow, position, inset and size.
- Record numbers only, in the plan's as-built notes. Design steps A1 to A3 from what you find, not from a guess.

## A. Capture (schema 8)
1. **Per-side borders.** Record width, colour and style for each of the 4 sides. Keep `bw`/`bc` as the maximum for older readers. Compare per side wherever borders are compared.
2. **Box-shadow layers.** Record up to 3 visible layers, each with x, y, blur, spread, colour and an **inset** flag.
   - A layer with blur ≤ 1 and an offset or spread of 1 to 2 px **is an edge**: a line on the top, bottom, left or right side, inside or outside the box.
   - Edges are compared like border sides.
3. **Pseudo-element paint.**
   - For each element whose `::before` or `::after` has `content` other than `none` and visible paint (background, border, shadow or image), add a synthetic element:
     - a pseudo flag plus the parent index;
     - paint numbers;
     - its box: resolved from the pseudo-element's computed `position`, `top`/`left`/`right`/`bottom`/`inset`, `width` and `height` against the containing block when absolute or fixed; otherwise the parent's content box, flagged as approximate.
   - Never capture `content` text.
   - Cap the number of pseudo-elements, and keep the capture linear.
4. **If step 0 finds the paint is on a node the capture filters out,** fix the filter as well.

## B. Comparison
1. **Text-holding boxes count as boxes too.** A reference element with its own paint (background, border sides, edge shadows) is paired and compared whether or not it holds text. Text checks stay as they are.
2. **Edges.** Each reference border side or edge shadow needs a master edge on the same side of the paired box, with colour as seen (blended over the backdrop) within ΔE 3, and width equal within 0.5 px. A missing edge is a finding of kind `edge`.
3. **Pseudo-elements** pair like boxes. A painted reference pseudo-element with no partner is a finding.

## C. Pixel-structure check (the catch-all)
For paint the DOM data never shows (gradients, canvas, unusual pseudo-elements and anything else).
1. **Detection.**
   - In each paired region, at the widest width, detect **horizontal and vertical lines** (thin runs differing from both neighbours) and **band edges** (step changes that hold along a run). Do this on both screenshots in the existing local canvas page, and return numbers only.
   - **Mask text and media boxes on both sides**, padded by 2 px: placeholder copy has different lengths.
   - A structure counts when it runs over ≥ 40% of the region's width (or height), or over ≥ 48 px.
2. **Matching.** Each reference structure needs a master one:
   - same orientation;
   - position within max(4 px, 3%) on the normalised axis;
   - extent within 15%;
   - the same sign of contrast;
   - contrast within a ratio limit you calibrate.
   - A miss is a finding of kind `structure`, reported have/want with the box and contrast, in `fixlist` and `inspect`.
3. **Calibration.**
   - The step-card divider differs only slightly from the card (white at 7.8% over #212121). Pick the threshold from measured noise (antialiasing, JPEG-free PNG gradients), not by eye.
   - Document the numbers.

## D. Proof of generality (the acceptance test)
1. **Rendering fixtures** (tests, synthetic HTML, numbers only):
   - one divider drawn 6 ways: border side, inset shadow, offset shadow, `::before`, gradient, `<hr>`;
   - one band drawn 3 ways: background, pseudo-element, gradient.
   - Every variant must be caught when it is missing from the master, through the DOM checks where they can see it and through C always.
2. **Mutation harness** (a test helper and a dev script; not a user command).
   - Start from a passing master.
   - Apply one mutation at a time:
     - remove a divider, a band, a border side or a background;
     - change a text or fill colour by ΔE 5;
     - weight +100;
     - shift 6 px.
   - First confirm that the mutation changed pixels; then count the catches.
   - Report the catch rate per kind on cal.com and on the held-out section. Target ≥ 95% overall, and 100% for dividers and bands.
3. **False-positive control.** The user called the pricing proof perfect.
   - The new checks must add **zero** findings on the pricing round-4 master. Its saved reference is schema 6 and the live page has changed.
   - So run the pixel check (C) on the stored screenshots. Run the DOM checks (A, B) on a fresh pricing capture only if the page can be rebuilt through the loop.
4. **Held-out section on a new website** (the user asked for one).
   - Pick a section from a website not used before (not cal.com or Mintlify) that has dividers, bands or highlighted rows, from Saaspo or similar.
   - Don't look at it during development. Run it end to end: capture, master, loop.
   - Report rounds, the final findings, its mutation catch rate and the final side-by-side.
   - Report rounds, the final findings and its mutation catch rate.
5. **Rerun the cal.com loop from its latest round,** to completion. The user's two misses must be found by the checks, then fixed by the loop.

## E. Judge and wording
- Add "dividers, separators and highlight bands" to the judge's region checklist.
- Reports say "passes the checks" and give the mutation catch rate. They never claim full fidelity.
