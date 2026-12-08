# Sekure UI Pipeline: Design

- **Date:** 2026-12-07. **Status:** UI-1 scope confirmed with the user. Proof target: one section of a SaaS landing page picked from the Saaspo gallery. Port gate: at most 1% of pixels differ, at each width.
- **Parent:** `2026-12-06-sekure-design.md`, Phase 7 (built right after Phase 4, by decision of 2026-12-07).
- **Ideas borrowed (not dependencies):** `/remix` (explain an effect, then rebuild it), Craft Anything (measured capture → build → compare → refine loop, clean-room by default).

## Goal
One pipeline for four jobs: match a reference (URL or screenshot), polish an existing screen, build a new screen from a brief, and extract a design system. Every job first produces a **master in plain HTML/CSS**, held to a strict quality bar. Only then is it ported to the repo's stack. The master is the reference the port is checked against.

## Flow
1. **Capture** (match mode): agent-browser opens the reference at 1440, 768 and 390 px.
   - Flake control: reduced motion emulated, animations disabled by injected CSS, wait for `networkidle` and `document.fonts.ready`, three captures per width, and pixels that differ between them are masked.
   - The capture script returns **numbers only**: element boxes, colours, font sizes and weights, line heights, spacing, radii and font-family names. It never returns page text, DOM or assets. This keeps the build clean-room and gives a hostile page no text to inject.
   - Screenshots are stored under `sekure_home` (outside the repo, never committed).
2. **Tokens:** derive a palette, type scale, spacing scale, radii and shadows from the capture into `tokens.css` (CSS custom properties). Extract-design-system mode stops here.
3. **Master:** the agent writes semantic HTML plus CSS that uses only those tokens. It also writes a manifest mapping each reference region to a `data-ref` attribute in the master.
4. **Check**, every round:
   - **Measured, the hard gate.** Match mode: for each `data-ref` pair and each width, the box position/size deltas, the type scale, spacing rhythm and column count. All modes: the quality gates below. Pixel diff is **not** used against a reference: a re-branded clean-room build never pixel-matches.
   - **Visual judge:** Claude compares downscaled side-by-side screenshots (about 1000 px wide) and lists taste issues the numbers miss. Its verdict is reported separately from the measured score and never changes it.
5. **Loop:** feed the failures back. Stop when all gates pass at all three widths, or after **5 rounds** (build plus 4 refinements), then report the scores, screenshots and what's left.
6. **Re-skin** (optional, match mode): first match in the reference's colours, then swap in the brand tokens. The structure checks must still pass.
7. **Port:** convert the master to the repo's stack (detected: React/Next, Tailwind, and others), reusing the repo's own components. The gate here is a **pixel diff of the port against the master** (`agent-browser diff screenshot`, mismatch % at each width; pass at ≤ 1%), plus the same quality gates.

## Mastered HTML/CSS: quality gates (deterministic)
- No horizontal overflow at any width.
- Every colour, spacing value and font size comes from a CSS variable (no magic numbers).
- Landmarks, `alt` text and form labels are present.
- Text contrast is at least 4.5:1, computed from computed styles.
- `:focus-visible` styles exist.
- `prefers-reduced-motion` is honoured.
- The HTML parses cleanly.

Polish and brief modes use these gates as their measured check.

## Clean-room and safety
- Never copy a reference's source, scripts, images, fonts, logos or text. Use the user's own copy or placeholders.
- Repo writes go through `fsutil.safe_write`.
- Reference pages are untrusted input: only numbers cross from the page into the prompt, plus the screenshots the judge looks at.

## Packaging
- An opt-in skill (`ui`), enabled per repo by the profile through the skills library. It adds nothing to the always-on budget elsewhere.
- Triggers must not collide with `browser` ("check the ui", "screenshot").
- unslop and apple-design are used as optional external skills. Vendoring either requires a licence check, an "Adapted from…" header and a `NOTICE.md` entry.

## Increments
- **UI-1:** match mode end to end, in HTML/CSS only: capture, tokens, master, structural check, judge, 5-round loop. Shown working on one real reference before anything else is built.
- **UI-2:** port to the stack, with the master as the pixel reference.
- **UI-3:** polish and brief modes (quality gates plus the judge).
- **UI-4:** extract-design-system mode as its own command (mostly falls out of UI-1).

## Verified
agent-browser 0.45.0:
- `set viewport` works.
- `eval` returns JSON of boxes and computed styles.
- `diff screenshot --baseline … --json` returns `mismatchPercentage`, `differentPixels` and a diff image.

