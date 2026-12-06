---
name: slop
description: Use when asked for a slop score, to deslop or clean up AI-looking code, or to tidy or simplify code without changing behavior. Scores slop and fixes it. Not for bugs (use debug) or new features (use build).
metadata:
  triggers: "slop, slop score, deslop, ai slop, clean up, cleanup, tidy, simplify"
---

# slop

Run `sekure step slop`.

Phase 1 is **rubric-only**. The deterministic scanner (`sekure slop`) arrives in Phase 4. Report the result as "rubric score (uncalibrated)".

Count issues per file and normalize per 1,000 lines:

| Signal | Looks like |
|---|---|
| Swallowed or broad exceptions | `except Exception: pass`, an empty `catch {}` |
| Unused code | dead functions, unused imports, variables or params |
| Narrating comments | `# increment i`, comments that restate the code |
| Reinvented helper | a new function that duplicates an existing one |
| Impossible-state checks | null checks on values that can't be null |
| Needless abstraction | an interface with one implementation, a wrapper that only forwards |
| Complexity | a function with cognitive complexity above 15 |
| Duplicated logic | the same logic in several places, even when reworded |

**Grade** (uncalibrated): A ≤2 issues per KLOC, B ≤5, C ≤10, D ≤20, E >20. Report the grade, then the top issues as `file:line` with a fix.

**Fix in this order:**
1. Delete dead code.
2. Collapse needless abstraction.
3. Fix exception handling.
4. Remove narrating comments.
5. Merge duplicates into the existing helper.

Run the tests before and after; behavior must not change.

Score the quality of the code, never its authorship. Don't guess whether it was AI-written.

Next: use the `verify` skill.
