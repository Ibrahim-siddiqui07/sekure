---
name: slop
description: Use when asked for a slop score, to deslop or clean up AI-looking code, or to tidy or simplify code without changing behavior. Scores slop and fixes it. Not for bugs (use debug) or new features (use build).
metadata:
  triggers: "slop, slop score, deslop, ai slop, clean up, cleanup, tidy, simplify"
---

# slop

Run `sekure step slop`.

## 1. Score

- After an edit: `sekure slop --diff HEAD`. Only changed lines and untracked files count.
- Before calling it done: `sekure slop --ratchet HEAD` (or the branch point, e.g. `main`). It exits 1 only if a changed file now has more findings of some signal than at that commit, so slop that was already there is never blamed on you. Fix every line it lists.
- A path or the whole repo: `sekure slop [paths…]`. Add `--json` for machine-readable output.

The grade is **uncalibrated**: weighted findings per 1,000 logical lines (tier A = 1, tier B = 0.5; floor 200 lines). A ≤2, B ≤5, C ≤10, D ≤20, E >20. Each language is graded on its own lines; a language whose linter (ruff, Biome) didn't run shows **not measured**, never 0, and stays out of the overall grade. Say what was not measured when you report the grade. Signals and rules: [references/signals.md](references/signals.md).

## 2. Fix the hotspots, in this order

1. Delete dead code (unused imports, variables, arguments; commented-out code) and duplicated blocks (reuse the other copy).
2. Fix exception handling (broad or swallowed exceptions).
3. Remove chat residue and narrating comments. Keep comments that say *why*.
4. Simplify complex functions and long parameter lists.

Rerun `sekure slop --diff HEAD` after each pass. Stop when the grade stops improving. Don't game a finding: a `noqa` or an ignore needs a reason on the same line, or it counts as slop itself.

## 3. Review what the scanner can't see

| Signal | Looks like |
|---|---|
| Reinvented helper | a new function that duplicates an existing one |
| Duplicated logic | the same logic in several places, even when reworded |
| Needless abstraction | an interface with one implementation, a wrapper that only forwards |
| Impossible-state checks | null checks on values that can't be null |

Collapse needless abstraction and merge duplicates into the existing helper. Report these as `file:line` with a fix, separate from the grade.

Run the tests before and after; behavior must not change.

Score the quality of the code, never its authorship. Don't guess whether it was AI-written.

Next: use the `verify` skill.