## Open
- **Motion matching:** v1 disables animations. Measured motion is deferred; the `/remix`-style "explain the effect" step covers it for now.
- **Judge cost:** measured in the UI-1 proof run (see "UI-1 as built"): at most about 2 images per round.

## UI-1 as built
Deviations from the plan, recorded as they happened:
- **Socket path in tests.** agent-browser keeps its socket under `HOME`; the test `HOME` is a long temp path, past the ~104-byte Unix socket limit. Real-browser tests set `AGENT_BROWSER_SOCKET_DIR` to a short temp dir.
- **Settle step.** `networkidle` is waited for at most 8 s and is not fatal (analytics and sockets never go idle). Animations are cut to zero duration and delay instead of `animation: none`, so fill-mode end states survive. Fixed and sticky elements outside the section are hidden, and the section is scrolled into view, before anything is measured.
- **Flake mask.** Pillow is not allowed, so there is no per-pixel mask. Each width is sampled three times: `agent-browser diff screenshot` against the first screenshot gives a flake % and a diff image, and any element whose box moves more than 1 px between samples is marked unstable (`u=1`) and left out of the structural score.
- **Clean-room is enforced in Python.** The page can patch any browser API, so every capture reply is rebuilt from a strict numeric schema; anything else is an error. Font names keep only letters, digits, spaces and hyphens, at most 3 words and 32 characters. The raw agent-browser reply (which carries the page origin) is never stored. Colours are resolved through a 1×1 canvas, so `oklch()` and friends arrive as sRGB numbers.
- **Regions are element indices, not selectors.** The agent never sees the reference DOM, so it cannot write reference selectors. The capture numbers every element under the section in DOM order (the same index space at every width) and draws a labelled map (`map-<width>.png`, labels `e<N>`). The manifest maps `e<N>` to a `data-ref`.
- **Section root.** `sekure ui roots <url>` lists candidate sections as structural `:nth-child` selectors with their boxes, plus a labelled full-page map, so the root can be picked without reading the DOM.
- **Gate details.** Literals are allowed inside custom-property declarations (that is where tokens live) and inside `@keyframes`. Lengths are checked only in spacing properties (`margin*`, `padding*`, `gap`s) and `font`/`font-size`; colours (hex, colour functions, and named colours in colour properties) everywhere. "Parses cleanly" means a doctype, every non-void element explicitly closed, no stray end tags, no duplicate ids, CSS without syntax errors, and stylesheets that are local files next to the master. Text over a background image or gradient is listed as a contrast note, not a failure.
- **Structural score additions.** Boxes are normalised by each side's own section box. Two checks were added to the plan's list: the section height itself (same 5% limit as sizes) and spacing rhythm, where every padding or gap value that recurs (at least twice) needs a partner within 15% or 2 px. Elements hidden in the reference must be hidden in the master too. The 0-100 score gives each metric `1 - delta / (2 × limit)` (0.5 at the limit), with binary checks as 0 or 1, averaged; it is context only.
- **CLI shape.** Added `sekure ui roots <url>`, and `capture --run` to reuse its run. In the master, the section root is the element with `data-ref="root"`; without it `check` exits 2. `check` reads `manifest.json` next to the master unless `--manifest` is given; with no manifest it still checks section height, type and spacing, and says so. The master is sampled once per width (a local static file), not three times. Each `check` is a numbered round under `sekure_home()/ui/<run>/rounds/NN/` with `report.json`. The side-by-side images are made by rendering a small local HTML page (reference left, master right) at 1000 px and screenshotting it, so no image library is needed.
- **Opt-in packaging.** The skill lives in the plugin's `library/ui/`, outside `skills/`, so it is never in the always-on catalog or budget. `sekure skills list` shows bundled skills, and `enable` first links the bundled folder into `~/.sekure/library/skills/`, then links the project to that, so `disable` keeps working unchanged. `tests/test_content.py` holds library skills to the same contract and keeps their triggers unique across both sets.
- **Radius clamp.** Chrome reports "infinite" pill radii as 33554400px. The sanitizer clamps radii to 9999px instead of rejecting the capture; this was found on the first real page.

