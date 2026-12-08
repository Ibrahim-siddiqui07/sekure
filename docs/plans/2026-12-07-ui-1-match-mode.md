# UI-1: Match Mode in HTML/CSS — Implementation Plan

- **Spec:** `docs/specs/2026-12-07-ui-pipeline-design.md`; read it first. This plan only splits it into tasks.
- **Branch:** `feat/ui-1-match`. Runtime code is Python ≥ 3.11 stdlib only. agent-browser is an external tool, already in `sekure/deps.toml` and used by `sekure/browser.py`. Tests first; commits `<type>: <description>`.
- **Suite:** `uv run --no-project --with pytest --with pytest-cov python -m pytest --cov=sekure --cov-fail-under=80`. Budget: `python3 -I bin/sekure budget --agents-md sekure/templates/agents_core.md`.

## Split of work
Sekure code does the deterministic parts: capture, tokens, gates, structural score. The agent does the creative parts, following the `ui` skill: write the master, look at screenshots, refine.

## Tasks
1. **`sekure/ui/browser.py`:** a thin argv-only wrapper over agent-browser (reuse `sekure/browser.py`). It runs its own named session, sets the viewport, opens a URL or `file://` path, injects the anti-flake CSS (animations and transitions off, caret hidden), emulates reduced motion, waits for `networkidle` and `document.fonts.ready`, takes screenshots (full page, or clipped to a selector), runs `eval`, and closes the session. Per-call timeouts. Unit tests fake agent-browser with a script on PATH; one real integration test is skipped when agent-browser is missing.
2. **`sekure/ui/capture.py`:** `capture(url, selector, widths=(1440, 768, 390))` → JSON under `sekure_home()/ui/<run-id>/`. The capture JS lives in one constant and returns **numbers and font-family names only**:
   - per visible element: box relative to the section root, colour, background, font size and weight, line height, letter spacing, padding, margin, gap, border radius, box shadow present (yes/no), display, column count of grid/flex rows;
   - capped at 2,000 elements.
   Three captures per width; pixels that differ between them become a mask; screenshots go next to the JSON. Never writes into the user's repo. Test the JS output shape on a local fixture page through the real agent-browser (skipped when missing), and the Python side against canned JSON.
3. **`sekure/ui/tokens.py`:** capture JSON → `tokens.css` (`:root{--color-*,--space-*,--text-*,--radius-*,--leading-*}`) plus `tokens.json`. Palette: merge near-identical colours (ΔE or simple RGB distance under a threshold), ordered by area. Type and space scales: cluster the observed values. Deterministic; tests on canned captures.
4. **`sekure/ui/gates.py`:** the quality gates from the spec, run on a master (HTML + CSS files, plus a capture of the master rendered at three widths).
   - **Overflow:** `scrollWidth > clientWidth` from eval.
   - **Token discipline:** parse the CSS text with a small linear tokenizer, never regex soup; any colour, length or font size not inside `var(--…)` (allowing `0`, `100%`, `auto`, and `1px` borders) is a finding.
   - **Landmarks, alt text and labels:** stdlib `html.parser`.
   - **Contrast:** WCAG formula from computed colours in the capture; text must reach 4.5:1 (3:1 for large text).
   - **`:focus-visible`:** present in the CSS.
   - **`@media (prefers-reduced-motion)`:** present when the CSS has animations or transitions.
   - **Parse:** the HTML parses cleanly.

   Each gate returns pass/fail plus `file:line` findings. Corpus tests per gate; linear-time probe on 64 KB adversarial CSS and HTML.
5. **`sekure/ui/match.py`:** the structural score. Input: the reference capture, the master capture, and `manifest.json` (`{"regions": [{"ref": "<selector in reference>", "id": "<data-ref value>"}]}`). Per width and per pair:
   - position delta and size delta as a % of the section's width and height;
   - the type scale (sorted distinct font sizes) compared by ratio;
   - spacing rhythm (gaps and paddings, clustered);
   - column count per row.

   Thresholds start uncalibrated and are named constants: position ≤ 2%, size ≤ 5%, type-scale ratio within 10%, column counts equal. The output gives a per-width pass/fail, the worst pairs, and a single 0–100 score for the report (the gate is pass/fail; the score is context only). Tests: identical captures pass, a shifted box fails at the right pair, a missing `data-ref` is a finding, and the result is deterministic.
6. **CLI:** `sekure ui capture <url> [--selector S]`, `sekure ui tokens <run>`, `sekure ui check <master.html> --run <run> [--manifest M] [--json]`. `check` captures the master itself and runs the gates plus match, then prints a compact report with the screenshot paths. Exit 0 when everything passes, 1 when a gate fails, 2 on a usage or tool error.
7. **Skill `skills/ui/`:** `SKILL.md` with a "Use when… Not for…" description, unique `metadata.triggers` (must not collide with `browser`: avoid "check the ui" and "screenshot"; use e.g. "match this design", "rebuild this section", "html master", "design pipeline"), a `Next:` handoff, and the loop procedure in `references/loop.md`:
   1. capture → tokens;
   2. write the master with `data-ref`s and a manifest;
   3. `sekure ui check`;
   4. look at the side-by-side images, downscaled to about 1000 px, and list taste issues separately from the score;
   5. refine; stop at all-pass or 5 rounds;
   6. report.

   Clean-room rules go in the skill too. The skill is **opt-in**: shipped in the library, not enabled by default, so it doesn't touch the always-on budget (check how `sekure skills enable` and `tests/test_content.py` treat library skills).
8. **Proof run (report only, no code):** pick one section of a SaaS landing page from the Saaspo gallery (saaspo.com), e.g. a pricing table or a feature grid. Run the full loop yourself as the agent, at most 5 rounds, with the master in a scratch dir under `/private/tmp/claude-501/s/711239235067/scratchpad/ui-proof/`. Report:
   - the reference URL and selector;
   - the per-round scores and gate results;
   - the final screenshots' paths;
   - judge notes, the time taken, and the number of images viewed.

   Do not commit any reference screenshots.
