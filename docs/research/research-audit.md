# Installed plugin audit (2026-12-06)

Estimated always-on context today: ~20-30k tokens (rules ~2.8k, SessionStart injects ~3k, ~250 skill/command descriptions ~15-20k). Target for harness: <5k.

| Plugin | License | Verdict |
|---|---|---|
| superpowers 5.1.0 | MIT | PORT workflow core (brainstorm, plans, debugging, verification, TDD, review, worktrees, subagent-driven-dev) |
| everything-claude-code 1.8.0 | MIT | MOSTLY DROP (94 skills, 48 cmds, heavy hooks). Cherry-pick reviewer/security/planner agents, hook profiles, strategic-compact, verification-loop |
| context-mode 1.0.18 | Elastic 2.0 (not OSS) | Bundle as external dependency, do NOT vendor code; make routing opt-in (intrusive hooks) |
| tokeneconomizer 0.1.0 | MIT (microsoft/TokenEconomizer) | **Corrected 2026-12-06: KEEP and integrate.** The first audit missed its license and research backing (arXiv 2610.22732, measured 18–31% cost cut). It complements rather than overlaps; see the spec's integrations registry |
| codex 1.0.6 | Apache-2.0 | Keep as optional cross-model second opinion |
| claude-code-workflows (python/js/backend/security/...) | unclear | Port a few language skills; drop the rest |
| Strix skills | unclear | Collapse ~10 to 1-2; duplicated in ~/.claude/skills and ~/.agents/skills |
| graphify, unslop, apple-design | unclear | Keep as on-demand skills |

Conflicts: 6 overlapping code reviewers, ~5 TDD sources, ~5 security sources, 4 stacked context-saving hook systems (context-mode + rtk both rewrite Bash), competing "first-step" mandates (superpowers vs context-mode vs ECC rules), many Stop hooks adding latency.

## Correction (2026-12-06, from a live `init` event)
- The Strix skills in `~/.claude/skills` are symlinks to `~/.agents/skills`, and Claude Code loads each one once. Claude Code doesn't load `~/.agents/skills` at all (that's where the Cloudflare skills are), so nothing was double-loaded.
- Measured: 231 skills, 95 of them from everything-claude-code.
