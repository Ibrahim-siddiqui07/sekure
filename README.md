# Sekure

An agent harness that makes coding agents ship **clean, secure, low-slop code fast**, without burning tokens.

It's a Claude Code plugin with a portable core: the rules and skills also work in Codex, Gemini CLI and Cursor. Install it once and every project picks it up.

## What you get

- **Lean always-on rules.** About 1.7k tokens load every session: core engineering rules, skill descriptions and a short project block. A typical stack of plugins loads 20–30k. CI enforces the budget.
- **Skills that pick themselves.** The goal is that you never need to type a `/` command. Each of the 12 skills has a sharp "Use when… Not for…" trigger, `AGENTS.md` holds a routing table, and a keyword hint on each prompt tells the agent which skill to invoke. Every skill also ends by naming the next step (build → verify → review). In an early live check on sonnet, 3 of 3 matched prompts invoked the right skill after the hint was made explicit. That's a small sample; see Status.
- **Onboarding interview.** The first session in a repo asks what you care about most (security, speed, performance, readability, cost) and writes `.sekure/profile.toml`. That profile tunes review depth, panels, enabled skills and model choice.
- **Critical paths get the strongest model.** Auth, payments, crypto, secrets, migrations, infra, CI and agent config always get opus plus a security review. No preset can relax this.
- **4by1 panel.** For high-stakes decisions, a critic, an advocate and an independent reviewer work blind to each other, then an opus judge checks their claims against the code. It's there to counter agents' tendency to just agree with you.
- **Project memory.** `docs/brain/` is an Obsidian-compatible vault of decisions and gotchas, committed with the code.

## Install

```text
/plugin marketplace add Ibrahim-siddiqui07/sekure
/plugin install sekure@sekure
```

When you open a session in a repo that isn't configured yet, Sekure asks the agent to run the onboarding interview. You can also say "set up sekure". To install the external tools once per machine (gitleaks, semgrep, ruff, osv-scanner, SkillSpector, agent-browser, rtk):

```bash
sekure doctor                 # what's installed
sekure setup                  # show the install plan (nothing runs)
sekure setup --yes            # install, with pinned versions where the package manager allows
sekure setup --statusline     # offer the status line (shows the settings diff first)
```

Sekure reuses tools already on PATH (any version) and reuses your system Chrome instead of downloading Chromium; use `sekure browser <args>` to run agent-browser with it.

Requires Python ≥ 3.11 as `python3`. Sekure itself has no Python dependencies.

## Commands

| Command | What it does |
|---|---|
| `sekure detect` | Detect the stack and candidate critical paths |
| `sekure init --answers a.json [--apply]` | Write the project files. Shows a diff first and only writes with `--apply` |
| `sekure profile` | Show the effective profile (preset, overrides and invariants applied) |
| `sekure off` / `sekure on` | Pause or resume warnings and hints for this project. Hard blocks stay on |
| `sekure budget` | Check the always-on token budget |
| `sekure match "<prompt>"` | Show which skill a prompt routes to |

## Migrating from other plugins

`sekure migrate` moves you off overlapping plugins and rules in steps you can undo. It never deletes: plugins are disabled (they stay installed) and files move into a backup folder.

| Command | What it does |
|---|---|
| `sekure migrate plan` | Read-only. Lists every change, the always-on rule tokens saved, skills removed per plugin, and a `plan hash` of your `~/.claude/settings.json` |
| `sekure migrate apply --plan-hash <hash>` | Backs up to `~/.sekure/backups/<UTC timestamp>/`, then disables the listed plugins, archives `~/.claude/rules/`, and moves the Strix skills into the Sekure library. Refuses if `settings.json` changed since the plan |
| `sekure migrate restore <timestamp> [--force]` | Puts back the exact original `settings.json` and every moved path. Refuses to overwrite a path that now exists; `--force` sets it aside inside the backup instead |
| `sekure migrate list` | Lists backups |

Run `plan`, read it, then `apply` with the hash it printed. Your `~/.claude/CLAUDE.md` is never touched.

### Project-scoped skills

Skills moved into the library (the Strix pentest skills) stop loading everywhere. Turn them on only where you need them:

```
sekure skills list
sekure skills enable penetration-testing-with-strix
sekure skills disable penetration-testing-with-strix
```

`enable` links the skill into the project's `.claude/skills/` and adds that path to `.git/info/exclude`, so the personal link is never committed.

## Presets

`balanced` (default) · `ship-fast` · `fortress` · `perf-first` · `prototype` · `regulated`. Add your own in `~/.sekure/presets/<name>.toml` with `extends = "<preset>"`.

## Status

This is Phase 1 (Foundation). Later phases: migration off overlapping plugins → tiered security hooks → deterministic slop scanner → automatic 4by1 triggers and model routing → vault learning loop and integrations registry. The design is in [`docs/specs/`](docs/specs/), and the research behind every choice, with sources, is in [`docs/research/`](docs/research/).

Known limitations: the offline routing eval (precision 1.0, recall 0.96) uses prompts written by the skill author, and the live check covered only 6 prompts. A held-out live eval is still to do (see `docs/research/research-claude-code-facts.md`). CI has not run yet; it runs on the first push.

## Credits

Debugging, verification and TDD procedures are adapted from [obra/superpowers](https://github.com/obra/superpowers) (MIT); see [NOTICE.md](NOTICE.md). The design draws on Anthropic's "Don't build agents, build skills" talk, the OpenSSF guide for AI code assistants, OWASP, and the studies cited in `docs/research/`.

MIT licensed.
