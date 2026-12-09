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
  - **2026-12-08, from `docs/research/research-creativity-and-intent.md`:** UI-3 adds three on-demand steps.
    1. **Directions:** 5 directions with verbalized probabilities; drop the known default looks; the user picks, or an autonomous run takes the least typical one that fits the brief.
    2. **Brief expansion:** a one-turn brief with goal, repo constraints, checkable acceptance criteria, and numbered assumptions the user can veto.
    3. **One question only:** asked only when the directions or assumptions split on something the repo can't settle.

    None of them adds always-on tokens. No "be creative" lines or standalone ban lists.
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

## UI-2 as built

### Part A: precision
- **Capture schema v4.**
  - Each text element now points (`s`) at a measured text style `ts = [font, weight, italic, web font matched, advance, ink, stem]`.
  - Each element carries its widest border (`bw`, `bc`).
  - Styles are measured by `fonts.MEASURE_JS`, shared with the free-font table measurement, on Sekure's own string at 192 px:
    - advance = `measureText` width per em;
    - ink = pixels with alpha ≥ 128 / (advance × size);
    - stem = the mean of the median inked run on five rows between 0.3 and 0.7 x-height.
  - 96 px was too coarse: a 1 px stem step was 10%, above the 6% limit. The canvas waits for `document.fonts.load`, and `wf` records whether a web font matched.
- **Thickness, per region and per text size.**
  - The reference's three largest text sizes (by area) are each paired with a master size within 10%. The dominant style at each size is compared:
    - weight and italic must be equal;
    - letter-spacing within 0.01 em;
    - advance within 2% (`ADVANCE_LIMIT`);
    - ink and stem within 6% (`THICKNESS_LIMIT`).
  - A finding reads, for example, `card-1 (e5) 14px text: type heavier than the reference: ink +29%, stem +57% (limit 6%)`.
  - Per-size pairing replaced a region-wide dominant style, which compared a card's 700 title against the master's 400 body.
- **Region style** (`precision.style`, each limit a named constant):
  - composited background and area-dominant text colour, ΔE ≤ 3;
  - border width (0.5 px) and composited border colour;
  - radius within 1 px;
  - shadow on both sides or neither;
  - opacity within 0.05;
  - the most common SVG icon size, within 1 px.
- **Font cut by measurement.**
  - `MEASURED` holds advance, ink and stem at 400–700 for 86 free families. The table grew by 31 sans families in this phase, including condensed cuts, because none of the original 55 came close to cal.com's text cut.
  - `choose()` picks the family with the smallest area-weighted mean error across the reference's styles. It keeps the named family when that family is within 0.03 of the best.
  - The licence text comes from `raw.githubusercontent.com/google/fonts` and is stored next to the font. If the download fails, a generated notice is written instead.
  - Fixes found on the way:
    - Roboto, Roboto Mono, Arimo and Cousine are now OFL in the Google Fonts repo, so their labels were corrected.
    - Google sometimes serves dynamic `/l/font?kit=…` URLs. The fetcher accepts these (same host, no `..`), which fixed a fetch that silently fell back to the system font.
    - Variable fonts that share one file are downloaded once.
- **Region SSIM** (`similarity.py`):
  - **Method.** Both screenshots go into a local page as data: URIs, because file:// images taint the canvas. Each region is copied 1:1, box-averaged to 32 px wide, given a Gaussian blur (σ 1.5) in plain JS, and compared with 7×7 grayscale SSIM.
  - **Determinism.** Canvas scaling and `filter: blur` gave run-to-run differences of up to 0.02, so both steps are now done in plain arithmetic.
  - **Not gated:** text-only regions, and regions more than 25% photo or video in the reference (clean-room shapes never match a photo). Both are still reported.
  - **Calibration**, gated regions at three widths, measured with the shipped code:

    | Master | Min | Median | Under 0.75 |
    |---|---|---|---|
    | cal.com UI-1.5 round 3 | 0.746 (panel-1 at 390) | 0.896 | 1 of 21 |
    | pricing UI-1.5 round 4 | 0.826 | 0.905 | 0 of 12 |
    | UI-1 wireframe | 0.441 | 0.731 | 14 of 21 |

    `SSIM_LIMIT = 0.75`. The margin is thin at 390, where crops are tall and narrow.
  - Media share clips each photo to its parent box: cal.com's avatars are 256 px images cropped by 64 px circles, and counting the whole images had wrongly excluded two regions.
- **Zoom crops.** Each round writes 2× side-by-sides of the failing regions and the three least similar (at most 8 per width), capped at 640 px per side. Wide cards are therefore shown smaller than 2×.
- **cal.com before/after** (run `20261208-051652-b59750`):

  | Round | Change | Thickness at 14 px body | Title (700) |
  |---|---|---|---|
  | 1 | UI-1.5 master, Cal Sans display cut | ink +29%, stem +57%, advance +4.3% | ink +13%, stem +19% |
  | 2 | font only → Roboto (55-family table) | ink −13%, stem 0%, advance +7.4% | |
  | 3 | Inter Tight chosen, but fell back to the system font (kit-URL bug) | | |
  | 4 | Inter Tight loaded | ink −9%, stem −4%, advance +3.8% | ink −2%, stem +9%, advance +4.6% |
  | 5 | the master's own weights and box style fixed | | |

  - In round 1, 27 thickness findings appeared at each width.
  - In round 5, style findings fell from 21 to 5 and weight findings from 8 to 5. Removing card borders moved one row by 21 px, which the 16 px cap caught.
  - **Per-limit check:** every family in the table was checked against each limit separately at the reference's 400–700 styles. None passes all twelve checks (advance, ink and stem at four weights).
    - Fewest violations: Asap Condensed, 5 of 12, but its advance is 12–18% too narrow.
    - Inter Tight: 6 of 12.
    - So the mean-error objective is kept.
  - **Diagnostic, not a gate:** ink × advance (total ink per string) for Inter Tight 400 is −5.3% against the reference, versus −9% for density alone. Part of the "lighter" result is width.
  - **Result:** the display cut fails as required. The measured pick cuts the error by about two thirds and brings stem within the limit, but ink and advance still fail. No free family in the table renders cal.com's text cut within 6% ink and 2% advance. The thickness check therefore does not pass after the fix; the limits were not loosened to make it pass.
  - `tests/ui/fixtures/calcom_type.json` holds these numbers.

