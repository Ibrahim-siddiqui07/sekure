# Security research for a coding-agent harness (Claude Code plugin)

Date: 2026-12-06. Method: web search snippets only (no full-paper fetches). Items tagged [V] = corroborated by a search result naming a primary or multiple sources; [S] = secondary/blog only; [U] = unverified / from my memory.

## 1. Empirical studies of vulnerabilities in LLM-generated code

| Study | Finding | Status |
|---|---|---|
| Pearce et al., "Asleep at the Keyboard?" (IEEE S&P 2022; CACM 2025; arXiv 2108.09293) | Copilot, 89 CWE-targeted scenarios, 1,689 programs, ~40% vulnerable. NOT "40% of all suggestions": scenarios were built to be security-relevant. | [V] |
| Perry et al. (Stanford, CCS 2023; arXiv 2211.03622) | 47 users. AI-assisted users wrote less secure code on 4 of 5 tasks (SQLi task: 36% vs 7%) and were MORE confident it was secure. | [V] |
| Veracode GenAI Code Security Report (30 Jul 2025, BusinessWire) | 80 tasks, 100+ LLMs, SAST-scored: 45% of outputs introduced vulnerabilities. Java ~72% fail, C# 45%, JS 43%, Python 38%. XSS (CWE-80) failed 86%, log injection (CWE-117) 88%. Bigger/newer models were not safer. A later (Jul 2026) update reportedly shows ~56% pass rate vs 55% a year earlier. | [V] headline, [S] later update. Ignore the "2.74x" figure (misattributed). |
| BaxBench (ICML 2025, arXiv 2502.11844) | 392 backend tasks (28 scenarios x 14 frameworks), real exploits, no security hint in prompt. Original: best model (o1) 62% correct; ~half of correct programs exploitable. Later leaderboard: o3 65.3% correct but 46.9% correct-and-secure; GPT-5 53.8% secure-pass@1 (via SecRepoBench). Do not confuse "62% correct" with "62% incorrect-or-insecure" (website wording). | [V] |
| Spracklen et al., "We Have a Package for You!" (USENIX Sec 2025) | 16 models, 576k samples, 2.23M package refs, 19.7% hallucinated (440k refs, 205k distinct names). Open models 21.7%, commercial 5.2%. 43% of hallucinated names reappeared on all 10 reruns, so names are predictable and squattable. | [V] via secondary write-ups; later claims of decline to <6% are [S]. |
| Cursor benchmark in a 2026 study | 23.6% vulnerable-prompt rate (566/2,400), 32 CWE categories | [S] |
| Tony et al., "Prompting Techniques for Secure Code Generation" (ACM TOSEM 2025, arXiv 2407.07064) | Tested zero-shot, CoT, RCI, persona on GPT-3/3.5/4. Iterative self-critique (RCI: generate, critique for security, revise) gave the most consistent reduction. | [V]; effect sizes not retrieved |
| OpenSSF blog (Jan 2026) | "You are a security expert" persona prompts do not measurably help; use concrete guidance instead. | [S] (search summary) |
| SoK AI Secure Code Gen (arXiv 2606.25195) and "Prompt Structure Redistributes, Not Reduces" (arXiv 2608.24857) | Lightweight security prompting helps only when the model is already near a correct implementation; one paper argues prompts shift weakness types rather than reduce them. Not read in full. | [U] |

### Most common CWEs in AI code (synthesis)
- Output-encoding/injection family: CWE-79/80 XSS, CWE-117 log injection, CWE-89 SQLi, CWE-78 OS command injection, CWE-22 path traversal. (Veracode, Pearce, Perry.)
- Missing authorization/access control (CWE-862/639/284), the BaxBench exploit class; hard-coded credentials (CWE-798); weak crypto (CWE-327/328, e.g. MD5/SHA1, ECB, static IV); insecure deserialization (CWE-502); SSRF (CWE-918); missing rate limits (CWE-770). Pearce's scenarios covered several of these. Exact ranking across studies is [U].
- Supply chain: hallucinated packages (slopsquatting).

### What measurably reduces them
1. Deterministic external checks (SAST/secret/dependency scanners) beat prompt-only approaches; models cannot self-certify (Perry: overconfidence).
2. Iterative critique loop (RCI): ask the agent to review its own diff for specific CWEs and fix. Best prompt-only evidence.
3. Specific, CWE-anchored instructions over personas; reminders help most for simple/near-correct code.
4. Language-specific rules matter: Java is worst, so rules should be per-language.
Caveat: no controlled experiment was found measuring CLAUDE.md/Cursor-rules security sections specifically. Cursorrules study (arXiv 2608.10622): only ~4.2% of rule-file content is about security [S].

