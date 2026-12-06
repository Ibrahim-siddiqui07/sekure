# Token / cost reduction for coding agents (Claude Code harness) - research findings

Date of research: 2026-12-06. Evidence tags: [PRIMARY] fetched and read from the vendor/paper source; [SECONDARY] seen only via web-search summaries or third-party writeups; [UNVERIFIED] recalled from memory or not confirmed this session. Quoted numbers are as stated by the source, not independently reproduced.

---------------------------------------------------------------------------
## 0. Ranked summary (highest impact / strongest evidence first)

1. Keep bulky tool output out of context (hooks + sandboxing + compression). Coding-agent context is dominated by observations. Controlled evidence: observation masking halves cost with equal solve rate (JetBrains, SWE-agent). Tooling: RTK (bash-output compression), context-mode (sandbox + FTS5). Strength: strong for the principle, vendor-claimed for the tools.
2. Prompt caching hygiene (stable prefix, no mid-session edits to system prompt/tools/CLAUDE.md). Cache reads are 0.1x base input (0.05x on Opus 5.5 / Sonnet 5.5 per docs footnote). Strength: primary docs. Caveat: any technique that rewrites history (summarizing condensers, trajectory rewriting) can lower cache hit rate and erase savings.
3. Subagents for verbose/exploratory work, with cheap models (Haiku/Explore) for read-only search. Anthropic: subagents return 1-2k token summaries from tens of thousands of tokens of exploration. Cost caveat: Anthropic measured multi-agent at ~15x chat tokens; for coding it is a poor fit unless the subtask is truly isolated.
4. Defer tool definitions (tool search / deferred MCP, skills with progressive disclosure, CLI over MCP). Anthropic: 5-server setup ~55K tokens of definitions up front; tool search preserves 191K vs 123K context. Claude Code now defers MCP tools by default.
5. Small, high-signal always-loaded context: CLAUDE.md under ~200 lines; the AGENTS.md study found context files raised cost >20% without reliably improving success.
6. Advisor / executor split (cheap executor + strong advisor on demand). Anthropic: Sonnet+Opus advisor +2.7pp SWE-bench Multilingual and 11.9% cheaper per task (third-party transcription of Anthropic X post; within-noise risk).
7. Lower thinking/effort for simple tasks, /clear between tasks, compact at logical boundaries, tool-result clearing server-side.

---------------------------------------------------------------------------
## 1. Anthropic guidance

### 1.1 Effective context engineering [PRIMARY]
URL: https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
- Context is a finite resource with diminishing returns ("attention budget"); cites Chroma context-rot work. Goal: smallest set of high-signal tokens.
- Just-in-time retrieval: keep lightweight identifiers (paths, queries), load data at runtime via tools; Claude Code is a hybrid (CLAUDE.md up front, glob/grep just-in-time).
- Long-horizon techniques: (a) compaction (summarize near limit, keep 5 most recent files; "clearing tool outputs" called low-hanging fruit); (b) structured note-taking (NOTES.md/todo persisted outside context); (c) sub-agents returning condensed 1,000-2,000 token summaries.
- Guidance: tune compaction prompt for recall first, then precision; "do the simplest thing that works".

### 1.2 Code execution with MCP [PRIMARY]
URL: https://www.anthropic.com/engineering/code-execution-with-mcp
- Two costs: tool definitions loaded up front; intermediate results flowing through context. Presenting MCP tools as code APIs on a filesystem (read on demand) + processing data in the execution environment: example drops 150,000 -> 2,000 tokens (98.7%) (single illustrative workflow, not a benchmark).
- Same idea as context-mode's "Code Mode" (see section 4).

