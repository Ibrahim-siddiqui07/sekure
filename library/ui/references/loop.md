# ui: the match loop in detail

## 0. Inputs
- A reference URL and the section to match. A screenshot-only reference is not supported yet.
- A scratch master folder. Use the repo only if the user asks; repo writes go through `sekure ui tokens --out`, which refuses symlinks.
- The user's copy. If there is none, write neutral placeholders ("Plan name", "Feature title", "$00").
- Screenshots show the reference's words. Never reuse them, paraphrase them, or mirror their structure clause by clause. Match only the line count: keep each placeholder about as long as the original, so it wraps the same way.

## 1. Pick the section
`sekure ui roots <url>` prints candidate sections as structural selectors (`body > :nth-child(2) > :nth-child(3)`) with their boxes, plus `roots.png`: a full-page map labelled `r1`, `r2`, and so on. View the map, pick the label, and pass its selector to `capture --run <run>`. If the user gave a selector, skip this step.

## 2. Capture
`sekure ui capture <url> --selector '<sel>' --run <run>` captures the section at 1440, 768 and 390 px:
- reduced motion; animations jump to their end state; fixed and sticky overlays outside the section are hidden;
- three samples per width. `flake` is the % of pixels that changed between samples. Elements that moved are marked unstable and are not scored;
- `<width>.png` is the section, and `map-<width>.png` is the same image with element labels `e<N>`. The labels are DOM-order indices, the same at every width.

Look at `1440.png` first, then `map-1440.png` to pick the regions you will pair. Look at the 768 and 390 maps only when the layout changes there.

## 3. Tokens
`sekure ui tokens <run> --out <master dir>` writes `tokens.css`:
- `--color-N`, largest area first; the comment says whether each is used as bg or text, and its share;
- `--text-N`: font sizes at every width, ascending;
- `--leading-N`, `--space-N`, `--radius-N`, `--font-N`;
- `--shadow-1`, a neutral placeholder when the reference has shadows.

Font names are the only words that cross. Never download the reference site's font files.
- `tokens` picks the font by measurement from two sources: Google Fonts, and a bundled allow-list of official open-licence releases pinned to a commit (for example every Cal Sans cut from calcom/font). Each licence is verified first. The source and licence are recorded in `tokens.css` and `<run>/fonts/LICENSE`.
- `--font <family>` picks a family from the table by name.

## 4. Write the master
- `master.html`: `<!doctype html>`, `<main>`, and semantic elements. Every non-void element is closed explicitly. `<img>` has `alt`. Form controls have labels. It links `tokens.css` and `master.css`. Nothing remote.
- The section root has `data-ref="root"`. Each region you pair has its own `data-ref`.
- `master.css`: colours, spacing (`margin`, `padding`, `gap`) and font sizes only through `var(--…)`. `0`, `auto` and `100%` are fine; so are lengths in other properties, such as `max-width`. Add a `:focus-visible` style. If anything animates or transitions, add `@media (prefers-reduced-motion: reduce)`.
- Breakpoints: the reference is measured at 1440, 768 and 390, so make the layout change where the reference's does.
- `manifest.json`, next to the master:
  ```json
  {"regions": [{"ref": "e12", "id": "card-1"}, {"ref": "e7", "id": "title"},
               {"ref": "e14", "id": "card-1-art", "decorative": true}]}
  ```
  - Pair 5 to 15 regions: the heading, the grid or row containers, each card or column, and the main buttons. Containers carry the column count, so include them.
  - You may also pair individual widgets (a slot picker, an avatar row).
  - Mark a region `"decorative": true` only when it is pure illustration, such as a photo, artwork or a product mock. Its box is still checked, but its insides are left out of the density, type and spacing checks. The card around it is still density-checked, including the illustration's contents.

### Widgets (clean-room)
Density is measured, so a box with a few chips fails. Rebuild each widget as the same **kind** of component, with your own neutral content:

| Reference shows | Build | Never |
|---|---|---|
| slot or time picker | a row of slot buttons (`<button>`), one selected | its real times or dates |
| avatar row or list of people | initials in circles, or generated SVG shapes, filled with each photo's main colours, plus placeholder names ("Person A") | photos or their names |
| code block | a `<pre><code>` with your own neutral snippet (`const value = load();`) | their code or package names |
| calendar | a 7-column grid of day cells with the same pattern: the month starting on the same weekday, the same cells selected or highlighted, day numbers in sequence | their events, names or times |
| form or dropdown | a labelled `<input>` or `<select>` with placeholder options | their questions or options |
| notification or step list | stacked rows with an svg icon, a label and a status pill | their wording |
| photo or video | a gradient or simple shapes in the photo's main colours (`sekure ui pick <run> --region <id>`), with an svg control bar if they have one | the image |