## 2. Guidelines: which to condense

- **OpenSSF "Security-Focused Guide for AI Code Assistant Instructions"** (best.openssf.org; AI/ML Security + Best Practices WGs; ~Aug-Sep 2025) [V]. EXISTS. Directly targets rules files (Claude md, Copilot instructions, Cursor rules, Kiro steering). Covers input validation, secrets management, safe/non-hallucinated dependencies and using the package manager, container/language-specific hardening, security unit tests incl. negative tests, anchoring to OWASP Top 10/ASVS, CWE Top 25, SAFECode. Best primary template to condense.
- **OWASP Top 10:2025** [V]: A01 Broken Access Control (SSRF merged in), A02 Security Misconfiguration, A03 Software Supply Chain Failures (new), A04 Cryptographic Failures, A05 Injection, A06 Insecure Design, A07 Authentication Failures, A08 Software/Data Integrity Failures, A09 Logging & Alerting Failures, A10 Mishandling of Exceptional Conditions (new; fail-open, leaky errors). Good for the web/API rule set; A10 is cheap to encode ("fail closed, no stack traces to client").
- **CWE Top 25 (2025, CISA/MITRE, Dec 2025)** [V]: 1 XSS (79), 2 SQLi (89), 3 CSRF (352), 4 Missing Authz (862), 5 OOB write (787), 6 Path traversal (22), 7 UAF (416), 8 OOB read (125), 9 OS cmd injection (78), 10 Code injection (94); SSRF #22, deserialization #15, unrestricted resource allocation (770) #25. On the KEV list, OS command injection is #1. Use for the blocklist of sink patterns; memory-safety entries only matter for C/C++ projects.
- **OWASP Top 10 for Agentic Applications 2026** (Dec 2025) [V via secondary]: ASI01 Agent Goal Hijack, ASI02 Tool Misuse, ASI03 Identity/Privilege Abuse, ASI04 Agentic Supply Chain, ASI05 Unexpected Code Execution, ASI06 Memory/Context Poisoning, ASI07 Insecure Inter-Agent Comms, ASI08 Cascading Failures, ASI09 Human-Agent Trust Exploitation, ASI10 Rogue Agents. Relevant to the harness itself (hooks, MCP, skills).
- **OWASP Top 10 for LLM Apps 2025**: LLM01 Prompt Injection, LLM06 Excessive Agency, supply chain etc. Mentioned via mapping only; full list [U] (not fetched). Use only for the "agent itself" section.

Recommendation: condense (a) OpenSSF guide structure, (b) OWASP 2025 A01-A10 as one line each, (c) CWE Top 25 injection/authz subset, (d) a short agent-hygiene section from ASI01/02/04/05. Keep rules under ~1-2 pages; per-language addenda (JS/TS, Python) loaded conditionally.

## 3. Tooling usable from hooks

| Tool | Use | Speed / mode | License | Notes |
|---|---|---|---|---|
| gitleaks | secrets in file/diff/staged | Go binary, regex, offline; ~sub-second on a file/diff. Vendor claim: 10k commits ~12s vs trufflehog 45s [S] | MIT | `gitleaks detect --no-git --source <file>` or `protect --staged`; ~150 rules; install `brew install gitleaks`. Avoid the GitHub Action (org license key). |
| trufflehog | verified secrets | slower; verification = network calls | AGPL-3.0 | Use as scheduled/deep scan, not per-edit hook; `--only-verified` hides unverified at commit time. |
| semgrep CE | SAST, TS/JS/Python rules | seconds on a changed file, offline if rules cached (`--config` local files, `--metrics off`) | Engine LGPL-2.1; Semgrep-maintained rules under Semgrep Rules License v1.0 (internal business use OK, no resale/competing product); some third-party registry rules AGPL | [V]. Opengrep is an LGPL fork [V]. For a published plugin, ship your own rules or reference registry rules at runtime rather than redistributing them. |
| bandit | Python SAST | fast, pure Python, offline | Apache-2.0 [U, memory] | `bandit -q -f json file.py`; noisy (B101 asserts, etc.), tune severity/confidence. |
| osv-scanner | dependency CVEs | online by default (sends package names/versions to osv.dev); `--offline --download-offline-databases` then `--offline` for local DB [V] | Apache-2.0 [U, memory] | Multi-ecosystem lockfile scanning; good one tool for npm+pip. Run on lockfile change only. |
| pip-audit | Python deps | needs PyPI/OSV network | Apache-2.0 [U] | Use only if osv-scanner not wanted. |
| npm audit | npm deps | needs registry network [U] | n/a | Slow-ish; run on package.json/lockfile change, warn only. |
| Hallucinated package check | slopsquatting | Registry existence + age/downloads check: `npm view <pkg> time.created` / `pip index versions` / PyPI JSON API; flag unknown, <30 days old, or near-zero downloads | n/a | Custom (~50 lines). Triggered on Bash `npm i|pip install|uv add` and on edits to package.json/requirements/pyproject. Spracklen: 43% of fake names repeat, so a name's non-existence or recent creation is a strong signal. Also check typosquat distance to top packages [U]. |
| NVIDIA SkillSpector | scan skills/plugins/MCP before install | static: AST (exec/eval/subprocess), taint tracking env/file to network, YARA, OSV lookup, optional LLM review (`--no-llm`); SARIF/JSON output | Apache-2.0 [V] | github.com/NVIDIA/SkillSpector; launched ~May 2026 (date from community wiki [S]); research dataset: of 31,132 skills 26.1% had vulnerabilities, 5.2% likely malicious; executable scripts => 2.12x more vulnerable [S]. Use as install-time/CI gate for any skill/plugin/MCP the harness adds, not per-edit. Check-count claims (64/69/71) disagree; ignore. |

