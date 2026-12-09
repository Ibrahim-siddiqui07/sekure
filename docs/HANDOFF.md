# Handoff: Sekure (2026-12-07)

Read this first in a new session. The repo is `~/Developer/agents/sekure` and is published at github.com/Ibrahim-siddiqui07/sekure. `main` is at 8c0359d (version 0.2.0) or later and CI is green.

## In flight (2026-12-09): read this first
- **Plugin 0.2.0 is published.** Plugin updates key on the version, so bump it in all five manifests when shipping (`tests/test_content.py::test_manifests_in_sync` checks them). The user has 0.2.0 installed.
- **Live trial with the user (match mode, HTML only).** Runs are in the real `~/.sekure/ui/`, masters in `~/Developer/ui-masters/`. Neither is in this repo.
  - **CodeRabbit "01 review" section:** run `20261209-032913-ec0493`, master `coderabbit-review/`, **at round 7 of 8**.
    - Every visible difference is fixed. Everything left comes from slides 2 and 3 of the reference's carousel, which are clipped out of view but still counted (bug A).
    - A scratch copy of round 8 shows only those findings.
    - **Save round 8 for after fix A.**
  - **CodeRabbit "Fast code. Faster chaos." section:** run `20261209-034224-b99242`, master `coderabbit-chaos/`, **at round 4 of 5**.
    - Text, layout and gates pass at every width, and 768 and 390 pass completely. The art is our own SVG: tiles, wires, bar and beam, anchored on the bar at 43%, with a pulse animation that is off under reduced motion.
    - Only 22 `structure` findings remain at 1440. They come from the animated canvas (bug B).
    - **Save round 5 for after fix B.**
  - Test master changes on a copy of the run (`HOME=<scratch> sekure ui check …`) so the user's round limit isn't used up.