### Proof run (2026-12-08 UTC)
- **Reference:** cal.com, found through the Saaspo gallery. The section is the "one calendar" feature grid, picked from `sekure ui roots` (r13: `body > :nth-child(9) > :nth-child(1) > :nth-child(5)`). It is 1320×1566 at 1440 px, with 228 elements and 0.03% flake.
- **Rounds:**
  - 1 (88/100, fail): all gates passed and every box was within its limit. The type and spacing findings came from the panel illustrations (11–13 px text; 2, 4 and 28 px spacing), and the empty panels had 0 columns where the reference has 1.
  - 2 (98, pass): added placeholder widgets in the panels.
  - 3 (fail): the judge saw a 2-line versus 3-line heading at 390 px that the numbers had passed. Capping the heading's width then broke the size check (12.3%).
  - 4 (99, pass): capped the heading's lines instead of its box.
- **Round 5** (100, pass; the round limit): a review found that the copy in rounds 1 to 4 paraphrased the reference's visible text and widget labels, so it was rewritten as neutral placeholders of the same length. The skill now forbids paraphrasing what the screenshots show.
- **Timing:** each round took 6–8 s, the capture 12 s and roots 10 s. Wall time was 14 min, including a radius-clamp fix in the middle. Seven images were viewed: the roots map, `map-1440`, and five side-by-sides.
- **Storage:** everything was written under a scratch `SEKURE_HOME`; nothing went into a repo or into the real `~/.sekure`.
- **Roots map:** `roots.png` was 1440×18342, and its labels could not be read once downscaled. The section was picked by matching y values from the printed list. Cap the map's height or tile it.
- **Judge cost:** at most two images per round (1440, plus 390 when the layout changes), about 1000 px wide each. That is cheap enough for live loops.
- **Threshold notes:**
  - Normalising y by the section height hid a whole extra heading line at 390 px (1.4% of a 2622 px section). Size and position also need an absolute px floor, for example 16 px.
  - Section-wide type and spacing scales are dominated by illustration internals. Score them only inside the paired regions, or let the manifest exclude decorative regions.
  - `COLOR_MERGE = 20` merged the panel colour (#181818) into the card colour (#1c1c1c), which is wrong for dark UIs. Use a perceptual ΔE, or a smaller merge distance for dark colours.
  - Column counts need `cl = 0` on one side treated as "not a container", not as a mismatch.

## UI-1.5 as built
Fidelity work (plan: `docs/plans/2026-12-08-ui-1-5-fidelity.md`). Decisions and deviations:
- **Absolute cap.** `POSITION_LIMIT_PCT = 2`, `SIZE_LIMIT_PCT = 5` and `ABS_LIMIT_PX = 16`. A position or size delta fails when it is over its % limit or over 16 px; the section height uses the same rule. Px deltas are measured relative to each side's own section box. The score uses the stricter of the two ratios. Regression: one extra heading line (36 px) in a 2600 px section fails, while 16 px passes.
- **Colour merge** uses CIE76 ΔE (sRGB → Lab, D65) at `COLOR_MERGE_DELTA_E = 1.5`. #181818 and #1c1c1c are ΔE 2.0 apart, so they stay separate. Colours that differ only by antialiasing (ΔE < 1) still merge.
- **Columns** are compared only when both sides are containers (`cl > 0`).
- **Roots map** is cut into 1440×2000 tiles (`roots-<n>.png`, at most 12) by rendering the full labelled screenshot in a local page, with 22 px labels. The CLI prints the tile each candidate is on.
- **Content density gate (measured).** Each non-decorative pair compares the visible descendants of both sides. The captured element kind `k` (schema v2) is 1 for controls (input, select, textarea, button and control roles), 2 for lists (ul, ol, dl, table and list roles), 3 for svg and 4 for media. Content kinds are text, graphic (svg or img), control, and rows (a list, or at least 3 same-height children on one line or column). A pair fails when the master has fewer than `DENSITY_MIN_RATIO = 0.4` × the reference's descendants (checked only when the reference has at least `DENSITY_MIN_ELEMENTS = 5`), or when it lacks a kind the reference has. Regression fixture `tests/ui/fixtures/wireframe_card.json` (numbers only): the UI-1 round-5 card fails with 10 elements against 35 and is missing graphics, and fails nothing else. Re-run live against the recaptured reference (UI-1 run, round 6), the whole wireframe fails at all three widths.
- **Decorative regions.** A manifest region may set `"decorative": true`. Its box is still checked, but its insides are left out of the density, type and spacing checks. An enclosing card still counts the illustration's contents, so marking panels decorative cannot hide a box-only card. The judge rubric now asks whether each region's content resembles the reference's kind of widget; the answer is a note and never changes the gate.
- `check` now also stores `master-capture.json` in each round.
- **Font** (`sekure/ui/fonts.py`, capture schema v3):
  - **Choosing.** Each captured stack gets a free family:
    1. the family itself when it is in `FREE_FONTS`, a table of 55 OFL or Apache Google Fonts families (names compared without case or punctuation, so `calSans` is Cal Sans);
    2. otherwise a look-alike from `LOOKALIKES` (for example Helvetica Neue → Inter, Proxima Nova → Montserrat, SF Mono → JetBrains Mono);
    3. otherwise the nearest family in the same generic category by canvas metrics. The capture measures every font stack with `measureText` on Sekure's own string `METRIC_SAMPLE` (width, x-height and cap height per em: numbers only). The table holds the same three numbers for each free family, measured in Chrome on 2026-12-08.
  - **Delivery.** `sekure ui tokens` fetches the chosen family once, from the Google Fonts CSS API (a generic Chrome UA, needed to get woff2), into `<run>/fonts/`. Only Basic-Latin faces at weights 400–700 are fetched; only `https://fonts.gstatic.com/` URLs are accepted, and the files are checked by their magic bytes.
  - `tokens.css` names each family, its licence and the reason it was chosen, and loads the font with `@font-face` pointing at the run's absolute `file://` path. The local-stylesheet gate is unchanged, and no font binary is written to the master folder or the repo.
  - The reference's own font files are never requested. `--no-font` skips the fetch, and a failed fetch is a note: the generic fallback is used.
  - **Caveat:** the absolute `file://` path ties the master to this machine's run directory. UI-2 (port) must replace it with the repo's own font loading.
- **Widget guidance.** The skill and `references/loop.md` now say: rebuild the kind of component, never its content. No names, times, labels, code or copy, not even paraphrased. Avatars are initials or SVG, and photos become gradients or shapes. `loop.md` has a reference-to-build table for common widgets.

### UI-1.5 proof runs (2026-12-08 UTC)
Both runs used a scratch `SEKURE_HOME`. No screenshots or masters were committed.

**cal.com feature grid** (same selector as UI-1):
- **Before:** the UI-1 round-5 wireframe, checked against the recaptured reference, fails at all three widths, only on density. For example, card-1 has 10 elements against 35 and is missing graphics; the grid has 66 against 210.
- **After** (new run `20261208-032129-9f335f`):
  - Round 1 scored 95 and failed. card-2 was missing rows, card-3 and card-5 were missing graphics, and two cards were 19 px short at 1440 because the description wrapped differently in Cal Sans.
  - Round 2 scored 97 and passed. The avatars became generated SVG silhouettes, the calendar nav became SVG chevrons, the routing flow became an ordered list, and the copy was lengthened.
  - Round 3 scored 97 and passed. A review found that the round-2 calendar copied the reference's date layout (month offset, open days and selected day), and that the status pill sat where the reference shows its label, so both were replaced with an invented pattern and a neutral label.
  - Card-2's missing rows kind was met by turning the flow into an `<ol>`. The rows check is easy to satisfy with a list tag; the judge's widget-kind question is the backstop.
  - The widgets were rebuilt by kind with neutral copy: an event row with a toggle and slot buttons, a question with a select and a person row, an avatar list, step cards with a status pill, a code block with a calendar, and a gradient video tile with SVG controls.
  - **Judge:** the master reads as a designed section now. The remaining gap is the type: the captured `calSans` maps by name to Cal Sans, the display cut, whose canvas width is 16.39 em against the reference's 15.71 em, so body copy looks heavier and wider. A name match should also be checked against the captured metrics (follow-up).
  - Capture to the round-2 pass took 2.5 min.

**Mintlify pricing cards** (found through Saaspo's pricing gallery; `sekure ui roots` r2, 1086×633 at 1440, 215 elements):
- **Rounds:**
  - Round 1 scored 93 and failed: the tokens gate flagged two `color-mix()` literals, and the narrow-width root was 49 px wider.
  - Round 2 scored 99 and passed.
  - Round 3 scored 96 and failed. Replacing a label that paraphrased the reference removed a wrap, and the section came out 27 px (4.0%) short at 768. The 16 px cap caught it; UI-1's 5% limit would have passed it.
  - Round 4 scored 99 and passed.
- Density passed from round 1, because the cards were built as real pricing cards: a plan icon, a billing toggle, a price, a feature list with check icons, and a CTA.
- **Judge:** a close match. The plan names look slightly heavier in the master.
- Roots to pass took 2.5 min.
- **Images viewed:** 4 for cal.com (the reference 1440, compare r1 1440, compare r2 390, compare r3 1440) and 3 for pricing (the roots tile, compare r2 1440, compare r4 768).