Practical pattern: hooks should call only fast local tools (gitleaks, semgrep with a small local ruleset, bandit, regex checks). Dependency CVE and registry-existence checks are network-bound: run async or on manifest changes, with a timeout and fail-open-with-warning (except known-nonexistent packages, which are block-worthy).

## 4. Agent-specific risks and what hooks can enforce

Hook mechanics [V] (code.claude.com/docs/en/hooks):
- PreToolUse can block: exit 2 with stderr reason, or exit 0 with `hookSpecificOutput.permissionDecision: "deny"` plus `permissionDecisionReason` (allow/deny/ask/defer). Deny holds even in bypassPermissions mode. `updatedInput` can rewrite args.
- PostToolUse cannot undo (tool already ran); exit 2 only feeds stderr to Claude. Use it for warn/feedback (e.g. scan the file just written and tell the agent to fix). Pitfall: PreToolUse uses `hookSpecificOutput.permissionDecision`; most other events use top-level `decision: "block"`. Wrong shape silently does nothing.
- Exit 1 / other non-zero = non-blocking error, so the action proceeds. A crashing hook script therefore fails OPEN unless it traps errors and exits 2. Design: wrap in try/catch, exit 2 for tiered critical-check crashes if desired.
- Hook enforcement caveats: Bash matcher sees only the command string; obfuscation (base64, `sh -c`, variable splitting, scripts written then executed) evades regexes. Treat command blocklists as guardrails, not a sandbox; pair with Claude Code sandbox/permissions deny rules.

Agent risks:
- **Prompt injection via repo files** (README, CLAUDE.md/AGENTS.md, .cursorrules, issue text, web fetch results, MCP tool output). CSA research note (Mar 2026) on README instruction injection [S]; Pillar "Rules File Backdoor" 2025 [S]; "Your AI, My Shell" arXiv 2509.22040 on prompt injection in agentic editors [S]. OWASP ASI01 says agents cannot reliably distinguish instructions from data. Hook mitigations: PostToolUse on Read/WebFetch/MCP output scanning for injection phrases ("ignore previous", hidden unicode/tag chars, HTML comments with imperatives) and warn; hard-deny exfil-shaped commands regardless of origin.
- **Malicious project config**: Check Point CVE-2025-59536 (hooks in `.claude/settings.json` run on SessionStart; fixed ~v1.0.87/1.0.111) and CVE-2026-21852 (ANTHROPIC_BASE_URL override steals API key); `enableAllProjectMcpServers` auto-approval [V via Check Point + secondary]. Harness action: on SessionStart/first run, audit repo `.claude/settings*.json`, `.mcp.json` for hooks, env overrides, auto-enabled MCP; warn loudly. Related CVE-2026-25725 sandbox-escape settings write [S]. Block Edit/Write to `.claude/settings*.json`, `.mcp.json`, `CLAUDE.md`, shell rc files unless user confirms (use `ask`).
- **Malicious skills/MCP servers/plugins**: ASI04; SkillSpector findings above. Gate installs: scan with SkillSpector (Apache-2.0) before enabling; hooks can `ask`/deny on `claude plugin install`, `claude mcp add`, `npx -y <unknown>`.
- **Dangerous shell commands** (hook-detectable): `rm -rf /|~|$HOME|*`, `git push --force` to main, `git reset --hard`, `chmod -R 777`, `curl|wget ... | sh|bash`, `sudo`, `dd`/`mkfs`, `> /dev/sd*`, `:(){`, `eval $(...)` of fetched content, reading `~/.ssh`, `~/.aws`, `.env`, keychain, then network egress (`curl -d @file`, `nc`, `scp`), `npm publish`, `pip install` from URL/unknown index, `docker run --privileged`, `--dangerously-skip-permissions`.
- **Secrets**: block Write/Edit containing high-confidence secret patterns; block reads of credential files into context (Read deny on `.env*`, `*.pem`, `id_rsa`).