### Part A, after the lead's decisions (font source, thickness metric, SSIM)
- **Font sources.** The clean-room rule forbids the reference site's assets. A family's official open-licence release is not one of them.
  - `fonts.OFFICIAL_REPOS` is a bundled allow-list, pinned to a commit:
    - `calcom/font` at `5f31683`: 48 cuts, including Cal Sans, Text, UI, Micro, A11y, Geo, Tall and Sharp;
    - `rsms/inter`: Inter Display.
  - Geist and Inter come from Google Fonts. Nothing is ever searched for at runtime or taken from the page.
  - The licence file is downloaded from the same commit and must state OFL-1.1 or Apache-2.0 before any font file is fetched. An official family whose licence cannot be verified is refused. A Google licence without the licence name becomes the "could not download" notice.
  - The source and licence are written in `tokens.css` and in `<run>/fonts/LICENSE`, which records every family, its source, its licence URL and the licence text.
  - calcom/font's Cal Sans 2.020 has four real weights, so it supersedes Google's older single-weight Cal Sans.
  - Every cut was measured like the Google table and is a candidate.
  - **Download checks.**
    - Only https URLs on the fixed hosts are fetched, and the final URL after redirects must pass the same check.
    - The body must match `Content-Length`; a short read is an error.
    - A family's weights are written under temporary names and renamed into the cache only when every weight and the licence succeeded.
    - Official files and licences must match the SHA-256 pinned in `fonts.OFFICIAL_SHA256` (198 files at the pinned commits).
    - A Google Fonts licence must name the licence with its version (`SIL Open Font License` and `Version 1.1`, or `Apache License` and `Version 2.0`) and must not negate it ("not released under", "not licensed under", and similar).
    - A cached fallback notice is retried and never reported as verified. `tokens.json` records `licence_verified`, and the tokens notes say "licence text NOT verified" when it is false.
- **Chooser.**
  - Ranking is:
    1. whether every reference style fits the gate limits (stem ≤ 6%, advance ≤ 2%);
    2. the area-weighted mean of |advance| + |stem|. Ink is dropped because it moves with width.
  - A cut of the named family (key prefix, e.g. `calsans` → `Cal Sans UI`) is preferred when it fits or is within 0.03 of the best.
  - `tokens --font <family>` forces a family (reason `forced`). Each font entry records `gap`: the worst style's weight, advance, stem, ink and whether all styles fit.
- **Thickness gate.** Stem width ≤ 6%. Advance (≤ 2%), weight and style are gated as before. Ink density is printed as a diagnostic in the finding, or as a note when only ink is off, and never gates.
- **font-unavailable.** When the run's chosen font does not fit, `check` adds a font finding. It names the closest font, its stem and advance gap, and the fix (`--font`, or the brand's own licensed files).
  - The gate fails until `check --accept-font-gap`. That flag turns stem and advance findings into "accepted font gap" notes, but only on text the master renders in a family whose gap does not fit. Stem and advance on text in a fitting font, weight, style and everything else still gate.
  - The report records `font.accepted`. Nothing passes silently.
- **SSIM limit 0.70.** Gated regions at all widths, at 32 px:

  | Master | Min | Median | Under 0.70 |
  |---|---|---|---|
  | cal.com round 3 | 0.746 | 0.896 | 0 of 21 |
  | pricing | 0.826 | 0.905 | 0 of 12 |
  | wireframe | 0.441 | 0.731 | 9 of 21 |

  - The density gate is what rejects the wireframe.
  - At 64 px, cal.com drops to a minimum of 0.723 and a median of 0.839, so 32 px stays.
  - Synthetic card test (`test_real_ssim_catches_a_wrong_shape_under_the_limit`):

    | Change | SSIM |
    |---|---|
    | same layout, different copy | 0.982 |
    | icon moved, divider missing, body moved up | 0.693 (caught, thin margin) |
    | missing 2 px divider alone | 0.994 (not caught) |
    | one moved icon alone | 0.868 (not caught) |
    | divider and icon together | 0.868 (not caught) |

    64 px does not change this (0.990 and 0.886). SSIM catches a wrong layout inside a region, not single small details; the zoom crops and the judge cover those.
