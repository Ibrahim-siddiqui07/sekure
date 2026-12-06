# Claude Code platform facts (verified 2026-12-06)

These facts come from search excerpts of code.claude.com docs, not full-page reads. Re-check them against the linked pages when one matters.

| Topic | Fact | Source |
|---|---|---|
| Skill descriptions | `description` + `when_to_use` are separate fields. The combined text is truncated at 1,536 chars in the listing (`skillListingMaxDescChars`). The listing budget is 1% of context (fallback 8,000 chars, `skillListingBudgetFraction`). Over budget, descriptions of the least-used skills are dropped | https://code.claude.com/docs/en/skills |
| Skill forking | Frontmatter `context: fork`, `agent:`, `model:`, `effort:`, `background:`. A forked skill does not see the conversation history. Unclear whether `model:` lasts for the turn or the session | https://code.claude.com/docs/en/skills |
| Subagents | `model`: `sonnet`/`opus`/`haiku`/`inherit`/`fable` or a full ID. `tools` is an allowlist and `disallowedTools` a denylist. Plugin agents ignore `permissionMode`, `mcpServers`, `hooks`, `initialPrompt` | https://code.claude.com/docs/en/sub-agents |
| Plugin layout | Only `plugin.json` goes in `.claude-plugin/`. `skills/`, `agents/`, `commands/` and `hooks/hooks.json` sit at the plugin root. `marketplace.json` goes in `.claude-plugin/` at the marketplace root | https://code.claude.com/docs/en/plugins-reference |
| Plugin settings | **No `statusLine`**. Only `agent` and `subagentStatusLine` are supported | https://code.claude.com/docs/en/plugins-reference |
| Hook blocking | Exit 2 blocks. Exit 1 is a non-blocking error (fails open). PreToolUse `permissionDecision`: allow/deny/ask/defer, and the most restrictive wins. `deny` holds even in bypass mode | https://code.claude.com/docs/en/hooks |
| Hook timeouts | `timeout` is in seconds (command default 600). A timed-out PreToolUse hook does **not** block unless `onFailure: "block"` is set | https://code.claude.com/docs/en/hooks |
| SessionStart | Sources: startup/resume/clear/compact/fork. Inject via `hookSpecificOutput.additionalContext` | https://code.claude.com/docs/en/hooks |
| UserPromptSubmit | `hookSpecificOutput.additionalContext`. A top-level field is ignored | https://code.claude.com/docs/en/hooks |
| PostCompact | Exists, but has no decision control and cannot add context. Use SessionStart with matcher `compact` | https://code.claude.com/docs/en/hooks |
| Hook output cap | 10,000 chars per field. Longer output is saved to a file with a 2,000-char preview | https://code.claude.com/docs/en/hooks |
| AGENTS.md | Read natively (v2.1.277+) only when no CLAUDE.md exists. Otherwise use `@AGENTS.md` in CLAUDE.md | https://code.claude.com/docs/en/memory |
| Per-project skill disable | `permissions.deny: ["Skill(plugin:skill)"]` in `.claude/settings.json`. `skillOverrides` doesn't apply to plugin skills | https://code.claude.com/docs/en/settings-reference |
| Headless routing | `claude -p --output-format stream-json --verbose` emits tool events. Skill calls are presumed to appear as `Skill` tool_use (unconfirmed) | https://code.claude.com/docs/en/headless |
| Deferred MCP | `ENABLE_TOOL_SEARCH` unset/true = deferred, `auto`, `auto:N`, `false`. Per-server `alwaysLoad` | https://code.claude.com/docs/en/mcp |

