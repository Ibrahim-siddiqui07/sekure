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
