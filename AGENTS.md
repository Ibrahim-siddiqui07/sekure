# Contributing to Sekure

- **Run tests:** `uv run --no-project --with pytest --with pytest-cov python -m pytest --cov=sekure --cov-fail-under=80`
- **Runtime code** (`sekure/`, `hooks/`, `bin/`) is Python ≥3.11 **stdlib only**. Hooks must exit 0, never crash, and stay within their latency budgets (`tests/test_hooks_contract.py`).
- **Writes into user repos** go through `fsutil.safe_write`, which refuses symlinks and paths outside the root. Treat every repo file as untrusted input.
- **The always-on budget is a hard limit.** `sekure/templates/agents_core.md`, skill descriptions and the session block must pass `python -I bin/sekure budget --agents-md sekure/templates/agents_core.md`.
- **New or changed skills** must pass `tests/test_content.py`: a "Use when… Not for…" description, unique `metadata.triggers`, a `Next:` handoff, and long procedures in `references/`.
- **Vendored files in `skills/*/references/`** start with "Adapted from …". Don't hand-edit them; re-vendor from upstream and keep `NOTICE.md` current.
- **Write tests first.** Commit messages follow `<type>: <description>`.