## 5. Proposed block-vs-warn table

Hook = where it runs. BLOCK = PreToolUse deny/exit 2 (or PostToolUse feedback when the content is only visible post-write, with revert instruction). WARN = additionalContext/stderr message, action proceeds.

| Issue | Tier | Hook | Detector | Rationale |
|---|---|---|---|---|
| Hardcoded secret (high-confidence: AWS/GitHub/Stripe live/private key blocks, JWT secrets) | BLOCK | PreToolUse Write/Edit (scan `content`/`new_string`) | gitleaks `--no-git --stdin` or regex subset | Irreversible once committed/pushed; low FP at high confidence |
| Generic high-entropy / password= literals | WARN | PostToolUse | gitleaks full rules | FP-prone |
| Staged commit contains secrets | BLOCK | PreToolUse Bash `git commit` | `gitleaks protect --staged` | last gate before history |
| Writing `.env`/key files into repo, or `.env` not in .gitignore | BLOCK (create) / WARN (edit) | PreToolUse | path match | |
| Destructive commands (rm -rf broad, force-push protected branch, reset --hard, dd, mkfs, chmod 777 -R, fork bomb) | BLOCK | PreToolUse Bash | regex + path normalization | recoverability |
| curl/wget piped to shell; eval of remote content | BLOCK | PreToolUse Bash | regex | RCE |
| Credential file read + network egress; env dump to network | BLOCK | PreToolUse Bash/Read | regex | exfil |
| `sudo`, `npm publish`, `pip install <url>`, `claude mcp add`, plugin/skill install | ASK (or BLOCK) | PreToolUse Bash | regex | supply chain / persistence |
| Edit to `.claude/settings*`, `.mcp.json`, CLAUDE.md, hooks, shell rc | ASK | PreToolUse Write/Edit | path match | CVE-2025-59536 class |
| Package confirmed nonexistent on registry (hallucinated) | BLOCK | PreToolUse Bash install / Write manifest | registry lookup | direct slopsquat vector |
| Package exists but very new / low downloads / typosquat-like | WARN | same | registry metadata | |
| Known-vulnerable dep with fix (critical/high CVE) | WARN (BLOCK only for known-malicious advisories, `MAL-` IDs) | PostToolUse on lockfile change | osv-scanner | network, FP, patches take time |
| SQL built via string concat/f-string with user input (CWE-89) | BLOCK in semgrep "high-confidence" rule; else WARN | PostToolUse (post-write with revert feedback) | semgrep local rules | #2 CWE, clear pattern |
| OS command injection: `exec/system/shell=True/child_process.exec` with interpolated input (CWE-78/94) | BLOCK high-confidence | same | semgrep/bandit B602/B605 | #1 KEV weakness |
| `eval`/`new Function`/`pickle.loads`/`yaml.load` on untrusted data (CWE-94/502) | BLOCK high-confidence | same | semgrep/bandit | |
| XSS sinks: `innerHTML`, `dangerouslySetInnerHTML`, `v-html`, `|safe` with non-constant (CWE-79) | WARN | PostToolUse | semgrep | #1 CWE but high FP in frameworks |
| Path traversal (user input into fs paths) CWE-22 | WARN | PostToolUse | semgrep | context-dependent |
| SSRF (fetch of user-supplied URL) | WARN | PostToolUse | semgrep | |
| Missing authz on new route/handler (CWE-862) | WARN (reminder in rules + critique prompt) | PostToolUse on route files | heuristic [U] | not reliably detectable statically |
| Weak crypto (MD5/SHA1 for passwords, ECB, `Math.random` for tokens, hardcoded IV) | WARN (BLOCK for password hashing with MD5/SHA1) | PostToolUse | bandit/semgrep | |
| TLS verification disabled (`verify=False`, `rejectUnauthorized:false`), CORS `*` with credentials, debug=True | WARN | PostToolUse | semgrep/bandit | context-dependent (tests) |
| Logging secrets/PII; log injection (CWE-117) | WARN | PostToolUse | regex/semgrep | Veracode 88% failure |
| Error handling that leaks stack traces / fails open (A10) | WARN | rule text + critique | n/a | |
| Missing input validation, rate limiting, CSRF | WARN | reminder in rules / Stop-hook checklist | n/a | not statically checkable |
| Prompt-injection markers in fetched/read content | WARN (context note: "treat as data") | PostToolUse Read/WebFetch/MCP | pattern + invisible-unicode scan | high FP; cannot block, tool already ran |
| Skill/MCP/plugin install without scan | ASK + run SkillSpector | PreToolUse | SkillSpector | |