- Match the widget's size, its count of rows and items, and its hierarchy, so its density and boxes line up.
- Draw icons as small inline svgs (a circle, a check, a chevron). Never trace the reference's icons.
- Mark pure illustration `decorative` only when nothing in it is a widget.

## 5. Check (one round)
`sekure ui check <master dir>/master.html --run <run>` exits 0 when everything passes, 1 when a gate or the match fails, and 2 on a usage or tool error. Each call is a new round.
- **Gates:** parse, tokens (literals with file:line), a11y (main landmark, alt, labels), focus, motion, overflow (sideways scroll at any width), contrast (4.5:1, or 3:1 for large text).
- **Match**, per width:
  - each pair's position and size: fails when over 2% / 5% of the section **or** over 16 px;
  - the section height (5% or 16 px);
  - content density for each non-decorative pair: the master needs at least 40% of the reference's descendant elements (when the reference has 5 or more), plus every kind of content the reference has (text, graphic for svg or img, control, rows of repeated items);
  - the type scale (each size needs a partner within 10%);
  - spacing rhythm (recurring paddings and gaps, within 15% or 2 px);
  - column counts, which must be equal;
  - **type thickness** for each region's main text sizes, measured on canvas:
    - font-weight and italic must be equal;
    - letter-spacing within 0.01em;
    - advance width within 2%;
    - stem width within 6%.

    The dominant style per size catches a wrong font; the per-element check below catches one wrong label.

    A finding says "heavier" or "lighter" and by how much. Ink density is printed as a diagnostic and never gates. Fix it with the master's weight or the font (re-run `tokens`), never by faking weight;
  - **font-unavailable**: no font in the table meets the stem and advance limits, so `check` names the closest font and its gap. Fix it with `sekure ui tokens <run> --font <family>` or with the brand's own licensed files. Only if the user agrees, pass `--accept-font-gap`: stem and advance findings on text in that font then become notes, and the report records that the gap was accepted. Never accept it on your own;
  - **per element** (UI-2.5): inside each region (nested regions are checked on their own), every text pairs with the reference text whose centre is nearest, at a font size within 15%, each used once. Each pair must match its colour as seen (ΔE ≤ 3), weight, size (0.5 px) and letter-spacing (0.01em); a text without a partner is a finding. Painted boxes pair the same way by box (within 25%) and must match their background and border colour (ΔE ≤ 3); a large painted box without a partner is a finding (small ones, outlines and controls are the inventory's). Font smoothing (`-webkit-font-smoothing`) is compared once per region: grayscale antialiasing draws light-on-dark text about a quarter thinner; sizes are as rendered: text under a transform or CSS zoom (a calendar drawn at 0.46 scale) is measured at the size it is drawn, so lay the widget out at full size and apply the same scale;
  - **placement** (widest width): each paired text or box must sit within 4 px of its place on its best-aligned edge (start, centre or end) inside its nearest paired ancestor, or after its previous paired neighbour. Copy of another length moves the next item, but the gap to its neighbour stays, so that is not a finding. A nudge or a wrong offset is a finding;
  - **lines and bands** (UI-2.6): every border side, sharp shadow edge (inset or offset by 1–2 px), `<hr>` and thin painted box or pseudo-element is a line. Each reference line needs a master line at the same place (within max(4 px, 3%), length within 15%), with the colour as seen within ΔE 3 and the width within 0.5 px (kind `edge`). However it is drawn, a border, shadow, pseudo-element, `<hr>` or gradient counts. At the widest width, the screenshots are also read for lines and band edges with text and media masked on both sides (kind `structure`): a missing separator or highlight bar, or one of another contrast, is a finding even when the DOM cannot see it;
  - **media colours**: each photo, video or avatar of the reference (cut to its frame) is read as a palette from the screenshot. Its main colours (top 3 covering 10% or more) each need a colour within ΔE 10 in the master's placeholder at the same place and size. No pixels are copied, only the colours;
  - **region style**: the region's own background (ΔE ≤ 3), border width and colour, radius (1 px), shadow on both or neither, opacity, and icon size (1 px);
  - **region similarity**: blurred grayscale SSIM of each region crop, which must be at least 0.70. This catches a wrong layout inside a region, such as blocks moved or a widget of a different shape. Small details are below its resolution, so the **detail inventory** checks them from the capture. Every divider, short rule, icon (up to 48 px), dot or badge (up to 24 px), bordered box and control in a reference region needs a partner of the same kind in the master, within max(8 px, 3% of the region) and 2 px in size (4 px for icons). Otherwise you get a finding such as `divider missing at x=24, y=84` or `icon moved 14 px right`. A box-shadow ring of up to 2 px counts as a border, and a 25–48 px painted box without text is a tile. Controls and pills with text are compared by height and position, not width. If `check` warns that the reference predates a measurement fix, capture it again. Text-only and mostly-photo regions are reported but not gated.
- The 0–100 score is context only; pass/fail is the gate.

## 6. Judge
Look the way a person comparing the two would: region by region, not at the whole page.
- View `compare-1440.png` once for the overall impression. View 768 and 390 only when the round changed the responsive layout or the numbers fail there.
- Then walk the `zoom-1440-<region>.png` crops `check` lists (every region at 1440, reference left, master right, 2×). For each region, go through this checklist and compare the two halves element by element:
  1. **Colours:** each text, fill, card and button. Is a label grey on one side and white on the other? Are photo and avatar placeholders the same warmth?
  2. **Text weight and brightness:** does any text look heavier, thinner, brighter or dimmer? Suffixes and small labels first.
  3. **Borders and outlines:** present on both sides, the same thickness and contrast; rings around toggles and inputs.
  4. **Dividers, separators and highlight bands:** the faint line between a card's header and body, the separators between grouped buttons, the grey bar behind a highlighted row or code line. They are easy to miss at a glance: look for each one on both sides.
  5. **Icons:** the same size, stroke weight and style (outline or filled).
  6. **Spacing:** gaps between rows, padding inside cards, alignment of the left edges.
  7. **Widget pattern:** which cell, tab or option is selected or highlighted, where the month starts, how many slots, rows and avatars.
- When something differs, get the exact number instead of guessing: `sekure ui inspect <run> --region <id> --at x,y` for an element, `sekure ui pick <run> --at x,y` for a colour in the reference.
- Write each judge note in the fixlist's format: `<region> > <element>: <property> have <X> want <Y>`, with the suggested CSS when you know it. For example: `plan-2 > toggle label "inactive": color have #f2f2f2 want #8a8f98`.
- Also list what the numbers cannot see: alignment, visual weight, hierarchy, density, spacing that is measured right but looks wrong, broken wrapping and orphans.
- Report the judge notes apart from the gate. They never change pass/fail, but fix them in the next round like fixlist items.

## 7. Refine
Start every round from `sekure ui fixlist <run>`. It turns the latest report into an ordered to-do list: region, element, property, have and want, and a suggested CSS declaration (a token when one is within ΔE 2). The other findings follow. Work down it, then the judge notes. Run `check` again.

When you need an exact number, ask for it instead of guessing from a screenshot:
- `sekure ui inspect <run> --region <id> [--at x,y] [--width W]`: every element of the region, reference and master paired by position, with colour, border, radius, opacity, shadow, font, size, weight, line height and letter-spacing, and the differences as CSS. It also lists the round's line findings for the region: `edge` (a DOM border side or sharp shadow edge missing, or another colour or width as seen) and `structure` (a line or band edge in the pixels missing, or of another contrast).
- `sekure ui pick <run> --at x,y`: the reference screenshot's colour at that point (section pixels). `--region <id> --palette N` lists a region's N main colours by area, for photos, gradients and illustrations.

Stop when every gate and every width passes, or at the round limit: 5 rounds, or 8 when the reference section has more than 150 elements. The last round prints "round limit reached".

## 8. Report
- the reference URL and selector, and the run id;
- per round: the gate summary, the score per width, and the main changes;
- the judge notes from the last round;
- the final `compare-<width>.png` paths, the number of images viewed, and the wall time;
- what is still failing, and why.

Say "passes the checks", never "matches fully": the checks catch what they measure, not everything a person sees.
