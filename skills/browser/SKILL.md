---
name: browser
description: Use when asked to test a page, check the UI, click through a flow, or take a screenshot of a running web app. Drives a real browser with agent-browser. Not for unit or API tests.
metadata:
  triggers: "test the page, check the ui, screenshot, in the browser, click through, e2e"
  requires: "agent-browser"
---

# browser

Run `sekure step browser`.

Basic loop:

```bash
sekure browser open http://localhost:3000
sekure browser snapshot -i          # compact tree with @refs, ~200-400 tokens
sekure browser click @e3
sekure browser fill @e5 "text"
sekure browser screenshot shot.png
```

- **Refs go stale when the page changes.** Take a fresh snapshot after every navigation or DOM update.
- **Assert the outcome you expected,** not just that nothing crashed.
- **Durable E2E tests:** write them with Playwright (`npx --no-install playwright test`, which uses the project's pinned Playwright and never downloads). Keep agent-browser for exploring.
- `sekure browser` reuses your installed Chrome when present (no 684MB download).
- **Local or staging URLs only.** Never type real credentials.
- **If agent-browser is missing,** `sekure setup` installs it, with the user's OK.

Next: use the `verify` skill.
