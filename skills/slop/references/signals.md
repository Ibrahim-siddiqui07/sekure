# Slop signals (v1)

`sekure slop` runs existing linters plus a small comment scanner, then scores. Weights are uncalibrated.

| Signal | Tier | Python (ruff `--isolated`) | TS/JS (Biome, Sekure's config) | Notes |
|---|---|---|---|---|
| error-handling | A | `BLE001`, `S110`, `E722` | `noUselessCatch`, empty `catch` | Broad or swallowed exceptions. Several rules on one line count once. |
| unused-code | A | `F401`, `F841` | `noUnusedVariables`, `noUnusedImports` | |
| undefined-name | A | `F821` | | Often a hallucinated name. |
| stub | A | `PIE790` | | Placeholder `pass` or `...`. |
| debug-output | A | `T201` | `noConsole` | Not counted in tests or scripts (shebang or `__main__` guard). |
| chat-residue | A | comment scanner | comment scanner | "rest of the code unchanged", "Here's the updated…", "as an AI". |
| unexplained-suppression | A | `noqa`, `type: ignore`, `pyright: ignore` with no reason | `eslint-disable` (reason after `--`), `@ts-ignore`, `@ts-expect-error`, `biome-ignore` (reason after `:`) with no reason | Say why on the same line. |
| unused-argument | B | `ARG` | `noUnusedFunctionParameters` | Python tests skipped: pytest fixtures are injected by name. |
| commented-out-code | B | `ERA001` | | |
| footgun | B | `B006`, `F403` | `noVar`, `noDoubleEquals` | |
| type-escape | B | | `noExplicitAny` | |
| shadowing | B | | `noShadow`, `noShadowRestrictedNames` | |
| too-many-params | B | `PLR0913` | | More than 5 parameters. |
| complexity | B | `C901` above 15 (cyclomatic) | `noExcessiveCognitiveComplexity` above 15 | ruff has no cognitive rule. |
| duplicated-block | B | 8-line windows (stdlib) | same | One finding per duplicated block. Test files left out. Not measured past 300,000 lines. |
| todo-marker | B (weight 0.25) | `TODO`, `FIXME`, `HACK`, `XXX` in a comment | same | |
| narrating-comment | B | comment scanner | comment scanner | A one-line comment whose words all restate the code it labels. Unvalidated heuristic. |

## Scope

- Excluded: `.git`, `node_modules`, `.venv`/`venv`, `dist`, `build`, `__pycache__`, lockfiles, minified and generated files, anything git ignores, symlinks.
- `--ratchet BASE`: the gate. Exits 1 only when a changed or new file has more findings of a signal than at BASE (renames are followed; new files start at zero).
- `--diff BASE`: findings only on lines changed since BASE, plus untracked files. A complexity or parameter finding sits on the `def` line, so an edit inside a function body does not surface it.
- A missing tool means its signals are **not measured**, and the grade comes only from what ran.