## Live routing spike (2026-12-06)
- `claude -p … --plugin-dir . --output-format stream-json --verbose` works. The `system`/`init` event lists the loaded skills by namespaced name (`sekure:debug`, …) and the plugins. This confirms the plugin loads.
- Tool calls arrive as `tool_use` blocks inside `assistant` messages. Spike setup: haiku, unconfigured repo, plus 17 other user plugins loaded. In that setup, the prompt "The checkout page throws an error when the cart is empty" did **not** invoke `sekure:debug`; the model went straight to Bash/grep. The exact `Skill` tool_use input shape is still unconfirmed.
- Follow-up, needed before claiming auto-routing works: a controlled live eval with a configured fixture repo (profile present, so the prompt hint fires), the user's other plugins excluded, sonnet as the model, and held-out prompts written by someone other than the skill author.

## Controlled live routing check (2026-12-06)
- **Isolation:** `--setting-sources project` keeps the user's enabled plugins out. The `init` event listed only `sekure` and Claude Code's built-in `cc-plugin-*`. The fixture was a git repo configured with `sekure init`. Runs used sonnet with `--permission-mode plan`.
- **Skill call shape (confirmed):** `{"type":"tool_use","name":"Skill","input":{"skill":"sekure:slop"}}`.
- **Run 1, soft hint** ("sekure: likely skill -> X"): 1/4 routed. `slop` routed; `debug`, `build` and `review` went straight to tools.
- **Run 2, imperative hint** ("…matches the `X` skill. Invoke it first with the Skill tool (sekure:X)…") plus a SessionStart line telling the model to invoke the matching skill: 2/2 routed (`sekure:debug`, `sekure:build`).
- **Caveat:** n=6 total and 3 of the 3 matched prompts after the change. This is directional, not a benchmark. Run a held-out live eval of about 20+ prompts before claiming a rate. Cost was about $0.10–0.35 per prompt on sonnet.

## Held-out live routing eval (2026-12-06)
- **Setup:** 32 prompts in `evals/routing_heldout.jsonl`, written by an independent agent that never saw Sekure's triggers or descriptions. Configured fixture repo, user plugins isolated with `--setting-sources project`, sonnet, plan mode, one run per config.
- **Offline keyword matcher on the held-out set:** precision 0.63 and recall 0.18 before banning ambiguous single-word triggers; precision 1.0 and recall 0.18 after. The ban was a general rule, but the set had already been seen.
- **Live, hint on:** 29/32 (0.91). The right skill was invoked on 25 of 28 skill-worthy prompts.
- **Live, hint off:** 26/32 (0.81), 22 of 28.
- **Zero wrong-skill invocations in either config.** Every miss was "no skill invoked". All 4 `none` prompts were correctly left alone.
- **Weakest skill:** `research`, at 1/3 in both configs. It's the forked skill (`context: fork`, agent `scout`).
- **Conclusion:** routing comes mostly from the model (descriptions plus the session instruction). The high-precision hint adds roughly 10 points and stays on.
- **Namespace check (same day):** the parser now counts only `sekure:<skill>`. Re-running the 9 debug, verify and research prompts gave identical results (debug 3/3, verify 2/3, research 1/3), with no built-in `debug` or `verify` hits. The published 29/32 stands. Both research misses went straight to Bash with no skill call. The research description was reworded generally ("how a library or framework behaves", "which tool to choose"). The held-out set has now been seen, so judging any effect of that change needs a fresh set.

## Hook behaviour spike on Claude Code 2.1.296 (2026-12-06)
- **Setup:** a throwaway plugin loaded with `--plugin-dir`, `--setting-sources project`, `--allowedTools Bash`, model haiku. The model was asked to run `echo hi > marker.txt`.
- **`permissionDecision: "deny"`:** the command did not run. The tool result was `PreToolUse:Bash hook error: <reason>`.
- **Timeout with `onFailure: "block"`:** did not run ("timed out; blocking because onFailure is \"block\"").
- **Exit 1 with `onFailure: "block"`:** did not run ("failed; blocking because onFailure is \"block\"").
- **Logging hook with the user's settings (RTK hook present):** the hook received the original `tool_input.command`.
- **No-hook control:** the command ran.
- **Gotcha:** zsh does not word-split unquoted `$VAR`, so `claude $FLAGS` passed `--plugin-dir <path>` as one argument ("unknown option"). Quote each flag separately.
