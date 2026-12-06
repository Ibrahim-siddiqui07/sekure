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
agent-browser open http://localhost:3000
agent-browser snapshot -i          # compact tree with @refs, ~200-400 tokens
agent-browser click @e3
agent-browser fill @e5 "text"
agent-browser screenshot shot.png
```

- **Refs go stale when the page changes.** Take a fresh snapshot after every navigation or DOM update.
- **Assert the outcome you expected,** not just that nothing crashed.
- **Durable E2E tests:** write them with Playwright (`npx playwright test`). Keep agent-browser for exploring.
- **Local or staging URLs only.** Never type real credentials.
- **If agent-browser is missing,** `sekure setup` installs it, with the user's OK.

Next: use the `verify` skill.