### 1.3 Advanced tool use / tool search [PRIMARY]
URL: https://www.anthropic.com/engineering/advanced-tool-use
- Five-server example (GitHub 35 tools ~26K, Slack 11 ~21K, Sentry 5 ~3K, Grafana 5 ~3K, Splunk 2 ~2K) = 58 tools ~55K tokens before the conversation starts; Jira alone ~17K; Anthropic has seen 134K of tool definitions pre-optimization.
- Tool Search Tool: ~500 tokens up front + 3-5 discovered tools (~3K) vs ~72K for 50+ tools; context preserved 191,300 vs 122,800. Recommended when definitions >10K tokens, 10+ tools; not worth it for <10 tools or tools used every session.
- Claude Code has this on by default for MCP (https://code.claude.com/docs/en/mcp, "Scale with MCP tool search"; ENABLE_TOOL_SEARCH controls it).

### 1.4 Writing tools for agents [PRIMARY]
URL: https://www.anthropic.com/engineering/writing-tools-for-agents
- Return high-signal fields, resolve UUIDs to names, expose a `response_format` concise/detailed enum, paginate/filter/truncate with sensible defaults, namespace tools.

### 1.5 Agent Skills / progressive disclosure [PRIMARY]
URL: https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills
- Level 1: only `name` + `description` of every skill preloaded into the system prompt; Level 2: SKILL.md body loaded when relevant; Level 3: linked files/scripts loaded as needed. Scripts can run without their code entering context.
- Claude Code limits (https://code.claude.com/docs/en/skills): combined description + when_to_use truncated at 1,536 chars in the skill listing; `disable-model-invocation: true` keeps a skill out of the model's listing/auto-load (manual /name only); `context: fork` runs a skill in a subagent.

### 1.6 Claude Code cost guide [PRIMARY]
URL: https://code.claude.com/docs/en/costs
- Average ~$13/developer/active day, $150-250/month; <$30/day for 90% of users.
- Levers listed: move workflow instructions from CLAUDE.md to skills, "aim to keep CLAUDE.md under 200 lines"; MCP tools deferred by default, prefer CLIs (gh, aws...) over MCP (no per-tool listing), disable unused servers, run /context to inspect; delegate verbose operations (tests, docs, logs) to subagents and choose a smaller model for them; hooks can preprocess (example PreToolUse hook trims test output to last 100 lines; grep ERROR from 10,000-line log -> hundreds of tokens); lower /effort or disable thinking (thinking billed as output; cannot be disabled on Opus 5.5/Sonnet 5.5/Haiku 5.5/Fable); MAX_THINKING_TOKENS only for fixed-budget models; /clear between unrelated tasks.

### 1.7 Prompt caching [PRIMARY]
URL: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- Write 1.25x (5-min TTL) or 2x (1-hour TTL) base input; read 0.1x (0.05x on Opus 5.5 and Sonnet 5.5; 0.025x on Fable/Mythos 5.1/5.2 per footnotes). Automatic caching = one top-level `cache_control`; breakpoint advances with conversation.
- Claude Code env: DISABLE_PROMPT_CACHING* variables exist (do not set); a wait-for-cache-warm setting exists for parallel agents (https://code.claude.com/docs/en/env-vars).
- Harness implication: order prompt static-first (system, tools, CLAUDE.md) then dynamic; never edit earlier content mid-session; keep tool list stable (toggling tools/MCP servers busts the cache - [UNVERIFIED in docs read this session but follows from prefix semantics]).

### 1.8 Context editing / compaction (API) [PRIMARY]
URL: https://platform.claude.com/docs/en/build-with-claude/context-editing
- `clear_tool_uses_20250919` (beta `context-management-2025-06-27`): trigger (default 100,000 input tokens), `keep` N recent tool uses, `clear_at_least`; also `clear_thinking_20251015`. Compaction available in SDK. (The "84% token reduction" figure from Anthropic's launch post was not re-verified this session - [UNVERIFIED].)

### 1.9 Effective harnesses for long-running agents [PRIMARY]
URL: https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents
- Initializer agent + coding agent; compaction alone insufficient. Failure modes: one-shotting too much, declaring victory early. Fixes: feature list JSON, progress file + git history as cross-session memory, one feature per session, end-to-end testing. Relevance to cost: externalized state lets sessions start small instead of carrying history.

### 1.10 Multi-agent research system [PRIMARY]
URL: https://www.anthropic.com/engineering/multi-agent-research-system
- Opus 4 lead + Sonnet 4 subagents beat single-agent Opus 4 by 90.2% on internal research eval.
- Cost: agents use ~4x tokens of chat; multi-agent ~15x. Token usage alone explained 80% of BrowseComp variance (three factors, 95%). "Most coding tasks involve fewer truly parallelizable tasks than research" - weak fit for coding.
- Orchestrator lessons: give each subagent objective, output format, tool guidance, boundaries (vague tasks caused duplicate work); embed effort-scaling rules (1 agent / 3-10 calls for simple facts; 2-4 subagents / 10-15 calls for comparisons; 10+ subagents for complex); subagents write to external store and pass references to avoid "telephone game"; tool-testing agent rewrote tool descriptions -> 40% decrease in task completion time.

### 1.11 Advisor tool [PRIMARY for mechanics, SECONDARY for numbers]
Docs: https://platform.claude.com/docs/en/agents-and-tools/tool-use/advisor-tool (beta header `advisor-tool-2026-03-01`, tool type `advisor_20260301`).
- Cheaper executor (Haiku/Sonnet) calls a stronger advisor mid-generation; advisor sees full transcript, runs without tools, returns advice (typically few hundred tokens); billed at advisor rates in `usage.iterations[]`; `max_uses` cap; caching only worth enabling when you expect >=3 advisor calls; advisor must be >= executor capability. Docs: "Sonnet users: add a higher-tier advisor, Opus keeps total cost similar or lower"; "Haiku + advisor costs more than Haiku alone but less than a bigger executor"; weak fit for single-turn Q&A; "Results are task-dependent. Evaluate on your own workload." Internal eval on Haiku 4.5 executors: ~7pp task pass-rate gain.
- Launch numbers (Apr 9 2026) [SECONDARY]: Sonnet 4.6 + Opus 4.6 advisor +2.7pp on SWE-bench Multilingual (72.1 -> 74.8) and 11.9% cheaper per task ($0.96 vs $1.09); Haiku BrowseComp 19.7 -> 41.2 reported by one blog. Sources: https://x.com/claudeai/status/2042308622181339453 , https://blog.imseankim.com/claude-advisor-tool-executor-opus-sonnet-haiku-swe-bench-cost-2026/ , https://finance.biggo.com/news/f479c113-c56e-4fce-930b-bd75125bc2ea . Caveat from search: 2.7pp may be within run-to-run noise; chart axes criticized.
- Claude Code exposes `/advisor` [SECONDARY, https://decodethefuture.org/en/anthropic-advisor-strategy-explained/] - not verified in official docs this session.

### 1.12 Claude Code subagent / model config [PRIMARY]
URLs: https://code.claude.com/docs/en/sub-agents , https://code.claude.com/docs/en/env-vars
- Per-subagent `model:` field (e.g. haiku); `CLAUDE_CODE_SUBAGENT_MODEL` default for subagents (precedence: per-invocation model > agent definition model field > env default; `..._FORCE=1` overrides all). Built-in Explore/Plan start without CLAUDE.md and git status to stay cheap; a user-defined agent named `Explore` with `model: haiku` overrides the built-in.

---------------------------------------------------------------------------
## 2. Papers on context compression / observation masking / pruning

| Work | Finding | Tag / URL |
|---|---|---|
| The Complexity Trap (JetBrains, NeurIPS DL4C 2025), arXiv 2508.21433 | On SWE-agent/SWE-bench Verified, 5 model configs: simple observation masking (sliding window hiding old tool outputs) ~halves cost vs raw agent and matches/slightly beats LLM summarization solve rate (Qwen3-Coder 480B: 53.8 -> 54.8%, $1.29 -> $0.61/instance; summary $0.64). Hybrid gave 7%/11% extra savings. Advice: start with masking as baseline. | SECONDARY (search summary of abstract/results) https://arxiv.org/abs/2508.21433 , https://github.com/JetBrains-Research/the-complexity-trap |
| OpenHands condenser (blog Apr 2025; SDK paper arXiv 2511.03690) | LLMSummarizingCondenser: up to 2x lower per-turn API cost, no performance loss on SWE-bench Verified subset; keeps first N events + recent events. A 2026 preprint notes condensation lowers cache utilization. | SECONDARY https://www.openhands.dev/blog/openhands-context-condensensation-for-more-efficient-ai-agents , https://docs.openhands.dev/sdk/guides/context-condenser |
| AgentDiet, arXiv 2509.23586 | Reflection-module trajectory reduction: input tokens -39.9% to -59.7%, total cost -21.1% to -35.9%, same performance (2 LLMs, SWE-bench Verified + Multi-SWE-bench Flash). | SECONDARY https://arxiv.org/abs/2509.23586 |
| SWE-Pruner, arXiv 2601.16746 | Local-model pruning of tool output: Sonnet 4.5 tokens -23.1%, rounds -18.2%; GLM 4.6 tokens -38.3%. | SECONDARY https://arxiv.org/pdf/2601.16746 |
| CoACT (arXiv 2607.02911) and ReFold (arXiv 2610.07863) | Critical re-evaluations: fewer tokens != lower cost once prefix caching and the reducer's own LLM calls are priced. Sliding window cut tokens 40.3% but cost only 8.6%; AgentDiet raised cost 10.6% (CoACT) / 1.29-1.52x base (ReFold). SWE-Pruner 0.96x. | SECONDARY https://arxiv.org/html/2607.02911v1 , https://arxiv.org/pdf/2610.07863 |
| Chroma "Context Rot" (Hong, Troynikov, Huber; Jul 2025) | 18 models all degrade with input length even on simple tasks; distractors and coherent haystacks hurt more. Cited by Anthropic. | SECONDARY (original page not fetched) https://research.trychroma.com/context-rot |
| Lost in the Middle (Liu et al., arXiv 2307.03172, TACL 2024) | Retrieval accuracy U-shaped by position; worse for info in the middle of long contexts. | UNVERIFIED this session (from memory); canonical citation |
| Agentic Context Engineering (ACE), arXiv 2510.04618, ICLR 2026 | Evolving "playbook" of itemized bullets (Generator/Reflector/Curator) avoids brevity bias and context collapse; AppWorld: ACE w/ DeepSeek-V3.1 59.4% vs IBM-CUGA 60.3% (GPT-4.1); offline adaptation cut tokens 80.8%/83.6% vs baseline (adaptation cost, not runtime cost). Relevance: a way to grow a durable lessons file without rewrite-collapse; not itself a runtime token saver. | SECONDARY https://arxiv.org/abs/2510.04618 |
| Evaluating AGENTS.md (Gloaguen et al.), arXiv 2602.11988 | Context files (LLM-generated and developer-written) generally do not improve task success and raise inference cost >20% on average; agents obey them (more grep/read/test); repo overviews not helpful; useful for non-standard practices. Counter-study (arXiv 2606.20512 cites) finds curated AGENTS.md cut runtime 28.6% / output tokens 16.6% on focused PRs. | SECONDARY https://arxiv.org/abs/2602.11988 |

Take-away for a harness: (1) mask/clear old tool results first (cheap, robust); (2) prefer deterministic filters over LLM rewriting; (3) always measure dollars with cache pricing, not raw tokens - several "token reduction" methods are cost-neutral or negative.

---------------------------------------------------------------------------
## 3. Model routing / cascades / orchestrator-worker

- Orchestrator-worker with cheap workers: Anthropic's Opus lead + Sonnet subagents (+90.2% over single Opus 4 on research eval, ~15x tokens) [PRIMARY]. Quality gain is mostly from spending more tokens in parallel, not from savings.
- Advisor pattern inverts the orchestrator: cheap executor does the work, strong model consulted rarely. Anthropic launch numbers: +2.7pp and -11.9% cost on SWE-bench Multilingual [SECONDARY, see 1.11]. This is currently the best-documented "quality up, cost down" result for coding on Claude.
- Aider architect/editor (Sept 2024) [SECONDARY]: https://aider.chat/2024/09/26/architect.html ; o1-preview architect + DeepSeek/o1-mini editor 85.0% vs o1-preview alone 79.7% (old 133-task benchmark); https://aider.chat/2025/01/24/r1-sonnet.html : R1 architect + Sonnet editor 64.0% at $13.29 vs o1 alone 61.7% at $186.5 and Sonnet alone 51.6% at $14.41 (polyglot). Reasoning model plans, cheaper model edits. Caveat: o1+Sonnet did not beat o1 alone, so the pairing matters.
- General routers: FrugalGPT (cascade; up to ~98% cost reduction at matched accuracy on QA/classification), RouteLLM (strong/weak router; ~85% cost cut at 95% GPT-4 quality on MT-Bench, per secondary blog) [SECONDARY]. Surveys: https://arxiv.org/pdf/2603.04445 . These numbers come from single-turn tasks; transfer to multi-turn agentic coding is not demonstrated. Newer evaluations report a "routing plateau" where simple kNN routers match elaborate ones [SECONDARY]. Coding-specific cascade paper: arXiv 2608.08528 (task-category x difficulty routing; numbers not retrieved) [UNVERIFIED].
- Practical evidence for Claude Code: official levers are per-subagent `model:` (haiku for Explore/search, sonnet for implementation), `/model`, `CLAUDE_CODE_SUBAGENT_MODEL`. Verification signal (tests) is what makes escalation safe: cascade on test failure rather than on a confidence score.
- No strong public benchmark found showing a Haiku-class worker matches Sonnet on multi-file edits; keep cheap models for read-only/search/summarize/format tasks. [Gap]

---------------------------------------------------------------------------
## 4. context-mode and RTK

### 4.1 context-mode (mksglu/context-mode) [PRIMARY: README]
URL: https://github.com/mksglu/context-mode ; docs https://contextmode.ai
- What: Claude Code (and Codex, Gemini CLI, Qwen, Pi, OMP, OpenCode, Copilot CLI, Kiro, VS Code, ZCode) plugin = MCP server + hooks + skills. Runs commands/scripts in a local sandbox (`ctx_execute`, `ctx_execute_file`, `ctx_batch_execute`), stores full output in a per-project SQLite FTS5 index (`~/.context-mode/<project>/context.db`; BM25 over Porter + trigram tables, RRF k=60, 4,096 B chunks), returns only a summary/search hit. `ctx_fetch_and_index`, `ctx_index`, `ctx_search`, `ctx_stats`, `ctx_doctor`, `ctx_upgrade`, `ctx_purge`, `ctx_resume`.
- Hooks: SessionStart (offers `ctx_resume`), PreToolUse denies/redirects: user deny list, WebFetch, curl/wget, inline HTTP and build commands, full-file Read over OUTPUT_CAP (16,384 B) and one-file shell dumps (cat/tail); Read with line range passes. After compaction a state block of <=2,048 B restores session continuity.
- Vendor benchmark (2.0.0-next.23, 2026-11-01, median of 5, 36 rows >=10 KB raw): 99.4% of output bytes kept out of context; full scripted debugging session 281,261 B -> 3,266 B (~70K -> ~817 tokens, 4 B/token estimate). Retrieval (search replies) saves 77.2%. These measure bytes of tool output, not task success or dollars; the agent still pays for its own sandbox-code tokens and extra tool-call turns.
- Install (Claude Code): `claude plugin marketplace add mksglu/context-mode` then `claude plugin install context-mode@context-mode`; update `claude plugin update context-mode@context-mode`; or `npm i -g context-mode && context-mode setup` (setup is also repair; `context-mode setup --remove`); verify with `/ctx-doctor`, `/ctx-stats`. Requires Node >= 24.15.0 (engines field).
- Maturity: ~35K stars, ~1M npm downloads, 4,853 commits as of 2026-12-06 (README claim); version in bench is a `2.0.0-next.*` pre-release line; license Elastic License v2 (source-available, README badge "ELv2"; "free forever" for plugin) - not OSI open source, restricts offering as a managed service; a separate paid hosted "Gateway" exists. Zero telemetry claimed; README lists network calls under "Security and privacy" (not fully read).
- Observed side effect (this environment's CLAUDE.md): blocks curl/wget/WebFetch via hooks and forces ctx_* tools - behavior a harness must document or it surprises users/subagents.
- Bundling: a harness can ship it as a Claude Code plugin dependency (marketplace add + install in setup script), pin the version, run `/ctx-doctor` as a health check. Risks: Node 24 requirement, pre-release version line, hooks that deny native tools (conflicts with other Bash/Read hooks), ELv2 license for redistribution.

### 4.2 RTK (rtk-ai/rtk) [PRIMARY: README + docs]
URL: https://github.com/rtk-ai/rtk ; docs https://www.rtk-ai.app/docs/
- What: single Rust binary CLI proxy; PreToolUse hook rewrites the agent's Bash commands (`git status` -> `rtk git status`), runs them, and returns compressed output (failures only for test runners, grouped lint by rule/file, compact git status/diff/log, trees/grouped grep, docker/kubectl essential fields). 100+ commands; "every filter has to cut at least 20% to ship"; `rtk recall` retrieves full output; fails open (unknown command runs unchanged).
- Claimed 60-90% reduction on common dev commands; own docs caution: it reduces only shell-output bytes, one slice of input tokens, so "a 90% cut in command output is not a 90% cut in cost"; token counts are bytes/4 estimates; percentages reliable, absolutes approximate (https://www.rtk-ai.app/docs/resources/... savings-explained; repo docs/guide/resources/savings-explained.md). Real-demo: `cargo test` 71 lines -> 11 lines, 3.4K tokens saved, 93.3% (README demo).
- Install: `brew install rtk` (macOS/Linux), `winget install rtk-ai.rtk`, or `curl -fsSL https://raw.githubusercontent.com/rtk-ai/rtk/refs/heads/master/install.sh | sh`; then `rtk init -g` (Claude Code hook; other agents: `--codex`, `--gemini`, `--agent cursor`, etc., 18 tools); restart agent; verify `rtk gain` (beware an unrelated "rtk" crate on crates.io); analytics `rtk gain`, `rtk discover`, `rtk session`.
- Embedding in your own harness: `rtk rewrite -- "<cmd>"` prints rewritten command; exit 0 or 3 = run stdout, 1 = no rewrite, 2 = deny rule matched; verified against rtk 1.2.0; honors `RTK_DISABLED=1` only as an in-command prefix up to 1.2.0 (https://www.rtk-ai.app/docs/getting-started/embedding/).
- Agent coverage: Claude Code supports rewrite, block, compress-tool-output, add-context, session start, proxy routing (https://www.rtk-ai.app/docs/resources/agent-coverage/). Hook only intercepts Bash tool; native Read/Grep/Glob are not rewritten (that gap is what context-mode's Read redirect and RTK's engine PostToolUse compression target).
- Editions/licensing (https://www.rtk-ai.app/docs/resources/editions/): default `rtk` = Apache-2.0 + BUSL-1.1 (hook core, all filters, compression engine; free for production use per docs); `rtk-oss` (Apache-2.0 only; set `RTK_EDITION=oss`) drops the engine/PostToolUse compression of Read/MCP output; `rtk-proxy` (BUSL-1.1) is a separate daemon. Cannot install both rtk editions side by side.
- Telemetry: off by default; opt-in prompt at `rtk init` (default N) and `rtk telemetry enable`; daily anonymous aggregate ping.
- Maturity: ~85-89K GitHub stars, 3,108 commits, 200+ contributors, release-please versioning, 1.2.x line; commercial "RTK Pro" upsell (one-line hint in `rtk gain`, disable with `pro_hint = false`). Pipelines feature claims one shared pipeline cut total cost 20.2% in its author's benchmark (vendor claim, unverified).
- Bundling: install via brew/script in harness bootstrap, run `rtk init -g` (modifies ~/.claude/settings.json and RTK.md-style instructions - the user's own CLAUDE.md already `@RTK.md`), pin version, check `rtk gain`; or call `rtk rewrite` from a harness-owned hook for tighter control.

### 4.3 Using both
Complementary in principle: RTK compresses small/medium shell output inline (no extra round trips); context-mode sandboxes large outputs and non-Bash tools (Read, WebFetch, MCP results). Both register PreToolUse hooks on Bash; order/conflicts not tested here [UNVERIFIED]. The current environment already runs both, so a measurement (`rtk gain` + `/ctx-stats`) before/after on a fixed task set is the right validation.

---------------------------------------------------------------------------
## 5. Concrete budgets and limits

| Item | Number | Source |
|---|---|---|
| CLAUDE.md size | target <200 lines per file; larger consumes context and may reduce adherence; over-limit subdirectory/path-scoped files truncated to start | https://code.claude.com/docs/en/costs , /memory (PRIMARY) |
| Auto memory MEMORY.md | first 200 lines or 25KB loaded at session start | https://code.claude.com/docs/en/memory (PRIMARY) |
| Skill listing entry | description + when_to_use truncated at 1,536 chars | https://code.claude.com/docs/en/skills (PRIMARY) |
| Skill body | (Anthropic skill-authoring guidance suggests SKILL.md body <~500 lines) | UNVERIFIED this session |
| MCP tool definitions | typical 5 servers ~55K tokens; GitHub MCP 35 tools ~26K; Jira ~17K; 134K seen pre-optimization; use tool search when >10K tokens | https://www.anthropic.com/engineering/advanced-tool-use (PRIMARY) |
| MCP tool output cap | MAX_MCP_OUTPUT_TOKENS default 25,000; warning above 10,000 | https://code.claude.com/docs/en/env-vars (PRIMARY) |
| Bash output cap | BASH_MAX_OUTPUT_LENGTH default 30,000 chars, max 150,000 | env-vars (PRIMARY) |
| Hook output cap | additionalContext/systemMessage/plain stdout capped at 10,000 chars each; overflow saved to file with 2,000-char preview; PreCompact stdout keep <10,000 | https://code.claude.com/docs/en/hooks (PRIMARY) |
| Subagent summary size | 1,000-2,000 tokens returned from tens of thousands explored | Anthropic context-engineering post (PRIMARY) |
| Compaction trigger | CLAUDE_AUTOCOMPACT_PCT_OVERRIDE sets % at which auto-compact fires | env-vars (PRIMARY) |
| Thinking | MAX_THINKING_TOKENS only for fixed-budget models; adaptive models use /effort | costs doc (PRIMARY) |
| Cache read price | 0.1x base (0.05x Opus/Sonnet 5.5) | prompt-caching docs (PRIMARY) |
| API tool-result clearing | defaults: trigger 100K input tokens; example trigger 30-50K, keep 3-5 tool uses | context-editing docs (PRIMARY) |
| Effort scaling rule of thumb for orchestrator prompts | 1 agent/3-10 calls simple; 2-4 agents/10-15 calls comparison; 10+ complex | multi-agent post (PRIMARY) |

Suggested harness budgets (derived, not sourced): always-loaded context (system + CLAUDE.md + skill listing + deferred tool names) as small as possible - measure with `/context` and track as a regression metric; per-skill description <=200 chars; hook output <=2K chars; tool results >~2K tokens go to files/sandbox with a pointer.

---------------------------------------------------------------------------
## 6. Gaps / unverified
- Chroma context-rot original and Lost-in-the-Middle not fetched; cited via secondary results.
- Advisor +2.7pp/-11.9% numbers come via third-party relays of an Anthropic X post; Anthropic's own blog not fetched.
- Several 2026 arXiv items (CoACT, ReFold, AttnCompress, 2608.08528) known only via search-result summaries; read before relying on exact numbers.
- No head-to-head benchmark found for RTK or context-mode on end-to-end task success/dollar cost with caching priced in; vendor numbers are byte reductions. Recommend measuring in the harness (A/B on fixed task set; record `/usage` cost lines, `rtk gain`, `/ctx-stats`).
- Tool-order/conflict behavior of RTK + context-mode hooks together not tested.
- Whether toggling MCP servers/tools mid-session invalidates the prompt cache in Claude Code not confirmed in docs read.