- **Checker fixes in progress:** builder agent, worktree `../sekure-ui`, branch `fix/ui-clipped-content`. Briefs sent; not merged yet.
  - **A, clipped content:** an element whose box is entirely outside its clipping ancestors' visible box counts as hidden, like opacity-0 layers. Reuse `palette.visible_box`, with no schema bump. It applies to density, type scale and dominant style, thickness, pairing, unpaired items, inventory, edges, placement and media.
  - **B, animated canvas or video:**
    - Flag unstable replaced elements in the capture, and pick a deterministic frame (the page's poster or reduced-motion fallback, else the sample with the most ink).
    - Mask the pixel checks (structure, SSIM, palette) inside that element's box and on lines crossing out of it into text regions. Keep its box, size and position checks.
  - Both fixes: tests first with synthetic fixtures, nothing keyed to CodeRabbit, and before/after findings measured on scratch copies of the runs.
  - **Then:** verify (suite, budget, hygiene), merge, push and bump the version. Run the final rounds on both live runs, and show the user the side-by-sides.
- **User wishes not started yet:**
  - a second held-out site with highlight bands (Linear's diff panel was suggested);
  - the full stage animation for the chaos section (burst, then lining up into the beam), if the user wants it;
  - then UI-3.
- **Known, separate:** the CPython 3.12/3.14 `ast.parse` slowdown in slop (see item 5).

## Done
- **Phase 1 (Foundation):** core rules (`sekure/templates/agents_core.md`), 13 skills (including `plan`), 5 agents (scout plus the 4by1 panel), profiles and presets, onboarding (`sekure detect/init`), doctor/setup (reuses tools already on PATH and the system Chrome), status line, off switch, routing hint, and a CLI shim at `bin/sekure`. Always-on cost is about 1.9k tokens.
- **Phase 2 (Migration):** `sekure migrate plan|apply|restore|list --stage N` and the skill library `sekure skills enable|disable|list`.
  - Stage 1 is applied to the real `~/.claude`. Backup `20261206T232706Z`: 8 plugins disabled, `~/.claude/rules` archived, Strix skills moved to the library.
  - Stage 2 is applied. Backup `20261207T004038Z`: superpowers and context-mode disabled.
  - Active plugins now: sekure, firecrawl, stripe, codex, tokeneconomizer.
- **Phase 3a (Security hooks):** `sekure/security/*`, `hooks/pre_tool.py`, `hooks/post_tool.py`.
  - Block: remote-code pipes, destructive rm/find, credential exfiltration, force-push to main, provider secrets in edits.
  - Ask: agent-config writes, extension installs, sudo.
  - Warn: risky code patterns, prompt injection in WebFetch results.
  - Allow-list lives only at `$HOME/.sekure/allow.toml`. If the environment is broken the hooks fail open and SessionStart shows "DISABLED".
  - It passed an independent security review (padding/ReDoS and the SEKURE_HOME hole are fixed). A scan of ~35.5k real commands gave 0 denies and 25 asks.

## Evidence (in `docs/research/`)
- **Live routing on 32 held-out prompts:** 29/32 isolated and 27/32 in the real environment. No wrong skill was picked. `research` is the weak skill.
- **Hook semantics on 2.1.296:** deny, `onFailure`, and timeout behaviour are recorded in `research-claude-code-facts.md`.
- **Phase 2 measurements:** `phase2-measurements.md`. Skills seen at session start went from 231 to 73, and fell further after Stage 2.

## Open / next
1. **Phase 3b (package-existence check): merged into `main`.** The plan is `docs/plans/2026-12-06-phase3b-package-check.md`; the spec section is "3b design decisions" (deviations and known gaps included).
   - Three opus review rounds: (1) 1 high, 6 medium plus bypasses; (2) 5 more, mostly runner forms; (3) a chdir-across-runner regression and nesting caps that allowed. All are fixed and replayed by hand. The third pass found no other nesting bypass.
   - Deliberate 3a change: xargs value options now follow BSD and GNU. `xargs --max-lines 1 rm -rf /` is allowed (GNU runs `1`); `-J`, `--replace` and `-S`/`-R` with `-I` are stricter.
   - Test state: 2313 passed, coverage 96%, live network tests 8/8. Worst-case padded command through the real hook: 1.63 s (timeout 3 s).
   - Real-history scan (2026-12-07): 34,088 commands, 0 `pkg.*` denies, 0 package asks; 26 install commands naming 32 packages, all looked up within 1.5 s. The one name missing from PyPI was a local uv workspace member and was correctly skipped. The 3a counts were unchanged (1 `bash.rce-pipe` deny, 28 asks).
   - Live e2e (`claude -p`, haiku, `--plugin-dir`): `npm install --dry-run <random>` was denied with `pkg.missing`; `npm install --dry-run left-pad` ran.
   - Follow-up (3c): on-the-fly installs `npx <pkg>`, `uvx`, `pnpm dlx`, `bunx`, `uv run --with`. Real history has 957 `npx` runs against about 45 named installs.
2. **Known 3a gaps:**
   - Shell-function bodies are not parsed: `f(){ curl … | sh; }; f` gets past 3a and 3b. Also `echo "…" | sh`, `$SHELL -c`, `su -c`, `env -S`, and a command name taken from a variable.
   - `X=/; rm -rf $X` (no variable tracking).
   - The allow-list is ignored when the session cwd is `~`.
   - Latency tests can flake under heavy load.
3. **Research routing:** improve it (1 of 3). It needs a fresh held-out set, because the current one has already been seen.
4. **Phase 4 v1 (slop scanner): merged (cb23be8).** `sekure slop [paths] [--diff BASE | --ratchet BASE] [--json] [--fail-under G]`.
   - Runs ruff and Biome (pinned) with Sekure's own config, plus stdlib scanners for comments, suppressions, error handlers, TODO markers and duplicate blocks. Each language is graded A–E per KLOC on its own lines; bands are uncalibrated.
   - `--ratchet` is the gate: it fails only when a changed file got worse than BASE. It builds a temp index without git filters or fsmonitor, so a repo's git config runs nothing.
   - One independent review (11 findings) is fixed and replayed. 2665 tests pass. Sekure scores A (0.28 per KLOC).
   - Plan `docs/plans/2026-12-07-phase4-slop-scanner.md`; research `docs/research/research-slop-detection.md`; decisions in the main spec under "Phase 4 v1 build decisions".
   - Next (4b): Python cognitive complexity, reinvented-helper detector, test-integrity checks, per-rule hand-labelling to calibrate bands.
5. **UI pipeline (Phase 7, moved ahead of 5 and 6): UI-1 merged (8f04b07).** Spec `docs/specs/2026-12-07-ui-pipeline-design.md`, plan `docs/plans/2026-12-07-ui-1-match-mode.md`.
   - `sekure ui roots|capture|tokens|check`; opt-in skill in `library/ui/` (`sekure skills enable ui`).
   - Proof on one public SaaS landing-page section: score 100 and all gates passed after 5 rounds. The layout matched, but the result looks like a wireframe (generic placeholder widgets, fallback font).
   - **UI-1.5 merged (dbee74a):** a content-density gate fails box-only regions, a 16 px cap sits on top of the % limits, colours merge by perceptual ΔE, and a free font is matched (same family if it's free, else a look-alike) and loaded from the run dir. Proofs: the same section now reads as a designed section (97, pass), and a pricing-card section passed at 99, where the 16 px cap caught a 27 px height miss the UI-1 limits would have passed.
   - Known weak spots: a font chosen by name can be the wrong cut (check names against captured metrics), and the "rows" kind is satisfied by any list tag.
   - **UI-2 merged (f59a04d):** `sekure ui port` / `port-check` convert a master to Next or Vite with Tailwind v3/v4 or CSS variables, and gate the port at ≤ 1% pixel diff against the master, with per-region diff, one-to-one text checks and the accessibility gates on the rendered port.
     - Precision checks against the reference: stem-width thickness (6%), advance width (2%), weight and style; per-region styles; a detail inventory (rules, icons, dots, tiles, controls); blurred region SSIM (0.70, layout-level only).
     - Fonts come only from pinned official open-licence releases (SHA-256 per file) or Google Fonts, and are picked by measurement. The check reports `font-unavailable` and accepts a gap only with `--accept-font-gap`.
     - Running the project needs `--run-project`, and secret-looking env vars are withheld unless `--keep-env`. Existing theme or font files are not overwritten without `--force`.
     - An independent review found 2 medium issues (server leak on errors and SIGTERM; running project code without consent) plus download issues. All are fixed and replayed.
     - Proofs: the pricing port matched its master exactly (0.00%). cal.com picks Cal Sans UI by measurement (body stem +1.1%). Its remaining detail findings are real misses in the master.
     - Known: Pythons before 3.11.14, 3.12.12 and 3.13.6 have a quadratic HTMLParser, so the `ui` gates cap HTML at 16 KB there.
   - **UI-2.5 merged (dcbb696):** `sekure ui inspect` (have/want per element with suggested CSS), `ui pick` (eyedropper and region palette from the reference screenshot) and `ui fixlist`.
     - Per-element fidelity: texts pair by position (not as sets), with colour ΔE ≤ 3, exact weight, size within 0.5 px and letter-spacing within 0.01em. Boxes pair with background and border colour ΔE ≤ 3. Font smoothing and render scale (transforms and zoom) are captured (schema 7). Media placeholders must carry the reference's main colours.
     - Clean-room allows a widget's pattern (selected cells, start weekday, counts), never its labels. The judge goes region by region with a six-item checklist.
     - Proofs: cal.com passes (rounds 7 and 8 and a verify run). Pricing stops at a 2.1% font-width gap (limit 2%) that needs the brand font or the user's acceptance. Leftovers are listed in the spec's "UI-2.5 as built".
   - **UI-2.6 merged:** capture schema 8 records border sides, up to 3 shadow layers (with inset) and painted `::before`/`::after`. Lines and bands are checked through DOM edges plus a pixel-structure check (text and media masked). Placement of paired elements is checked too. `evals/ui_mutation.py` measures catch rates.
     - cal.com passes the checks, and both misses the user found by eye (the code-line bar and the step-card dividers) were found by the checks and fixed by the loop. Mutation catch rate: 94.9% (dividers 5/5, bands 2/2). Pricing: 0 new findings.
     - Held-out section from a new website (Clerk B2B): 82.8% catch rate. It stops at a font gap (commercial brand font) and a contrast-gate conflict. The held-out run also found a capture blind spot: text whose colour as seen differs from its computed colour because another layer draws over it. Not fixed yet. Next: a band-heavy second held-out.
   - **Known, slop:** on CPython 3.12 and 3.14 (3.14.5 included; 3.15 is fine), `ast.parse` is quadratic on long invalid f-string input (1 MB takes about 2.7 s), so `test_slop_comment_scanner_is_linear[slop.handlers.python]` fails locally on those versions. CI runs 3.11 and 3.13 and passes. Follow-up: cap or guard the handler parse on affected versions.
   - Next: UI-3 (polish and brief modes, plus the directions, brief-expansion and one-question steps from `docs/research/research-creativity-and-intent.md`) and UI-4 (extract a design system).
6. **Later phases:** 5 (automatic 4by1 triggers and model routing; also the deferred "starter prompts" and "prompt nudge" ideas), 6 (vault learning loop and integrations registry).
7. **User actions pending:**
   - Update the installed Sekure plugin so it gets the hooks: `/plugin marketplace update sekure`.
   - Run `claude update` (TokenEconomizer needs 2.1.300+; the machine is on 2.1.296), then `/tokeneconomizer:toolprune refresh-catalog`.
   - Optionally list the `CLAUDE.md` files that context-mode wrote its block into (for example `~/Developer/agents/CLAUDE.md`). Ask before editing any of them.

## Working rules learned this session
- **Test isolation:** tests must never touch the real `~/.claude` or `~/.sekure`. Use the autouse `isolated_home` fixture plus a monkeypatched HOME. The sandbox TMPDIR sits under `$HOME`, so bound root searches with a `.git` inside the test's tmp dir.
- **Live evals** use the user's Claude plan. Say the cost before running. Always save raw streams and count only `sekure:<skill>` (built-in `debug` and `verify` share names). Isolate with `--setting-sources project`.
- **zsh does not word-split `$VAR`.** Pass CLI flags as separate quoted arguments.
- **Builders** work in a git worktree when the main checkout is in use. Merge with `--ff-only` when possible.
- **Security-critical code** gets an independent opus review before merge, and the findings are replayed by hand.
- **Project notes:** status and decisions also go into the maintainer's private notes (outside this repo).
