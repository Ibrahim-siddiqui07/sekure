# Phase 2 Stage 1 measurements (2026-12-06)

| | Before | After Stage 1 |
|---|---|---|
| Skills loaded at session start (headless `init` event, the user's real settings) | 231 | 73 |
| everything-claude-code skills | 95 | 0 |
| Global rules files (`~/.claude/rules`) | ~6.4k tokens | archived (0) |
| Plugins enabled | 14 | 6 (superpowers, context-mode, firecrawl, stripe, codex, tokeneconomizer) |

- **Backup:** `~/.sekure/backups/20261206T232706Z`. Undo with `sekure migrate restore 20261206T232706Z`.
- **Pre-apply check:** a full round trip (apply, then restore) on a copy of the real config was byte-identical. That covered 1,036 files and links, including modes and link targets.
- **Strix skills:** 9 skills are now in the Sekure library (`~/.sekure/library/skills`), each as an absolute link to the original under `~/.agents/skills`. They're enabled per project with `sekure skills enable <name>`.
- **Still to do (Stage 2):** the RTK + context-mode + TokenEconomizer compatibility check, and a decision on superpowers (14 skills, partly superseded by Sekure). Decide from a measured eval.

## Stage 2 measurements (2026-12-06)
- **Compatibility:** ran Sekure, RTK, context-mode, TokenEconomizer and the user's settings together in a fixture. All 5 Bash calls ran, with 0 hook errors and 0 tool errors. TokenEconomizer results are not valid yet: Claude Code is 2.1.296, below its supported 2.1.300–2.1.310.
- **context-mode writes into projects:** its SessionStart appended 63 lines (~900 tokens) of its routing rules to the fixture's `CLAUDE.md` without asking. No opt-out setting was found in `hooks/sessionstart.mjs` (v1.0.18).
- **Real-environment routing:** held-out set, user's full settings plus Sekure, sonnet, hint on. Accuracy 27/32 (0.84), versus 29/32 isolated. 0 wrong-skill picks.
- **Which plugins actually fired:** every one of the 23 first-skill calls went to `sekure:*`. **superpowers was invoked 0 times in 32 sessions.**
- **context-mode was used:** its `ctx_*` tools were called 28 times across the 32 sessions.
- **Misses:** build (csv export), verify (test suite + typecheck), browser (checkout promo), and research ×2. All were "no skill invoked".
