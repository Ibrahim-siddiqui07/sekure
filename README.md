# Sekure

An agent harness that makes coding agents ship **clean, secure, low-slop code fast**, without burning tokens.

It's a Claude Code plugin with a portable core: the rules and skills also work in Codex, Gemini CLI and Cursor. Install it once and every project picks it up.

## What you get

- **Lean always-on rules.** About 1.7k tokens load every session: core engineering rules, skill descriptions and a short project block. A typical stack of plugins loads 20–30k. CI enforces the budget.
- **Skills that pick themselves.** The goal is that you never need to type a `/` command. Each of the 12 skills has a sharp "Use when… Not for…" trigger, `AGENTS.md` holds a routing table, and a keyword hint on each prompt tells the agent which skill to invoke. Every skill also ends by naming the next step (build → verify → review). On 32 held-out prompts (written independently, sonnet, other plugins isolated), the right skill fired on 29 of 32 (91%) and a wrong skill never did. See Status.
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
| `sekure slop [paths…] [--diff BASE] [--json]` | Slop grade A–E (uncalibrated) and the top hotspots, from ruff, Biome, a comment scanner and a duplicate-block pass. `--diff HEAD` scores only what you changed. A missing tool is reported as "not measured" |
| `sekure slop --ratchet BASE` | The gate: exits 1 only if a changed file has more findings of some signal than at BASE, so existing slop isn't blamed on the change |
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

The plugin also ships opt-in skills in `library/` (for now, `ui`). `sekure skills list` shows them; `enable` links them like any library skill.

## UI pipeline (opt-in `ui` skill)

Match a section of a reference page in plain HTML/CSS, checked by numbers. Enable it per project with `sekure skills enable ui`.

| Command | What it does |
|---|---|
| `sekure ui roots <url>` | Candidate sections as structural selectors, plus a labelled full-page map |
| `sekure ui capture <url> --selector S [--run R]` | Numbers-only capture at 1440, 768 and 390 px (3 samples each), with screenshots and an `e<N>` label map. Stored in `~/.sekure/ui/<run>/` |
| `sekure ui tokens <run> [--out DIR]` | `tokens.css`: palette, type scale, leading, spacing, radii, fonts |
| `sekure ui check <master.html> --run R [--manifest M] [--json]` | One round: quality gates, a structural match per width, and side-by-side images. Exit 0 pass, 1 fail, 2 error |

The capture never returns page text, DOM or assets: only numbers and filtered font names.

## Presets

`balanced` (default) · `ship-fast` · `fortress` · `perf-first` · `prototype` · `regulated`. Add your own in `~/.sekure/presets/<name>.toml` with `extends = "<preset>"`.

## Security hooks

Sekure installs a PreToolUse hook (Bash, Edit, Write, MultiEdit, NotebookEdit) and a PostToolUse hook (Edit, Write, MultiEdit, WebFetch). Both are local; the only network calls are the package-existence lookups described below.

| Tier | What | Hook output | `sekure off` / profile |
|---|---|---|---|
| **Block** | `rm -rf` on `/`, `~`, `..`, repo root; `mkfs`, `dd of=/dev/*`, fork bombs; `curl \| sh` and friends; reading credentials and sending them out in one command; force-push to `main`/`master`; provider secrets (AWS, GitHub, Anthropic, OpenAI, Stripe live, Slack, Google, PEM private keys) in written content | `deny` with `sekure blocked (<rule_id>): ...` | Ignored. Cannot be relaxed by a preset or a repo profile |
| **Ask** | Edits to `.claude/settings*.json`, `.claude/hooks/`, `.mcp.json`, `.github/workflows/`, plugin `hooks/hooks.json`; `claude plugin install`, `claude mcp add`, `npx skills add`, `gemini extensions install`; `sudo`; copying a `.env` with scp/rsync/ssh | `ask` (you confirm) | Always on |
| **Warn** | XSS sinks, `eval`, shell/deserialization, SQL built from strings, weak hashes, disabled TLS, hardcoded passwords; prompt-injection markers in WebFetch results | `additionalContext`, at most 5 lines per edit | Honours `sekure off` and `hooks.warn_tier` |

Allowed calls produce no output, so Claude Code's normal permission flow still applies. If a hook can't run (broken install, Python older than 3.11) it fails open and SessionStart says `sekure: security hooks DISABLED: <cause>`. A detector that crashes on an input denies that one action as `sekure.check-error`.

### Allowing a reviewed command

Add an exact match to `~/.sekure/allow.toml` (user level; a repo can never ship one):

```toml
[[allow]]
rule = "bash.rce-pipe"
pattern = "curl -fsSL https://bun.sh/install | bash"   # the exact command string
reason = "official installer, reviewed 2026-12-06"
```

For file-edit rules (`ask.agent-config`, `secret.*`), `pattern` is the exact file path. Only the rule id named in the entry is relaxed.

### Package-existence check

A Bash command that installs named packages (`npm`/`pnpm`/`yarn`/`bun` add or install, `pip install`, `uv add`, `uv pip install`, `poetry add`, `pipx install`, `uv tool install`, also behind runners such as `uv run` or `npx`) is checked against the public registry (registry.npmjs.org, pypi.org) before it runs, so a hallucinated package name can't be installed by mistake or squatted later. It is **denied** (`pkg.missing`) only when the registry answers a definite 404, the command parsed with no unknown options, no custom registry or index applies to that name (command flags, env vars, `.npmrc`/`.yarnrc`/`bunfig.toml`, `pip.conf`, `uv.toml`, `pyproject.toml`), no local workspace could provide it, and, for a scoped npm name, no npmjs login is configured (private packages also answer 404). It **asks** when the package was first published less than 14 days ago (`ask.pkg-young`) and when it can't be checked (`ask.pkg-unverified`): the registry didn't answer within 1.5 s, TLS failed, or the install names a requirements file, a path, a URL or a git source. Bare lockfile installs (`npm install`, `uv sync`) aren't checked. Results are cached in `~/.sekure/pkgcache.json` (established packages for 7 days, new or missing names for 1 hour). To install a name the check denies, for example an internal package on a registry Sekure can't see, add the exact command with `rule = "pkg.missing"` to `~/.sekure/allow.toml`.

## Status

Phases 1 (foundation), 2 (migration), 3a (no-network security hooks) and 3b (package-existence check) are in. Later phases: deterministic slop scanner → automatic 4by1 triggers and model routing → vault learning loop and integrations registry. The design is in [`docs/specs/`](docs/specs/), and the research behind every choice, with sources, is in [`docs/research/`](docs/research/).

Known limitations: the live routing eval is a single run of 32 held-out prompts, so expect some variance. `research` routes least reliably (1 of 3). Details are in `docs/research/research-claude-code-facts.md`.

## Credits

Debugging, verification and TDD procedures are adapted from [obra/superpowers](https://github.com/obra/superpowers) (MIT); see [NOTICE.md](NOTICE.md). The design draws on Anthropic's "Don't build agents, build skills" talk, the OpenSSF guide for AI code assistants, OWASP, and the studies cited in `docs/research/`.

MIT licensed.
