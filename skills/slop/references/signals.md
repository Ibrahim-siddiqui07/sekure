# Slop signals (v1)

`sekure slop` runs existing linters plus a small comment scanner, then scores. Weights are uncalibrated.

| Signal | Tier | Python (ruff `--isolated`) | Notes |
|---|---|---|---|
| error-handling | A | `BLE001`, `S110`, `E722` | Broad or swallowed exceptions. Several rules on one line count once. |
| unused-code | A | `F401`, `F841` | Unused imports and variables. |
| undefined-name | A | `F821` | Often a hallucinated name. |
| stub | A | `PIE790` | Placeholder `pass` or `...`. |
| debug-output | A | `T201` | Not counted in tests or scripts (shebang or `__main__` guard). |
| unused-argument | B | `ARG` | Not counted in tests: pytest fixtures are injected by name. |
| commented-out-code | B | `ERA001` | |
| footgun | B | `B006`, `F403` | Mutable default argument, star import. |
| too-many-params | B | `PLR0913` | More than 5 parameters. |
| complexity | B | `C901` above 15 | Cyclomatic, not cognitive: ruff has no cognitive rule. |
| chat-residue | A | comment scanner | "rest of the code unchanged", "Here's the updated…", "as an AI". |
| narrating-comment | B | comment scanner | A one-line comment whose words all restate the code it labels. Unvalidated heuristic. |

## Scope

- Excluded: `.git`, `node_modules`, `.venv`/`venv`, `dist`, `build`, `__pycache__`, lockfiles, minified and generated files, anything git ignores, symlinks.
- `--diff BASE`: findings only on lines changed since BASE, plus untracked files. A complexity or parameter finding sits on the `def` line, so an edit inside a function body does not surface it.
- A missing tool means its signals are **not measured**, and the grade comes only from what ran.
