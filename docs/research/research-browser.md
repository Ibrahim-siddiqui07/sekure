# Browser tools for agents (2026-12-06)

Ranking by token cost (all sources agree on order, disagree on gaps): agent-browser < Playwright CLI < Playwright MCP < Chrome DevTools MCP.

- Octomind (2026-10-02): schema tokens Playwright MCP ~4.4k (25 tools), Chrome DevTools MCP ~5.9k (30 tools), DevTools `--slim` 223 (3 tools); Playwright CLI ~22 until skill loaded (3.7k SKILL.md). Page snapshots identical (~12.3k) between Playwright CLI and MCP. https://octomind.run/blog/playwright-mcp-vs-cli
- heyuan110 (Feb 2026), 10-step task: Playwright MCP ~114k, DevTools MCP ~50k, Playwright CLI ~27k, agent-browser ~7k. https://www.heyuan110.com/posts/ai/2026-01-28-claude-code-browser-automation/
- browser-use eval (vendor, likely biased): median input agent-browser 3.3M vs Playwright MCP 4.4M vs DevTools MCP 6.7M. https://browser-use.com/posts/best-mcp-servers-to-control-a-browser
- Microsoft's Playwright MCP README itself recommends CLI+skills for coding agents.
- agent-browser (vercel-labs, Apache-2.0, Rust, CDP, Chrome only): `npm i -g agent-browser && agent-browser install`; snapshot -i gives refs (@e1) ~200-400 tokens; refs invalidate on DOM change. https://github.com/vercel-labs/agent-browser
- Playwright CLI: Chromium/Firefox/WebKit, video + traces; better for E2E test authoring.
- Chrome DevTools MCP: best for perf/debug profiling; use `--slim`.

Unverified: install sizes; agent-browser wall-clock speed claims.
