# Skills-not-agents + mcpfs (2026-12-06)

## "Don't Build Agents, Build Skills Instead" (Anthropic)
- Barry Zhang & Mahesh Murag, AI Engineer Code Summit NYC, Nov 2025. https://www.youtube.com/watch?v=CEvIs9y1uog / https://ai.engineer/talks/CEvIs9y1uog-agent-skills
- Thesis: one general agent loop + filesystem + MCP (connectors) + a library of skills (procedural knowledge as folders: markdown + scripts). Progressive disclosure: metadata first, body/scripts on demand. "Code is all you need."
- MCP = connectivity; skills = expertise/business logic.
- Future: agents write their own skills -> cumulative memory (supports Sekure learning loop).
- Implication for Sekure: skill-first. Subagents only for context isolation or cheaper/stronger model routing, not as persona "agents".

## openai/mcpfs
- https://github.com/openai/mcpfs (Apache-2.0, Rust, first public 2026-12-01, ~1.8k stars, single commit).
- Mounts MCP servers as a read-only Linux filesystem (FUSE 3 or virtio-fs): tools/ (exec bash scripts), resources/, skills/.
- README: "developer demo and is not production ready"; trusted servers only. Builds on Linux only.
- Some articles (dev.to, wpnews) conflate it with @modelcontextprotocol/server-filesystem; ignore those.
- Implication: validates "CLI/filesystem over MCP schemas" for tokens. Not usable on macOS host now. Watch-list in integrations registry; possible future use in Linux devcontainers/CI.
