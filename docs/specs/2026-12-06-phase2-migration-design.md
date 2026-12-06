# Sekure Phase 2: Migration Design

- **Date:** 2026-12-06
- **Status:** Approved in conversation ("Sure sounds good"); pending written-spec review
- **Parent spec:** `2026-12-06-sekure-design.md` (decision D3: replace, keep the best parts)

## Goal
Move the user off overlapping plugins and rules. Each step is **staged, measured, and reversible**, so Sekure's lean core and auto-routing actually take effect. The previous setup loaded about 231 skill descriptions and about 20–30k always-on tokens.

## Decisions (from the brainstorm)
| # | Decision |
|---|---|
| M1 | **Staged with eval.** Stage 1 disables the clear overlaps only. Stage 2 is decided from measured before/after numbers |
| M2 | **`~/.claude/rules/` is archived**, not deleted. Two ideas missing from Sekure's core rules are ported: prefer immutability, and no hardcoded values (use constants/config). `~/.claude/CLAUDE.md` is never touched |
| M3 | **Personal skills are scoped, not deleted.** graphify, unslop and apple-design stay global. Strix skills become project-scoped. Cloudflare skills are untouched |

## Verified facts that shaped this
These come from the Claude Code `init` event of a live session on 2026-12-06:
- **231 skills loaded.** By plugin: everything-claude-code 95, python-development 16, superpowers 14, anthropic-skills 13, sekure 12, backend-development 9, firecrawl 8, cloud-infrastructure 8, codex 6, context-mode 6, security-scanning 5, javascript-typescript 4, stripe 3. There are also 32 unnamespaced skills (personal and built-in).
- **No skill loads twice.** The "duplicate" Strix skills in `~/.claude/skills` are symlinks to `~/.agents/skills`. This corrects the earlier audit.
- **Claude Code doesn't load `~/.agents/skills`** (the Cloudflare skills). Only other agents read it.
- **Built-in skills share names with Sekure skills** (`debug`, `verify`, `code-review`, `simplify`). Sekure's hints name `sekure:<skill>` explicitly, and the routing eval must check that the Sekure skill wins.

## Stage 1 scope
| Item | Action |
|---|---|
| everything-claude-code | Disable (`enabledPlugins` → false). It stays installed, so this is reversible |
| claude-code-workflows bundle: python-development, javascript-typescript, backend-development, cloud-infrastructure, security-scanning, comprehensive-review, full-stack-orchestration | Disable |
| superpowers, codex, firecrawl, stripe, TokenEconomizer, context-mode | Keep (Stage 2 decides) |
| `~/.claude/rules/` | Move to the backup folder |
| `~/.claude/skills/<strix symlinks>` | Move into the backup folder. A project gets them back when its profile asks (feature `pentest`), via symlinks in the project's `.claude/skills/` |
| graphify, unslop, apple-design, find-skills | Keep global |

## Commands
- `sekure migrate plan`: read-only. It prints every change, the before/after skill count and always-on token estimate, and a hash of the current `~/.claude/settings.json`.
- `sekure migrate apply --plan-hash <h>`: refuses if settings.json changed since the plan, is invalid JSON, or isn't a JSON object. It writes a backup to `~/.sekure/backups/<UTC timestamp>/` before changing anything. The backup holds `settings.json`, a manifest of every moved path with its original location, and the moved files themselves. Then it applies the changes using the same symlink-safe writes as Phase 1 (`fsutil.safe_write`, refusing symlinked targets).
- `sekure migrate restore <timestamp>`: puts back the exact original `settings.json` and moves every path back from the manifest. It refuses if a destination now exists with different content, unless `--force` is given.
- `sekure migrate list`: lists the available backups.

## Measurement (before vs after Stage 1)
1. **Skill count and description tokens** from a headless `init` event. The session uses `claude -p "ok" --output-format stream-json --verbose` with the user's real settings and model `haiku`, and reads only the `init` event.
2. **Always-on context estimate:** rules files, CLAUDE.md chain, and descriptions.
3. **Live routing eval.** About 20 held-out prompts, written by an independent agent that never sees the skill triggers, are run against a configured fixture repo on sonnet. The result reports Sekure skill hit rate and built-in name-collision wins.
4. **Compatibility check** of RTK + context-mode + TokenEconomizer:
   - run a fixture session with all three enabled
   - assert that Bash still runs
   - assert that the hooks produce no errors
   - assert that context-mode doesn't overwrite a project `CLAUDE.md` (it was seen doing so on 2026-12-06)

Results go to `docs/research/phase2-measurements.md`.

## Safety
- Migration touches only the user's own `~/.claude` config, never plugin code or project repos.
- Every mutating step is diff-first and needs explicit confirmation (`apply` takes the plan hash).
- It never deletes. Moves go into the backup folder.

## Testing
- Unit tests for the plan, apply and restore round-trip on a fake `~/.claude` (tmp HOME).
- Tests for hash mismatch, invalid JSON, symlinked targets, and restore conflicts.
- Restore equals byte-identical originals.
- ≥80% coverage. No test touches the real home directory; the autouse fixture enforces this.

## Out of scope for Phase 2
- Removing or uninstalling plugins (only disabling).
- Stage 2 changes, decided after measurement.
- Hard-block security hooks (Phase 3).
