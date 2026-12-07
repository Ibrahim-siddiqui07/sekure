# Phase 4 v1: Slop Scanner — Implementation Plan

- **Spec:** `docs/specs/2026-12-06-sekure-design.md`, section "Phase 4: Slop scanner v1" and "Phase 4 v1 build decisions". Read both; this plan does not repeat them.
- **Background:** `docs/research/research-slop.md` sections 3–6 (signal list, tools, scoring).
- **Branch:** `feat/phase4-slop-scanner`. Runtime is Python ≥ 3.11 stdlib only (ruff and biome are external tools run by subprocess). Tests first. Commits `<type>: <description>`.
- **Suite:** `uv run --no-project --with pytest --with pytest-cov python -m pytest --cov=sekure --cov-fail-under=80`; budget: `python3 -I bin/sekure budget --agents-md sekure/templates/agents_core.md`.

## Shape
`sekure/slop/` package:
- `files.py`: which files to scan (paths given, or the repo; `git ls-files --cached --others --exclude-standard` when inside git, else a bounded walk with the exclude list), language by extension (`.py`; `.ts .tsx .js .jsx .mjs .cjs`), logical-line counting (Python via `tokenize`; TS/JS via a small comment-aware lexer).
- `diff.py`: `--diff BASE` → `{path: set(changed line numbers)}` from `git diff -U0 --no-color BASE --`, plus untracked files as fully changed. Renames and deleted files are handled. BASE is passed as one argv element after validation with `git rev-parse --verify --quiet BASE^{commit}`.
- `runners.py`: `run_ruff(paths) -> Result(findings | not_measured(reason))`, later `run_biome`. Subprocess with an argv list (no shell), `--` before paths, a timeout (60 s), and paths chunked so argv stays under the OS limit. Ruff's JSON gives code, filename, row. Map each rule to (signal, tier) in one table.
- `comments.py`: stdlib comment scanner: elision/chat residue (tier A) and narrating comments (tier B), for Python (`tokenize` COMMENT tokens) and TS/JS (the lexer from `files.py`). Linear time; add it to the ReDoS probe.
- `score.py`: findings + logical lines → per-signal density, weighted per-KLOC (A=1, B=0.5), floor 0.2 KLOC, grade A–E, "uncalibrated" label, coverage (what ran / not measured).
- `report.py`: human text (grade, weighted density, per-signal counts, top 10 hotspots `file:line signal message`, not-measured list) and `--json`.
- `cli.py`: `sekure slop [paths…] [--diff BASE] [--json]`; exit 0 always unless usage error (it's a report, not a gate; a `--fail-under GRADE` flag is fine to add if cheap).
- `deps.toml`: biome entry (increment 2) with pinned `tested_version`, install via npm or brew, license MIT/Apache-2.0.

## Tasks
1. **files + logical lines + excludes** with tests (generated/minified/lockfiles excluded; git-ignored files excluded; symlinks not followed out of the root).
2. **ruff runner** with a fake ruff (a script on PATH in tests that prints canned JSON) and one real-ruff integration test (skipped if ruff missing). Not measured when ruff is missing or exits with an error other than "findings found".
3. **comment scanner** with a positive/negative corpus (e.g. `# increment i` above `i += 1` is narrating; `# retry because the API rate-limits` is not; `// ... rest of the code unchanged` is residue; a string containing that text is not).
4. **score + report** with the stability tests: determinism, monotonicity, size invariance, floor behaviour, not-measured exclusion.
5. **diff mode** in a temp git repo: modified lines only, untracked new file fully counted, deleted file ignored, invalid BASE is a clean usage error.
6. **CLI wiring** + `skills/slop/SKILL.md` body: run `sekure slop --diff HEAD` (or paths), fix in the published order, rerun until the grade stops improving, then the rubric review for semantic slop (reinvented helpers, needless abstraction) which the scanner can't see. Keep the description and triggers unchanged; long procedure → `skills/slop/references/`.
7. **Increment 2, TS/JS via Biome:** install the pinned version, verify on it that `--config-path` with Sekure's config ignores a repo `biome.json`, how ignored paths behave, and the exact `--reporter=json` shape; then the runner + rule table (`noUselessCatch`, empty catch, `noUnusedVariables`, `noUnusedImports`, `noExplicitAny`, `noConsole`, `noExcessiveCognitiveComplexity` (this one is cognitive), `noShadowRestrictedNames`/shadowing if available, `noVar`, `noDoubleEquals`), with fakes in unit tests and one real integration test.
8. **Real-repo dry run:** run `sekure slop` on this repo and report grade + top hotspots in the final report (counts and file:line only).

## Review
One review pass after the builder, focused on subprocess argument handling (paths starting with `-`, huge path lists, BASE injection) and false positives in the comment scanner.
