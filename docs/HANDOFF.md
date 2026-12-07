# Handoff: Sekure (2026-12-07)

Read this first in a new session. The repo is `~/Developer/agents/sekure` and is published at github.com/Ibrahim-siddiqui07/sekure. `main` is at 903f75c or later and CI is green.

## Done
- **Phase 1 (Foundation):** core rules (`sekure/templates/agents_core.md`), 13 skills (including `plan`), 5 agents (scout plus the 4by1 panel), profiles and presets, onboarding (`sekure detect/init`), doctor/setup (reuses tools already on PATH and the system Chrome), status line, off switch, routing hint, and a CLI shim at `bin/sekure`. Always-on cost is about 1.9k tokens.
- **Phase 2 (Migration):** `sekure migrate plan|apply|restore|list --stage N` and the skill library `sekure skills enable|disable|list`.
  - Stage 1 is applied to the real `~/.claude`. Backup `20261206T232706Z`: 8 plugins disabled, `~/.claude/rules` archived, Strix skills moved to the library.
  - Stage 2 is applied. Backup `20261207T004038Z`: superpowers and context-mode disabled.
  - Active plugins now: sekure, firecrawl, stripe, codex, tokeneconomizer.
- **Phase 3a (Security hooks):** `sekure/security/*`, `hooks/pre_tool.py`, `hooks/post_tool.py`.
  - Block: remote-code pipes, destructive rm/find, credential exfiltration, force-push to main, provider secrets in edits.
  - Ask: agent-config writes, extension installs, sudo.
  - Warn: risky code patterns, prompt injection in WebFetch results.
  - Allow-list lives only at `$HOME/.sekure/allow.toml`. If the environment is broken the hooks fail open and SessionStart shows "DISABLED".
  - It passed an independent security review (padding/ReDoS and the SEKURE_HOME hole are fixed). A scan of ~35.5k real commands gave 0 denies and 25 asks.

## Evidence (in `docs/research/`)
- **Live routing on 32 held-out prompts:** 29/32 isolated and 27/32 in the real environment. No wrong skill was picked. `research` is the weak skill.
- **Hook semantics on 2.1.296:** deny, `onFailure`, and timeout behaviour are recorded in `research-claude-code-facts.md`.
- **Phase 2 measurements:** `phase2-measurements.md`. Skills seen at session start went from 231 to 73, and fell further after Stage 2.

## Open / next
1. **Phase 3b (package-existence check): built and reviewed, NOT merged.** Branch `feat/phase3b-package-check`, worktree `~/Developer/agents/sekure-3b`. The plan is `docs/plans/2026-12-06-phase3b-package-check.md`; the spec section is "3b design decisions" (deviations and known gaps included).
   - Three opus review rounds: (1) 1 high, 6 medium plus bypasses; (2) 5 more, mostly runner forms; (3) a chdir-across-runner regression and nesting caps that allowed. All are fixed and replayed by hand (replay scripts were in the session scratchpad). The third pass found no other nesting bypass.
   - Deliberate 3a change: xargs value options now follow BSD and GNU. `xargs --max-lines 1 rm -rf /` is allowed (GNU runs `1`); `-J`, `--replace` and `-S`/`-R` with `-I` are stricter.
   - Test state: 2313 passed, coverage 96%, live network tests 8/8. Worst-case padded command through the real hook: 1.63 s (timeout 3 s).
   - **Merge gates (user):** (a) the real-history scan, `SEKURE_REAL_COMMANDS=1 uv run --no-project --with pytest python -m pytest tests/security/test_real_commands.py -s` in the worktree. Subagents were denied reading transcripts, so the user runs it or explicitly waives it. Any `deny:pkg.missing` count above 0 must be triaged; `pkg.missing` is counted, not asserted. (b) The live `claude -p` e2e (planted `npm install <random>` is denied, `npm install left-pad` runs), which needs cost approval.
   - Follow-up (3c): on-the-fly installs `npx <pkg>`, `uvx`, `pnpm dlx`, `bunx`, `uv run --with`. Real history has 957 `npx` runs against about 45 named installs.
2. **Known 3a gaps:**
   - Shell-function bodies are not parsed: `f(){ curl … | sh; }; f` gets past 3a and 3b. Also `echo "…" | sh`, `$SHELL -c`, `su -c`, `env -S`, and a command name taken from a variable.
   - `X=/; rm -rf $X` (no variable tracking).
   - The allow-list is ignored when the session cwd is `~`.
   - Latency tests can flake under heavy load.
3. **Research routing:** improve it (1 of 3). It needs a fresh held-out set, because the current one has already been seen.
4. **Later phases:** 4 (deterministic slop scanner, TS/Python), 5 (automatic 4by1 triggers and model routing), 6 (vault learning loop and integrations registry), 7 (skill packs, frontend first).
5. **User actions pending:**
   - Update the installed Sekure plugin so it gets the hooks: `/plugin marketplace update sekure`.
   - Run `claude update` (TokenEconomizer needs 2.1.300+; the machine is on 2.1.296), then `/tokeneconomizer:toolprune refresh-catalog`.
   - Optionally list the `CLAUDE.md` files that context-mode wrote its block into (for example `~/Developer/agents/CLAUDE.md`). Ask before editing any of them.

## Working rules learned this session
- **Test isolation:** tests must never touch the real `~/.claude` or `~/.sekure`. Use the autouse `isolated_home` fixture plus a monkeypatched HOME. The sandbox TMPDIR sits under `$HOME`, so bound root searches with a `.git` inside the test's tmp dir.
- **Live evals** use the user's Claude plan. Say the cost before running. Always save raw streams and count only `sekure:<skill>` (built-in `debug` and `verify` share names). Isolate with `--setting-sources project`.
- **zsh does not word-split `$VAR`.** Pass CLI flags as separate quoted arguments.
- **Builders** work in a git worktree when the main checkout is in use. Merge with `--ff-only` when possible.
- **Security-critical code** gets an independent opus review before merge, and the findings are replayed by hand.
- **Vault:** status goes into `~/Caspian/Core/Projects/Sekure.md` as dated sections, and decisions go into `Decisions/`.