- **cal.com rerun** (run `20261208-063549-e5f66c`, same reference capture, one change per round):

  | Round | Change | Title 56/17 px (700) | Body 13/14 px (400) | Findings at 1440 |
  |---|---|---|---|---|
  | 1 | UI-1.5 master, Google Cal Sans | stem +19%, advance −2.8% | stem +57%, advance +4.3% | 81, with 26 thickness |
  | 2 | font only: Cal Sans UI, picked by measurement | stem +3.6%, advance +0.1%: pass | stem +1.1%, advance +0.1%: pass | 54 |
  | 3 | the master's CSS weights and box styles | | | 31 |

  - Round 2 cut thickness findings from 26 to 9 at each width.
  - Of the remaining 11 type findings in round 3, 9 sit at a size where the master's CSS uses a different weight than the reference. Those are master bugs the weight findings name.
  - The other 2 are card-5's 12 px code sample. The reference sets it in a mono stack, but the master renders it in Cal Sans UI: a master bug (advance −20.9%), not a font gap.
  - Separately, no free mono font fits the reference's mono stack. The font-unavailable finding names JetBrains Mono: stem −10%, advance −0.3%.
  - `tests/ui/fixtures/calcom_type.json` now also holds the round 2 card text, which passes stem and advance.

- **Text roles in `ui check`** (lead's item 5; `precision.text_roles`).
  - Inside each paired region, text is assigned to its innermost region and grouped by font size, within the type scale's 10%.
  - When a size has the same number of elements on both sides, they are paired in DOM order, and weight and letter-spacing are compared one to one: `card-1 (e3): 16px text 2 of 3: font-weight 600 vs reference 500`.
  - When the counts differ, because the copy has a different number of lines, the weights and letter-spacings used at that size are compared as sets: `16px text: font-weight 600 in the master; the reference uses 400, 500 at this size`.
  - Why not plain rank pairing: pairing across sizes by rank shifted every pair after one missing line. It produced 8 false findings per width on the good pricing master (e.g. 36 px against 18 px).
  - With size groups, the good pricing master shows 2 findings per width: its 12 px toggle text lacks the reference's +0.02em letter-spacing, which is real. The cal.com round 3 master shows 6–8 findings, all real weight mismatches in its CSS.
  - Font size is not compared per element; the type scale gates it.
- **Detail inventory** (`inventory.py`; the lead chose this over a finer SSIM). SSIM stays at 0.70 for layout-level mismatch.
  - Per paired region and width, from capture numbers only, it lists the region's visible details:
    - dividers and vertical rules: at most 2 px thick and at least 24 px long, painted or bordered;
    - short rules: thin painted marks under 24 px;
    - icons: svg and media up to 48 px (their insides are skipped);
    - dots and badges: painted boxes up to 24 px;
    - bordered boxes: borders up to 2 px;
    - controls: inputs, buttons and control roles.
  - Same-box duplicates (a wrapper and its content) count once. At most 150 items per side are kept.
  - Each reference item needs a master partner of the same kind within max(8 px, 3% of the region) on each axis and within 2 px in size (icons 4 px). Positions are relative to the region's box.
  - Leftovers are findings, at most 6 per region and width plus a count:
    - `divider missing at x=24, y=84 (352x2 px in the reference)`;
    - `icon moved 14 px right (reference x=24, y=24; master x=38, y=24)`;
    - `divider is 357x2 px, reference 352x2 px`;
    - `extra dot or badge at x=…`.
    A far item of another size is reported as missing plus extra, not as moved.
  - **Capture fix.** The border width used to be read only when the top border had a style, so a `border-bottom` divider was captured as no border. Each side now uses its own style. References captured before this fix should be captured again.
  - **Limit.** `bw` is the widest side, so a 1 px outline and a bottom-ruled row are both "bordered box".
  - **Tests.** The synthetic card, with its icon now an inline svg:
    - divider missing fails;
    - icon moved 320 px fails;
    - copy only passes.

    These are the cases SSIM scored 0.994 and 0.868. The fragile 0.693 test and the strict xfail are gone. `test_real_ssim_catches_a_gross_layout_change_without_any_text` (panel and block swap sides; 0.201, and 1.000 for the same page) keeps the limit tested without depending on the system font.
  - **Other findings on the recaptured references** (not from the inventory or the border fix; no new style findings came from `bw`):
    - Pricing: 18 font findings per width (Inter in the master is 6.8–7.7% wider than the site's `inter`, stem +7%). The old reference had no text styles, so these are measured for the first time. The 12 px letter-spacing role finding is the known real one.
    - cal.com: the text-role weight findings from B are new by code. Stem values moved by a few points (for example +18% to +15%), which is site drift.
  - **After the lead's decisions:**
    - A box-shadow ring with zero offsets and blur, up to 2 px, counts as a border. Capture schema 5 records each element's box-shadow `bs` (x, y, blur, spread) and `bsc` (colour), taken from the first visible ring, else the first visible layer.
    - A master control may pair with any reference element of the same box, whatever its tag.
    - Controls, bordered boxes and badges that contain text compare height and position, not width, because their width follows placeholder copy.
    - Painted, text-free boxes up to 48 px are `tile`s, with the icon tolerance (4 px).
    - Each capture records a capture code (`CAPTURE_CODE`, now 3), and `check` warns when the reference predates a measurement fix: border width from any side (f73be5f) and box-shadow rings. The warning says "recapture recommended" and does not fail the check.
    - On Pythons whose `html.parser` is quadratic on unclosed tags, the ui gates refuse HTML over 16 KB and the linearity test skips. Hostile input on 3.11.0 takes 0.6 s at 8 KB, 2.6 s at 16 KB, 10 s at 32 KB and 50 s at 64 KB. Measured with uv's builds: 3.11.13, 3.12.11 and 3.13.5 are slow; 3.11.14, 3.12.12 and 3.13.6 are linear. The global Python floor is unchanged.
    - **Proofs after the decisions**, with both references captured again with schema 5:
      - Pricing: 1 finding per width, the real one: plan-2's reference pill is bordered and the master's is filled. The control-width finding is gone. One recapture returned a different variant of the page (280 elements, other boxes); the next one matched the manifest again.
      - cal.com round 3: 40/49/46 at 1440/768/390, because ring-outlined boxes now count on the reference side.
        - Size differs: 7 per width (for example, ring boxes 5–9 px shorter than the master's bordered ones).
        - Moved: 10/11/14 (calendar dots and avatars).
        - Missing: 13/14/11 (ring-outlined tabs and panels the master draws without an outline).
        - Extra: 8/15/7.
        - Likely false: 2/2/7, where the kind differs at the same place (the reference paints a 32 px tile around an icon, the master draws a 32 px svg).
  - **Good proofs**, after both references were captured again with the fix:
    - **Pricing:** 2 findings per width.
      - Real: plan-2's reference pill has a 1 px border; the master fills it instead.
      - Copy width: plan-2's control is 65 px against 57 px, because its width follows its copy.
    - **cal.com round 3:** 37/40/36 findings at 1440/768/390 (uncapped).
      - 7/6/4 are technique: the reference outlines boxes with a box-shadow ring (`sh`, `bw=0`); the master uses a 1 px border.
      - 4 at 1440 are semantics: the master uses `<button>` where the reference draws a plain `div` with the same box.
      - The other 26/34/32 are real detail differences in the master's own calendar and avatars: available-day dots in other cells, two icons 69 and 139 px off, 14 px icons where the reference has 8×6 and 3×4, and extra tab controls.
    - Nothing was loosened. The lead decides whether rings count as borders and whether controls match by box.
- **Port DOM gates** (item 6; `portcheck.port_dom`).
  - On the rendered port, one `eval` returns counts and `data-ref` ids or tag names only:
    - `<main>` landmarks;
    - images without `alt`;
    - unlabelled form controls;
    - focusable elements;
    - whether a `:focus-visible` rule exists;
    - which elements show no visible change in computed style (outline, box-shadow, border colour, background, colour, underline) after being focused as a keyboard would focus them (`focus({focusVisible: true})`, up to 40 elements). The browser's default ring counts; `outline: none` with nothing in its place does not;
    - whether a rule that styles an element on this page animates or transitions;
    - whether a `prefers-reduced-motion` rule exists.
  - These become the a11y, focus and motion gates, next to overflow and contrast.
  - Reduced motion is read from the loaded stylesheet rules, not computed style: the anti-flake CSS sets animation and transition values to zero before anything is read. Token discipline and HTML parse read the master's files and run on the master only.
  - Motion counts only rules that match an element on the page. The first real run flagged create-next-app's home page `transition-colors`, which sits in the shared stylesheet but is not used by the preview route.
  - The pricing port passes all five gates (round 7, 0.00% diff).

### Part B: port
- **`sekure ui port <project> --run <run>`** (`port.py`).
  - **Detection.** It reads `package.json` (size-capped at 1 MB, parsed as data; `port` never runs project code, `port-check` does, with `--run-project` consent and secret-looking environment variables withheld unless `--keep-env`), the framework config, the Tailwind v3 config and the CSS entry. It recognises Next.js or Vite, with Tailwind v4, Tailwind v3 or plain CSS. Anything else exits 2.
  - **Output.** It writes into `<app dir or src>/sekure/` through `fsutil.safe_write`, which now also accepts bytes:
    - `theme.css` holds the master's tokens as `:root` variables. Port code that uses `var(--color-1)` therefore needs no changes.
    - On Tailwind v4, `theme.css` also gets an `@theme inline` block with aliases that cannot collide (`--color-cN`, `--text-tN`, `--spacing-sN`, `--radius-rN`, `--leading-lN`, `--font-fN`, `--shadow-shN`).
    - On Tailwind v3, `tailwind.theme.cjs` holds a `theme.extend` snippet.
    - The fetched font files and their licence go in `fonts/`.
    - On Next.js, `fonts.ts` loads them with `next/font/local`, exposing `--sekure-font-N`.
  - **No silent overwrite.** If `theme.css`, `fonts.ts`, `tailwind.theme.cjs` or a font file already exists with other content, `port` lists them, writes nothing and exits 2. `--force` overwrites them.
  - **Font placement.** `--font-N` reads `--sekure-font-N`, so the font class goes on `<html>`. Without fetched fonts, the family name with its generic fallback is used.
- **`sekure ui port-check <project> --run <run> --master <html> [--route /sekure-preview]`** (`portcheck.py`).
  - **Build and serve.** It builds with the project's own CLI (`next build`, then `next start -H 127.0.0.1 -p <free port>`; or `vite build` + `vite preview`), using an argv list, never a shell.
    - Timeouts: 600 s for the build, 120 s to become ready.
    - The server runs in its own session and its whole process group is stopped on exit.
    - A production build avoids the dev overlay and on-demand compile flakes.
  - **Pixel gate.** It renders the master and the port at each width and runs `agent-browser diff screenshot` on the root. At most 1% of pixels may differ (`PIXEL_LIMIT_PCT`). A size mismatch is a finding, not a crash. When the screenshots are identical, agent-browser writes no diff image, and the report says so.
  - **Per-region diff.** The red pixels of the diff image are counted inside each `data-ref` box, in a local canvas page.
  - **Boxes.** Every `data-ref` must be within 1 px on x, y, width and height (`BOX_PX`).
  - **Precision.** The Part A thickness and style checks run with the master as the reference. A port font that did not load (`wf = 0`) fails.
  - **Text elements.** Each text element is paired one to one, in reading order within its innermost region, and must match on size, weight, italic, measured thickness, letter-spacing, colour and position within 1 px.
    - Why this was added: in proof round 3, plan names one weight too heavy (600 instead of 500) changed only 0.05% of pixels, and the region's dominant 16 px style was still 400. That round passed until this check existed.
  - **Gates.** Overflow and contrast run on the port capture. The static gates read HTML and CSS files, so they run on the master only, and the report lists them as not run.
  - **Rounds.** Only finished rounds count toward the limit of 5. A failed build keeps its `server.log` for the next try.
- **Proof** (pricing master, run `20261208-032438-cc26d5`, fresh `create-next-app` in the scratchpad):
  - **Packages.** Next.js 16.5.1, React 19.3.1, Tailwind CSS 4.3.3 with `@tailwindcss/turbopack`, TypeScript 5.9.3. `node_modules` is 394 MB, most of it Next.js and its SWC binary.
  - **Port.** The components use only the generated utilities. The create-next-app globals, Geist and `antialiased` were removed.

  | Round | State | Diff % at 1440 / 768 / 390 | Result |
  |---|---|---|---|
  | 1 | first port | 0.00 / 0.00 / 0.00 | pass; byte-identical at 1440 |
  | 2 | control: `antialiased` put back | 2.26 / 3.14 / 2.67 | fail; all plans |
  | 3 | control: plan names `font-semibold` | 0.05 / 0.07 / 0.06 | pass: a gap |
  | 4 | same as round 3, with the text-element check | 0.05 / 0.07 / 0.06 | fail; `plan-N: text 1 (16px at 43,22): font-weight 600 vs master 500` |
  | 5 | controls reverted | 0.00 / 0.00 / 0.00 | pass |

## UI-2.5 as built
The user compared the UI-2 proofs by eye and found what the checks missed: toggle label colour, price suffix weight and size, body text brightness (pricing); card, avatar and video colours and the calendar pattern (cal.com). Plan: `docs/plans/2026-12-08-ui-2-5-inspect-and-fidelity.md`.

### A: inspector tools
- **`sekure ui inspect <run> --region <id|eN> [--width] [--at x,y] [--json]`** lists each paired element as have/want with a selector (nearest `data-ref` ancestor plus `:nth-child` steps) and suggested CSS, using a token name when a token is within ΔE 2.
- **`sekure ui pick <run> --at x,y | --region <id|eN> [--palette N]`** is an eyedropper and a region palette, read from the reference screenshot in a local canvas page. Regions are cut to their visible box (clipped by ancestors). Shares are of the whole area, not of the top buckets.
- **`sekure ui fixlist <run>`** lists every finding of the latest round as have/want with suggested CSS. `ui check` ends with `next: sekure ui fixlist <run>`.

### B: per-element fidelity (`inspector.py`, `palette.py`)
- **Position pairing replaces the set fallback.** The UI-2 check compared sets of (size, weight) per region, so "/unit" hid behind another 18/500 text. Now each text pairs greedily with the reference text whose centre is nearest (normalised to the region, at most 0.35), at a font size within 15%, each used once. Ties prefer salient boxes. Each pair must match:
  - colour as seen (blended over the backdrop and opacity), ΔE ≤ 3;
  - weight exactly; size within 0.5 px (the region type scale keeps its 10%); letter-spacing within 0.01em.
  - A text without a partner is a finding ("unpaired text"); 1x1 screen-reader texts are skipped.
- **Boxes.** Reference boxes that are painted, bordered or ringed, controls, svgs, media or with a background image pair by box (within 25%) with any non-text master box. Background and border colour must be within ΔE 3. A large unpaired painted box is a finding; small boxes, outlines, controls and 2 px rules stay with the inventory.
- **Font smoothing** is captured (schema 6, element key `sm`) and compared once per region. The user's "brighter and bolder" body copy was subpixel text against the reference's grayscale antialiasing, which draws light-on-dark text about a quarter thinner.
- **Deviation from the brief.** The brief said "/unit" was 600 against "/mo" at 400. The captures say both are 18/500; the visible difference was colour and smoothing, which the new checks catch.
- **Rendered size** (schema 7, key `sc`, found by the cal.com judge). The calendar is drawn at 0.46 scale; its computed sizes said 14 px while the screen showed 6.4 px, so round 5 passed with text twice as large. The capture now records the render scale (laid-out over rendered width; transforms and CSS zoom both show up there) and folds it into font size, line height and letter-spacing. `offsetWidth` is whole pixels, so a new ratio is taken only when the rendered width is more than 1 px from the parent's scale; otherwise narrow unscaled text read as 1.02-1.04 (36 px digits as 36.72).
- **Hidden layers.** Elements under an opacity-0 ancestor are skipped by the pairing and the inventory (cal.com's closed menus and hover overlays).
- **Media colours.** Each reference photo, video or avatar of at least 16 px (cut to its frame) is read as a palette (colours within ΔE 6 merged). Its top 3 colours with a share of 10% or more each need a colour within ΔE 10 covering 3% of the master's placeholder: the same box within 25% and the nearest centre. Master media colours go in custom properties, which the token gate allows.
- **Settle waits for media.** A recapture shot grey placeholders, because cal.com loads photos and the video only after scrolling. Settle now makes the section's images eager and waits, for at most 6 s, for them to decode and for videos to have a frame.
- **Widget pattern rule.** Clean-room now allows a widget's pattern (selected cells, start weekday, slot and row counts, day numbers in sequence), never its names, times or labels.
- **Report.** Every finding has a kind; `report["kinds"]` counts them and `ui check` prints "findings by kind". The round limit is 8 when the reference has more than 150 elements at any width, otherwise 5.
- **Regression tests from the user's examples** (`tests/ui/test_ui_user_examples.py`) use a fixture of the real pricing plan-2 numbers (`fixtures/pricing_plan2.json`, numbers only).

### C: judge checklist
The check zooms every region at the widest width (up to 12). The judge goes region by region with six have/want items: text colour and brightness, weight and size, fills and borders, media colours, details (icons, dots, badges), widget pattern.

### D: proof loops (2026-12-08)
Findings by kind per round.

| Run | Round | Total | Kinds |
|---|---|---|---|
| pricing `20261208-220050-8927d7` | 1 | 75 | type thickness 51, smoothing 9, text colour 6, letter-spacing 6, inventory 3 |
| | 2 | 18 | type thickness 12, inventory 6 |
| | 3 | 12 | type thickness 12 |
| | 4 (schema 7 recapture) | 12 | type thickness 12 |
| | 5 (recapture after the rounding fix) | 304 | not comparable: the live page changed from 3 plans (1086x633) to 4 (1278x597) during the session |
| cal.com `20261208-220911-27d089` | 1 | 668 | unpaired text 231, inventory 85, weight 77, size 75, text colour 55, type thickness 42, background 30, smoothing 27, media 18, unpaired box 12, region style 6, position 5, border colour 3, section height 2 |
| | 2 | 110 | inventory 41, size 20, text colour 12, weight 10, unpaired box 9, type thickness 6, unpaired text 5, density 3, spacing 3, gate tokens 1 |
| | 3 | 46 | inventory 15, background 12, text colour 6, unpaired text 4, size 2, weight 3, density 3, ssim 1 |
| | 4 | 6 | background 3, inventory 3 |
| | 5 | 0 | pass; the judge saw the calendar text twice too large, which led to the render-scale fix |
| | 6 (schema 7 recapture) | 17 | text colour 6, weight 6, inventory 3, gate tokens 2 |
| | 7, 8 | 0 | pass |
| verify `20261208-225000-ca1c0a` (copy of the run after the rounding fix and a recapture; not a refinement round) | 1 | 0 | pass |

- **Pricing stopped at round 4 of 8, not at a pass.** The only findings left were the font gap below, which no honest master change closes. A recapture for round 5 found a different live page (4 plans), so round 4 is the final comparable state; its reference capture is kept as `pricing25_capture_schema6.json` in the proof scratchpad.
- **Left over, pricing:** 16 px type is 2.1% narrower than the reference (limit 2%). The tokens step picks Inter Display; Inter Text is 7.7% wider. Closing it needs the brand font or the user's acceptance. Letter-spacing can't close it without breaking the 0.01em check. The price suffix matches in every number (18/500, colour, smoothing), but "/ unit" still reads a little heavier than "/mo": the font gap plus the extra space.
- **Left over, cal.com** (round limit reached; seen by the judge, not gated):
  - The 24 px avatar's warm face covers about 10% in small buckets under 10% each, so the media rule doesn't require it.
  - The third tool icon is dimmer in the reference; svg colours are not compared.
  - The orange status dot is a pseudo-element, which the capture doesn't see. The master draws it the same way, with a colour from `pick`.

## UI-2.6 as built
The user found two misses in cal.com round 8 that the checks passed: the 1 px separator between header and body in the workflow step cards, and the grey highlight bar on one code line. Plan: `docs/plans/2026-12-08-ui-2-6-structure-and-generality.md`. No rule is keyed to a site.

### Step 0: what the reference draws (numbers only)
- **Divider:** `box-shadow: inset 0 1px 0 0 rgba(255,255,255,.078)` on the step body. It is an inset shadow on a 1 px-thick box, which box pairing skipped, and offset shadows were not treated as edges.
- **Highlight bar:** a `span::before`, absolute at inset 0 inside the position-relative code line, 586x21.59, `rgba(255,255,255,.08)`. `elementsFromPoint` only returns the line, and the capture didn't see pseudo-elements.

### A: capture schema 8 (`CAPTURE_CODE` 6)
- **`sd`:** per-side borders, `[w, r, g, b, a]` x4, scaled by the render scale.
- **`sl`:** up to 3 box-shadow layers `[x, y, blur, spread, r, g, b, a, inset]`, sharp edges (blur ≤ 1 px) first.
- **Pseudo-elements:** a painted `::before`/`::after` (background, border, shadow or background image; never its `content`) is an element of its own right after its parent (`ps` 1 or 2), capped at 200 per capture.
  - An absolute or fixed one gets its box from the used insets against its containing block.
  - An in-flow one gets its parent's content box and `ap = 1`, because its place is a guess.
- **`tb`:** the text glyph box (union of Range client rects), used as a tight text mask.
- **Numbering:** `e<N>` stays the DOM node number. `capture.position()` and `node_number()` convert between node numbers and list positions, so manifests are unchanged.

### B: DOM edges (`lines.py`)
- **Segments:** each region's lines in region coordinates. They come from border sides, sharp shadow edges (offset or spread of 1–2 px, inside when inset, outside otherwise) and thin painted boxes (≤ 2.5 px, `<hr>` and pseudo-elements), at least 24 px long. Colour is as seen, blended over the backdrop.
- **Matching:** same orientation; position within max(4 px, 3%) of the region; length within 15%; nearest first. A colour cost of ΔE/200 breaks ties between lines a pixel apart. Matching is by place, not by "the same side of the paired box", so a divider drawn as a border can pair with one drawn as a shadow, pseudo-element or `<hr>`.
- **Findings (kind `edge`):** missing, colour as seen ΔE > 3, width off by > 0.5 px. Each comes with suggested CSS for the master element. A DOM line the master draws in another way, such as a gradient, is excused when the master's pixels have a line in that place.
- Text-holding boxes count as boxes, and thin boxes (≤ 2 px) and the region root stay out of box pairing (they are lines).
- **Inventory:** approximate boxes (`ap`) pair by kind and size, not by place.
- **Placement** (kind `position`; added after the mutation harness caught 0 of 6 nudges). A paired text or box is misplaced when both of these hold:
  - it sits more than 4 px off on its best-aligned anchor (start, centre or end) inside its nearest paired ancestor;
  - and, along the flow, it is more than 4 px off from where it sits after its previous paired neighbour (the gap on that axis; the tops for side-by-side neighbours).

  Copy of another length moves the next chip or token but keeps the gap, so it passes. A box above says nothing about the horizontal place, so across rows only the frame counts (a fix found by the held-out run). Inline boxes (they move with the copy) and approximate pseudo boxes are skipped. Offsets over 24 px are left to the inventory and region checks, because such a pair is likely two different elements. Placement is gated at the widest width only, like the pixel structures, because narrower widths reflow with the copy. At 768 and 390 the cal.com master has 6–7 px content-driven offsets, and pricing has a feature icon 11 px lower where its copy wraps.
  - The old inventory tests allowed an icon to drift by (11, 7) px. Whole-check findings now flag that as placement; the inventory's own tolerance is unchanged, and its tests read inventory findings only.
- **Box pairing:** a master control may pair with a plain reference box (only icons and media keep their own class). The reference drew a widget as a ringed `div` and the master as a `button`, so the box paired with a text 43 px away.

### C: pixel structures (`lines.py`, in the browser canvas)
- **What is read:** each paired region's crop, padded 3 px, at the widest width only. Text glyph boxes, icons and media are masked with 2 px of padding. **Each side is masked wherever either side is**, mapped through the region origins, so an image on one side can't shorten a line.
- **Edges:** an edge is a run of luminance steps between neighbouring rows (or columns) at least min(48 px, 40% of the region) long. Same-sign steps in neighbouring rows merge (antialiasing), and collinear pieces within 8 px join. A thin line is two opposite edges.
- **Hysteresis:** steps are collected at half the step on both sides, so an antialiased edge sums over the same rows. A reference edge needs a full step at its peak; a master edge needs half.
- **Matching:** each reference edge needs a master edge with the same orientation and sign, position within max(4 px, 3%), length within 15%, and contrast within a ratio of 1.6.
- **Findings (kind `structure`):** "structure missing: 1px lighter line …" when both edges of a line are absent, "structure missing: edge …" otherwise, and "structure contrast" for a weak or strong edge. They are shown in `fixlist` and in `inspect` under "lines and bands".
- **Calibration** (step in luminance levels 0–255; structure findings counted with the contrast ratio off and after de-duplication against DOM edge findings; pricing is the round-4 stored 3-plan screenshots and cal.com is round 8 recaptured at schema 8):

| Step | pricing structures ref/master, findings | cal.com r8 structure findings | cal.com matched contrast ratios > 1.4 |
|---|---|---|---|
| 2–2.5 | 34/34, 0 | – | – |
| 3 | 34/34, 0 | 3 | 34 (up to 5.3: real ring differences) |
| 4 | 34/34, 0 | 3 | 25 (up to 3.2) |
| **6** | 34/34, 0 | 3 missing: the band's two edges and the code block's under-edge (the divider's two pixel lines are named by its DOM `edge missing` findings and de-duplicated) | 19 (1.78–1.93: the opaque rings the user also saw) |
| 8 | 34/34, 0 | 3 | 19 |

  - The pricing control has no noise at any step down to 1: its largest matched contrast ratio is 1.17.
  - The divider is about 17 levels in one row, or 8.5 + 8.5 when antialiased over two. The band's edges are about 19 levels.
  - A step of 6 keeps both with a margin. Lower steps add only antialiasing pairs, with ratios up to 5.3 at a step of 3.
  - The contrast ratio of 1.6 sits between noise (≤ 1.17 on pricing, ≤ 1.44 on matched cal.com lines that are alike) and real differences (≥ 1.74).
- **Known limits:**
  - A capture without `tb` (schema ≤ 7) masks whole text elements. With shared masks, those boxes hide lines on both sides, so recapture old references.
  - A band drawn as a gradient in the master against a background in the reference gives a DOM background finding even when the pixels match.

### D: proof of generality (2026-12-09)
- **Fixtures** (`tests/ui/linepages.py`, `test_ui_lines.py`, real browser): one divider drawn six ways (border side, inset shadow, offset shadow, `::before`, gradient, `<hr>`) and one band drawn three ways (background, `::before`, gradient). Each is caught when missing from the master: by the pixel check always, and by the DOM check except for gradients. Any drawing method is accepted for any other. Identical pages give no findings.
- **Mutation harness** (`evals/ui_mutation.py`, a dev script; tests in `tests/ui/test_ui_mutation.py`).
  - It works on a copy of the run and adds one CSS rule per mutation to a copy of the master.
  - Every divider and band is tried, plus up to 6 per other kind (seed 7). Dividers are single-side edge groups: a border side, a sharp shadow edge, or a thin box or pseudo-element.
  - A mutation counts only when it changes pixels (more than 2 levels on at least 4 pixels, any width).
  - It is caught when a match finding the unmutated master lacks names its region or a region around it.

| Run | divider | band | border | background | text colour | fill colour | weight | shift | overall |
|---|---|---|---|---|---|---|---|---|---|
| cal.com, before placement | 5/5 | 2/2 | 6/6 | 6/6 | 6/6 | 5/6 | 5/6 | 0/6 | 35/43 (81.4%) |
| cal.com, with placement | 5/5 | 2/2 | 6/6 | 6/6 | 6/6 | 5/6 | 5/5 | 3/4 | 38/40 (95.0%) |
| cal.com, final code | 5/5 | 2/2 | 6/6 | 6/6 | 6/6 | 5/6 | 4/4 | 3/4 | 37/39 (94.9%) |
| held-out (Clerk), as measured | 4/4 | none | 4/4 | 2/5 | 3/3 | 6/6 | 4/4 | 1/3 | 24/29 (82.8%) |
| held-out after the fix it found (not a held-out rate) | 4/4 | none | 4/4 | 2/5 | 3/3 | 6/6 | 4/4 | 2/3 | 25/29 (86.2%) |

  - **Left over, cal.com:**
    - A 6 px nudge of a calendar cell drawn at 0.46 scale is 2.8 px on screen, below the 4 px limit.
    - A ΔE 5 change of a photo stand-in passes, because media placeholders are compared at ΔE 10 by design.
    - The last two cal.com runs differ in their denominator: one weight mutation changed pixels in one run and not the other. The first run also counted 61 changed pixels on mutations that should change nothing (a glyph icon, an inline box), so render noise reaches the changed-pixel test.
  - **Held-out:**
    - The four "dividers" are the cards' `0 1px 1px` drop-shadow layers, caught as region style. It is weak evidence for dividers, and the section has no band-shaped box.
    - The background misses are a 2%-alpha tile fill (ΔE about 1.6 as seen, under the ΔE 3 limit) and two avatar circles hidden under their photos (about 75 edge pixels).
    - The first held-out run found a placement bug: the gap to a neighbour in the row above excused a horizontal nudge. It is fixed (only the frame counts across rows).
    - The other shift miss is a header link whose placeholder is narrower: its centre lines up after a 6 px nudge. The best-anchor rule can't tell that apart from centred content.
- **Pricing false-positive control.** On the stored round-4 screenshots (3 plans; the live page now has 4), the pixel check finds 34 reference edges and 0 findings. The DOM edge check and placement find 0 at 1440 between the schema-6 reference capture and the round-4 master capture.
- **Held-out section:** Clerk's multi-tenancy block (`#b2b-saas`, 213 elements, light theme), picked after the checks were frozen, run `20261209-004350-fa13ce`.

| Round | Findings by kind |
|---|---|
| 1 | density 15, edge 33, font 1, gate contrast 24, inventory 17, media 9, position 9, size 10, ssim 2, structure 2, type thickness 32, unpaired text 30 |
| 2 | density 15, edge 22, font 1, inventory 9, media 9, size 3, ssim 2, structure 2, text colour 15, type thickness 30, unpaired text 18 |
| 3 | edge 6, font 1, gate contrast 9, inventory 15, region style 6, ssim 1, structure 1, text colour 24, type thickness 24 |
| 4 | font 1, ssim 1, text colour 24, type thickness 24 |
| 5 | font 1, text colour 24, type thickness 24 |

  Stopped at round 5 of 8. No master change closes what is left:
  - **The font:** the brand face is a commercial Suisse cut, and Golos Text is 7% heavier in stem. Closing it needs the brand files or the user's acceptance.
  - **The role tabs:** the reference draws them at #b7b8c2 on white (2:1), which the contrast gate refuses, so the master uses a darker grey.
  - **The selected tab's label:** captured as #b7b8c2 but seen as about #4a493f. Another layer draws over it, so the computed colour is not what is on screen. That is the same class of blind spot as the user's original two misses; not fixed, because it was found on held-out data.
  - Also seen: density and the contrast gate still count opacity-0 layers, such as the reference's closed organisation menu.
- **cal.com loop** (run `20261209-000000-ca126d`, continued from round 8 of the UI-2.5 run with a schema-8 recapture):

| Round | Findings by kind |
|---|---|
| 1 | background 3, edge 135, inventory 1, structure 28: both user misses found (the step-card divider as `edge missing` and as a 1 px lighter line; the code band as a background ΔE 8.0 and as two band edges) |
| 2 | edge 2, inventory 1, structure 19 |
| 3 | inventory 1, structure 9 |
| 4–5 | structure 19 then 6: the edge matching was reworked (edges one by one, shared masks, hysteresis) |
| 6 | 0: passes the checks |
| 7 (final code: placement, box classes) | 0: passes the checks |

  The master changed only through findings: translucent white edge rings and the top highlight, the step-body divider, the code block's three shadow layers, the code-line band, the separators between grouped buttons, and the inset ring on the tool group. The round-5 inventory finding was an approximate pseudo box (fixed in the checker, not the master).