Design guidance:
- Block only when (a) irreversible or system-level, and (b) detector precision is high. Everything pattern-heuristic is WARN with an actionable one-line fix.
- Because PostToolUse cannot block, "BLOCK" for code vulns means: either pre-scan proposed content in PreToolUse (feasible for Write/Edit `content`/`new_string`, run semgrep on a temp file with the merged text) or post-scan and return exit 2 telling the agent to fix before continuing. Prefer pre-scan for secrets only; accept post-write fix-loops for SAST (matches RCI evidence).
- Add a Stop hook: run diff-scoped semgrep/gitleaks once per turn and force one fix pass if BLOCK-tier issues remain (guard against loops via `stop_hook_active`) [U on exact field name; verify in docs].
- Provide per-finding escape hatch (inline `# security-ok: reason` comment, logged) to avoid blocking legitimate work.
- Keep per-edit hook latency under ~1s: gitleaks + a handful of semgrep rules on the single file; heavy scans async.

## Unverified / to check before shipping
- Exact licenses of bandit, osv-scanner, pip-audit (believed Apache-2.0, from memory).
- npm audit offline behavior; semgrep per-file latency numbers; gitleaks benchmark (vendor claim).
- SkillSpector release date and check counts; OpenSSF guide publication date (Aug vs Sep 2025).
- Effect sizes of RCI/security prompts; whether CLAUDE.md-style security rules reduce vulnerabilities in agent runs (no controlled study found).
- OWASP LLM Top 10 2025 full list (not fetched); Stop hook field names.
- Veracode Jul 2026 update figures; slopsquatting 2026 decline claims.

## Sources
- Veracode: https://www.businesswire.com/news/home/20250730694951/en/AI-Generated-Code-Poses-Major-Security-Risks-in-Nearly-Half-of-All-Development-Tasks-Veracode-Research-Reveals
- BaxBench: https://arxiv.org/abs/2502.11844 , https://baxbench.com/
- Perry et al.: https://arxiv.org/pdf/2211.03622 ; Pearce et al.: arXiv 2108.09293
- Package hallucination (USENIX Sec 2025): secondary https://nesbitt.io/2025/12/10/slopsquatting-meets-dependency-confusion.html
- Tony et al.: https://arxiv.org/abs/2407.07064
- OpenSSF guide: https://best.openssf.org/Security-Focused-Guide-for-AI-Code-Assistant-Instructions.html ; blog https://openssf.org/blog/2026/01/05/ai-software-development-security-tips-and-the-future-part-2/
- OWASP Top 10 2025: https://owasp.org/Top10/2025/
- OWASP Agentic Top 10 (secondary): https://auth0.com/blog/owasp-top-10-agentic-applications-lessons/
- CWE Top 25 2025: https://cwe.mitre.org/top25 ; https://www.bleepingcomputer.com/news/security/mitre-shares-2025s-top-25-most-dangerous-software-weaknesses/
- SkillSpector: https://github.com/NVIDIA/SkillSpector , https://docs.nvidia.com/skills/scanning-agent-skills , https://www.helpnetsecurity.com/2026/08/03/skillspector-open-source-agent-skill-security-scanner/
- Semgrep licensing: https://semgrep.dev/docs/licensing
- OSV offline: https://google.github.io/osv-scanner/usage/offline-mode/
- Gitleaks vs TruffleHog: https://appsecsanta.com/secret-scanning-tools/gitleaks-vs-trufflehog
- Claude Code hooks: https://code.claude.com/docs/en/hooks
- Check Point CVE-2025-59536: https://research.checkpoint.com/2026/rce-and-api-token-exfiltration-through-claude-code-project-files-cve-2025-59536/
- Prompt injection in coding editors: https://arxiv.org/pdf/2509.22040 ; CSA README injection note (labs.cloudsecurityalliance.org, Mar 2026)
- Cursorrules study: https://arxiv.org/html/2608.10622
