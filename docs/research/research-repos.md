# Research: agent harness repos, SkillSpector, plugin format (as of 2026-12-06)

All star counts / dates from `gh api` / `gh repo view` run 2026-12-06. Items marked [UNVERIFIED] were not confirmed from a primary source.

## 1. NVIDIA/SkillSpector  (https://github.com/NVIDIA/SkillSpector)
- What: "Security scanner for AI agent skills" (Python CLI). Answers "is this skill safe to install?". Part of the "NVIDIA Verified Skills pipeline" (scan, evaluate, sign skills before publication to https://github.com/NVIDIA/skills).
- Stats: Apache-2.0, ~28,976 stars, last push 2026-12-04, Python 3.12/3.13. Maturity: active, but README says "Once a release is available on PyPI" -> PyPI release may not exist yet [UNVERIFIED: did not check pypi.org/project/skillspector]. I did not read release list output successfully; treat as pre-1.0.
- How it works: two-stage analysis, fast static analysis (71 patterns in 17 categories: prompt injection, data exfiltration, privilege escalation, supply chain, excessive agency, system prompt leakage, memory poisoning, tool misuse, rogue agent, anti-refusal, trigger abuse, AST dangerous code, taint tracking, YARA signatures, MCP least-privilege (LP1-4), MCP tool-poisoning (TP1-4)) plus OPTIONAL LLM semantic evaluation (`--no-llm` disables; LLM needs `SKILLSPECTOR_PROVIDER` + e.g. ANTHROPIC_API_KEY). SC4 queries OSV.dev for dependency CVEs. Risk score 0-100 + severity + recommendation. Baseline/suppression file for false positives.
- Inputs: git repo, URL, zip, directory, single file; `--recursive` for collections; `--fail-on-incomplete` to fail CI on partial scans; ingest caps 100 MiB / 10k zip members (fail-closed).
- Outputs: terminal, JSON, Markdown, SARIF (`--format sarif --output report.sarif`; repeatable `--report FORMAT=PATH`).
- Install: `uv tool install --python 3.13 git+https://github.com/NVIDIA/skillspector.git` (works before PyPI); `pip install skillspector` once on PyPI; optional `[mcp]` extra for `skillspector mcp`; Docker (build locally from Dockerfile, no published image seen). Pi and OpenCode extensions exist (docs/PI_EXTENSION.md, OPENCODE_EXTENSION.md). No Claude Code plugin found in README [UNVERIFIED beyond README].
- Hosted guide: https://docs.nvidia.com/skills/scanning-agent-skills (not fetched).
- Basic usage: `skillspector scan ./my-skill/ --no-llm`.
- Exact exit-code semantics for severity gating: NOT verified (README grep showed `--fail-on-incomplete` and exit code 2 for a transitive-deny-prefix error only). Check `skillspector scan --help` before wiring CI.
- Harness integration ideas:
  1. Gate: a `/vet-skill <path|url>` command or script that runs `skillspector scan X --no-llm --format json` before copying any third-party skill into the harness repo.
  2. CI: GitHub Action on PRs touching `skills/**`: install via uv, `scan ./skills --recursive --no-llm --format sarif`, upload SARIF to code scanning; also scan own skills (eating own dogfood).
  3. Pre-commit hook for vendored skills. Keep static-only (`--no-llm`) in CI to avoid API cost/secrets; run LLM mode manually for new third-party imports.
  4. Caveat: it flags patterns like "ignore previous instructions" which your own anti-slop rules may resemble; use the baseline file.

## 2. Leading harness / config repos (stars from gh, 2026-12-06)

| Repo | Stars | Last push | License | Notes |
|---|---|---|---|---|
| obra/superpowers | 333,851 | 2026-11-28 | MIT | Skills framework + methodology. v7.0.2 |
| affaan-m/everything-claude-code (now ECC) | 317,666 | 2026-12-01 | MIT | Kitchen-sink harness |
| multica-ai/andrej-karpathy-skills | 238,978 | 2026-04-20 | none declared (API returned empty) | Single 2.3 KB CLAUDE.md |
| anthropics/skills | 205,110 | 2026-12-04 | mixed: "many skills Apache 2.0" per README; repo-level license null; docx/pdf/pptx/xlsx described as open source (Apache 2.0) in README; per-skill LICENSE.txt | Official examples + spec |
| anthropics/claude-code | 158,340 | 2026-12-06 | proprietary (not checked) | Includes plugins dir [UNVERIFIED contents] |
| github/spec-kit | 154,157 | 2026-12-04 | not checked | spec-driven dev |
| Leonxlnx/taste-skill | 126,374 | 2026-12-04 | MIT | UI "taste", not on-topic |
| addyosmani/agent-skills | 123,049 | 2026-12-03 | MIT | "Production-grade engineering skills" |
| cloudflare/security-audit-skill | 82,769 | 2026-09-14 | MIT | Multi-phase security audit with verified findings |
| hesreallyhim/awesome-claude-code | 59,509 | 2026-12-06 | NOASSERTION (custom) | Curated list |
| anthropics/claude-plugins-official | 49,295 | 2026-12-06 | not checked | Anthropic-managed plugin directory |
| wshobson/agents | 43,280 | 2026-12-02 | MIT | Many plugins/subagents (you already have its plugins installed) |
| PatrickJS/awesome-cursorrules | 41,214 | 2026-05-30 | not checked | Cursor rules collection (stale-ish) |
| agentsmd/agents.md | 25,888 | 2026-09-10 | not checked | The AGENTS.md spec/site |
| openai/skills | 29,349 | 2026-10-28 | none declared | Codex skills catalog |
| NVIDIA/skills | 4,368 | 2026-12-05 | Apache-2.0 | Verified-skills catalog |

Star numbers look inflated vs. 2025 norms but are what the API returned; could not verify authenticity.

### obra/superpowers (MIT) https://github.com/obra/superpowers
- Structure: `skills/` (brainstorming, writing-plans, executing-plans, test-driven-development, systematic-debugging, verification-before-completion, requesting/receiving-code-review, subagent-driven-development, dispatching-parallel-agents, using-git-worktrees, finishing-a-development-branch, writing-skills, using-superpowers, diagnosing-superpowers), `hooks/` (SessionStart hook only, matcher `startup|clear|compact`, injects using-superpowers), `.claude-plugin/{plugin.json,marketplace.json}`, plus manifests for codex, cursor, gemini, opencode, pi, kimi, devin, hermes, antigravity (single repo, many agent targets). AGENTS.md 9.9 KB, GEMINI.md.
- Always-loaded: session-start hook injects using-superpowers (SKILL.md 3.2 KB ~ 800 tokens) + ~15 skill descriptions. Small footprint; distinctive "Red Flags / rationalization" tables, mandatory skill check before any response.
- Distinct: verification-before-completion (evidence before claims), systematic-debugging, TDD skill; the cross-agent packaging pattern is the best template for a portable harness.

### affaan-m/ECC (MIT) https://github.com/affaan-m/everything-claude-code
- Structure: 328 skills, 72 agents, 99 commands, 23 rules dirs (per-language: common, python, typescript, golang, swift, ...), 8 hooks, manifests for ~20 agent tools, install.sh, ecc2, dashboards. CLAUDE.md 4.4 KB, AGENTS.md 13.3 KB.
- Good: language-specific rules layout (`rules/common` + `rules/<lang>`), hooks, security guide, "prompt defense baseline" block, selective install via manifests.
- Bad for your goals: huge surface; loading everything bloats context (the user already has ECC plugin installed, ~80 skills listed). Cherry-pick, don't wholesale adopt. Quality uneven [judgment, not measured].
- Your ~/.claude/rules/common/*.md appear to be derived from ECC rules.

### anthropics/skills https://github.com/anthropics/skills
- Reference for SKILL.md format; `spec/agent-skills-spec.md`, `template/`, `.claude-plugin/marketplace.json` (plugins `document-skills`, `example-skills`, `claude-api`, ... each listing `skills` paths with `source: "./"`, `strict: false`). Notables: skill-creator, frontend-design (10 KB), mcp-builder, webapp-testing. Licenses vary per skill; check each LICENSE.txt. docx/pdf/pptx/xlsx: README says Apache 2.0 ("open source") [earlier public versions were source-available; verify per-skill LICENSE.txt before copying].

### multica-ai/andrej-karpathy-skills (license not declared => cannot legally copy verbatim; re-write own)
- 2.3 KB CLAUDE.md, 4 principles: Think Before Coding, Simplicity First, Surgical Changes, Goal-Driven Execution. Tiny always-loaded cost, directly attacks AI slop (over-engineering, drive-by edits). Strongest ratio of value/tokens. Write your own version of these ideas.

### addyosmani/agent-skills (MIT)
- 20+ skills: code-review-and-quality, code-simplification, security-and-hardening, source-driven-development, doubt-driven-development, context-engineering, incremental-implementation, spec-driven-development, etc.; has `evals/`, `agents/`, `commands/`, `hooks/`, AGENTS.md + CLAUDE.md, codex/gemini/opencode manifests. Good source for quality/security/simplification skills.

### cloudflare/security-audit-skill (MIT)
- Multi-phase security audit with independently verified, machine-readable findings. Candidate for a /security-audit skill. [Contents not inspected.]

### AGENTS.md standard https://agents.md , https://github.com/agentsmd/agents.md
- "README for agents"; plain Markdown, no required schema. Site lists support: Codex, Jules, Factory, Aider, goose, opencode, Zed, Warp, VS Code (Copilot), Devin, Junie, Amp, Cursor, RooCode, Gemini CLI (needs settings to read it, per its docs link; not verified), and more.
- Claude Code: reads AGENTS.md directly when no CLAUDE.md exists (v2.1.277+); if CLAUDE.md exists it reads only CLAUDE.md -> put `@AGENTS.md` import in CLAUDE.md (https://code.claude.com/docs/en/memory). Docs: target <200 lines per CLAUDE.md; imports don't reduce context cost; CLAUDE.md is context not enforcement (use hooks to enforce).

### Cursor rules collections
- PatrickJS/awesome-cursorrules (41k, stale since 2026-05), sanjeed5/awesome-cursor-rules-mdc (3.6k). Low value for this harness; Cursor now reads AGENTS.md and `.cursor/rules`. [Cursor skills support unverified].

### awesome-claude-code (hesreallyhim) 
- Discovery list only; license NOASSERTION, don't copy content. Use for finding hooks/status lines.

## 3. Plugin / marketplace / skills format
Sources: https://code.claude.com/docs/en/plugin-marketplaces , https://code.claude.com/docs/en/memory , https://agentskills.io/specification

- Marketplace = git repo with `.claude-plugin/marketplace.json`: top-level `name` (must be unique per user; pick something distinctive), `owner`, `plugins[]`. Each entry: `name`, `source` (relative path `./plugins/x`, `{source:"github",repo:"o/r"}`, `git-subdir`, `url`, `archive`, `npm`, `command`; can pin `ref`/`sha`), `description`, optional plugin.json overrides, `strict`.
- Publish from personal GitHub repo: push repo; users run `claude plugin marketplace add <owner>/<repo>` (or `/plugin marketplace add`), then `/plugin install <plugin>@<marketplace-name>`. Private repos work with git auth. Doc pages: /docs/en/plugins/host-marketplace, marketplace-reference, manifest-reference (not fetched in full).
- Plugin dir (superpowers is a working example): `.claude-plugin/plugin.json` (name, description, version, author, homepage, repository, license, keywords), `skills/<name>/SKILL.md`, `agents/*.md`, `commands/*.md`, `hooks/hooks.json` (uses `${CLAUDE_PLUGIN_ROOT}`), `.mcp.json`. Relative-path plugin in the same repo as marketplace is simplest (single repo: `marketplace.json` + `plugins/<name>/` or `source: "./"`).
- Agent Skills open standard (agentskills.io): dir with required SKILL.md; frontmatter `name` (<=64, lowercase/digits/hyphens, must equal dir name), `description` (<=1024, what + when), optional `license`, `compatibility` (<=500), `metadata`, `allowed-tools` (experimental). Optional `scripts/`, `references/`, `assets/`. Progressive disclosure: metadata ~100 tokens at startup per skill; SKILL.md body (<5000 tokens, <500 lines) on activation; resources on demand.
- Cross-agent: SKILL.md consumed by Claude Code, Codex, Gemini CLI, Cursor, OpenCode, etc. (NVIDIA README names Claude Code, Codex CLI, Gemini CLI; superpowers/addy ship manifests for Codex, Cursor, Gemini, OpenCode). I did not individually verify each agent's skill discovery paths [UNVERIFIED]. Practical pattern used by superpowers/addyosmani: one `skills/` dir shared + thin per-agent manifest dirs (`.codex-plugin`, `.cursor-plugin`, `gemini-extension.json`, `.opencode`).

## Recommendations
1. Core: portable `AGENTS.md` (<100 lines) + `skills/` (Agent Skills standard); thin `CLAUDE.md` containing `@AGENTS.md`. Always-loaded budget target: <1.5k tokens + skill descriptions.
2. Write own 4-5 line "Karpathy-style" behavioral rules (simplicity, surgical changes, goal-driven, think first) -- source has no license, so re-author.
3. Adopt (MIT, can vendor w/ attribution): superpowers verification-before-completion, systematic-debugging, TDD, writing-skills; addyosmani code-simplification, security-and-hardening, source-driven-development; cloudflare security-audit-skill. Pin versions/SHAs and scan with SkillSpector first.
4. Mimic superpowers' packaging (single repo, multiple agent manifests) and ECC's `rules/common + rules/<lang>` layout; do NOT install ECC wholesale (context bloat).
5. Use hooks for enforcement (lint/format/secret-scan/test-before-stop), since CLAUDE.md is advisory per Claude docs.
6. Add SkillSpector (Apache-2.0) as CI gate (`--no-llm --format sarif`) and vet-before-install script; confirm exit codes via `--help` first.
7. Publish via marketplace.json in the same repo; choose unique marketplace name.
