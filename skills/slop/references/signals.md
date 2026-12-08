# Slop signals (v1)

`sekure slop` runs existing linters plus a small comment scanner, then scores. Weights are uncalibrated.

| Signal | Tier | Python (ruff `--isolated`) | TS/JS (Biome, Sekure's config) | Notes |
|---|---|---|---|---|
| swallowed-error | A | broad handler whose body only passes, continues, or returns nothing/a constant (`ast`, `S110`, `S112`) | empty `catch`, or one that only calls `console.*`, with no comment saying why | A narrow `except KeyError: pass` is not reported. |
| bare-except | A | `E722` | | Tier A on semantics (also catches `KeyboardInterrupt`/`SystemExit`), unmeasured. |
| broad-catch | B | `BLE001` on a handler that does real work (logging counts) | | Dropped where the handler swallows (counted once, as swallowed-error). |
| useless-catch | B | `TRY203` | `noUselessCatch` | Catch that only re-raises. |
| unused-code | A | `F401`, `F841` | `noUnusedVariables`, `noUnusedImports` | |
| undefined-name | A | `F821` | | Often a hallucinated name. |
| stub | A | `PIE790` | | Placeholder `pass` or `...`. |
| debug-output | A | `T201` | `noConsole` | Not counted in tests or scripts (shebang or `__main__` guard). |
| chat-residue | A | comment scanner | comment scanner | "rest of the code unchanged", "Here's the updated…", "as an AI". |
| unexplained-suppression | A | `noqa`, `type: ignore`, `pyright: ignore` with no reason | `eslint-disable` (reason after `--`), `@ts-ignore`, `@ts-expect-error`, `biome-ignore` (reason after `:`) with no reason | Say why on the same line. |
| file-suppression | B | `# ruff: noqa`, `# flake8: noqa`, `# mypy: ignore-errors`, top-of-file `# type: ignore` | `/* eslint-disable */` (no rule list), `@ts-nocheck`, `biome-ignore-all` | Silences a whole file. Counted even with a reason; without one it is unexplained-suppression (A). |
| unused-argument | B | `ARG` | `noUnusedFunctionParameters` | Python tests skipped: pytest fixtures are injected by name. |
| commented-out-code | B | `ERA001` | | |
| footgun | B | `B006`, `F403` | `noVar`, `noDoubleEquals` | |
| type-escape | B | | `noExplicitAny` | |
| shadowing | B | | `noShadow`, `noShadowRestrictedNames` | |
| too-many-params | B | `PLR0913` | | More than 5 parameters. |
| complexity | B | `C901` above 15 (cyclomatic) | `noExcessiveCognitiveComplexity` above 15 | Different metrics: Python and TS/JS grades are not directly comparable. |
| duplicated-block | B | 8-line windows (stdlib) | same | One finding per duplicated block. Test files left out. Not measured past 300,000 lines. |
| todo-marker | B (weight 0.25) | `TODO`, `FIXME`, `HACK`, `XXX` in a comment | same | |
| narrating-comment | B | comment scanner | comment scanner | Restates the code it labels, or step narration ("Step 1:", "Now we…", "Initialize the…"). Counted only in files with at least 3. |

## Scope

- Excluded: `.git`, `node_modules`, `.venv`/`venv`, `dist`, `build`, `__pycache__`, lockfiles, minified and generated files, anything git ignores, symlinks.
- `--ratchet BASE`: the gate. Exits 1 only when a changed or new file has more findings of a signal than at BASE (renames are followed; new files start at zero).
- `--diff BASE`: findings only on lines changed since BASE, plus untracked files. A complexity or parameter finding sits on the `def` line, so an edit inside a function body does not surface it.
- A missing tool means its signals are **not measured**, and the grade comes only from what ran.
