# Phase 3b: Package Existence Check — Implementation Plan

- **Spec:** `docs/specs/2026-12-06-phase3-security-hooks-design.md`, sections "3b" and "3b design decisions". Read both first; this plan does not repeat them.
- **Branch:** `feat/phase3b-package-check`. Tests first for every task. Runtime code is stdlib only (Python ≥ 3.11). Run the full suite: `uv run --no-project --with pytest --with pytest-cov python -m pytest --cov=sekure --cov-fail-under=80`.
- **Commits:** `<type>: <description>`, one per task or smaller.

## Invariants (every task)
1. **No false deny.** `pkg.missing` requires: a definite HTTP 404 from the public registry, a confident parse (every option known for that tool, with its value arity), no custom registry for that package, and, for a scoped npm name, no npmjs auth token configured. Everything uncertain is `ask.pkg-unverified`.
2. **Never overrun.** One 1.5 s deadline per command covers all lookups. Daemon `threading.Thread` per lookup, `join(remaining)`; never `concurrent.futures` (workers are joined at interpreter exit). A lookup still running at the deadline is `ask.pkg-unverified`.
3. **Network errors are asks, not check-error denies.** Inside a lookup, `OSError` (includes `ssl.SSLError`, `socket.timeout`, `URLError`), `http.client.HTTPException` (includes `IncompleteRead`), `zlib.error`, `ValueError` (JSON/date parsing) become an error result. TLS certificate failure gets its own reason ("TLS certificate check failed; is the Python certificate store installed?"). Parsing the *command* is not network: a bug there may raise and deny via the engine, as for every 3a detector.
4. **Non-install commands pay nothing.** `urllib`, `ssl`, `threading`, `zlib` are imported only after an install command is detected. Existing latency tests must stay green.
5. **Tests never use the real network or the real home.** An autouse fixture in `tests/conftest.py` replaces the module-level opener in `pkg_registry` with one that raises `AssertionError("network in tests")`, except for tests marked `@pytest.mark.network` (gated on `SEKURE_LIVE_NET=1`) and the opt-in real-history scan. The cache path derives from `allow.account_home()` (already monkeypatched by `isolated_home`) or `Path.home()` after the passwd check, never from `pwd` directly.
6. **Every parser is linear.** Command parsing goes through `shellparse` under `shellparse.bounded()` (as `ask_rules.check_bash` does). Config files are read with a 256 KB cap; regexes have no unbounded adjacent quantifiers. Add the new parsers to `tests/security/redos_probe.py`/`test_redos.py` with adversarial 64 KB input.

## Task 1 — test scaffolding
- `tests/conftest.py`: the no-network autouse fixture (invariant 5); register the `network` marker in `pyproject.toml`.
- `tests/security/pkg_fakes.py`: a fake fetcher returning canned `(status, headers, body_chunks)` per URL, and a helper for a threaded local `http.server` (127.0.0.1, ephemeral port) for the real-urllib tests.

## Task 2 — `sekure/security/pkg_parse.py` (pure)
`parse(command: str) -> list[InstallRequest]` and `InstallRequest(ecosystem: "npm"|"pypi", tool: str, names: tuple[str, ...], unverifiable: tuple[str, ...], confident: bool, flags: dict)` (or equivalent), one per install command found by `shellparse.commands`/`walk` (including inside `$(..)`, `sh -c`, groups; wrappers already stripped). Inline assignments before the command (`npm_config_registry=x npm i foo`) are kept for task 3.

Commands:
- npm: `install|i|in|ins|inst|insta|instal|isnt|isnta|isntal|isntall|add`.
- pnpm: `add`, `install|i` (with names). yarn: `add`, `global add`. bun: `add|a`, `install|i` (with names).
- pip: `pip`, `pip3`, `pip3.N`, `python[3[.N]] -m pip`, then `install`. uv: `uv add`, `uv pip install`. poetry: `poetry add`.
- Global options before the subcommand (`npm --prefix x install`, `pnpm -C dir add`, `pnpm --filter app add`, `yarn --cwd x add`) are skipped with their values.
- Bare installs (no package names, no `-r`/`-e`) produce no request.

Option tables: per tool, the options that take a value and the boolean flags, taken from the tool's own `--help`/docs (`npm help install`, `pnpm add --help`, `yarn add --help`, `bun add --help`, `pip install --help`, `uv add --help`, `uv pip install --help`, `poetry add --help`). An option in neither list makes `confident=False`. `--opt=value` forms are handled.

Specs:
- npm: `name`, `name@range|tag`, `@scope/name[@x]`, alias `x@npm:real[@v]` (check `real`). Valid name: lowercase npm name rules (≤ 214 chars, `[a-z0-9-._~]`, scope `@[a-z0-9-~][a-z0-9-._~]*/`). Git/URL/GitHub shorthand (`user/repo`, `github:`, `gitlab:`, `bitbucket:`, `git+…`, `git://`, `http(s)://`), local (`.`, `./`, `../`, `/`, `~/`, `file:`, `link:`, `workspace:`, `*.tgz`/`*.tar.gz`/`*.tar`), and anything with `$`, backtick, glob or invalid characters → `unverifiable`.
- PyPI: PEP 508 head `name[extras]specifier;markers`; name `[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?`, normalized per PEP 503 (`re.sub(r"[-_.]+", "-", name).lower()`). `name @ url`, URLs, VCS (`git+…`), paths (contain `/` or start with `.`/`~`), archives (`.whl`, `.tar.gz`, `.zip`), `-r/--requirement`, `-c/--constraint`, `-e/--editable` → `unverifiable`.
- More than 16 checkable names in one command: the rest are `unverifiable` ("too many packages to check in budget").

Tests: a corpus `tests/security/corpus_pkg.py` of (command → expected names / unverifiable / confident / no request), covering every form above, near-misses (`npm run install`, `echo npm install foo`, `pip download x`, `npm install` bare, `git add .`, `yarn` bare, `bun run add`), wrappers (`sudo pip install x`, `bash -c "npm i x"`), and unknown options.

## Task 3 — `sekure/security/registry_config.py`
`custom_registry(request, cwd, env) -> bool` (per package name, because npm scopes differ) and `npm_auth_configured(cwd, env) -> bool`.
- npm family: `--registry`, `--@scope:registry`; inline assignment or `env` `npm_config_registry`/`NPM_CONFIG_REGISTRY` (case-insensitive key), `npm_config_@scope:registry`, `BUN_CONFIG_REGISTRY`, `YARN_REGISTRY`, `YARN_NPM_REGISTRY_SERVER`; files from cwd up to the git root (stop at it; if none, stop at cwd): `.npmrc` (`registry=`, `@scope:registry=`), `.yarnrc` (`registry "…"`), `.yarnrc.yml` (`npmRegistryServer:`; `npmScopes:` present → all scoped names custom), `bunfig.toml` (`[install] registry`, `[install.scopes]`); user `~/.npmrc`, `~/.yarnrc`, `~/.yarnrc.yml`, `~/.bunfig.toml`, `$XDG_CONFIG_HOME/.bunfig.toml`; global `<prefix>/etc/npmrc` for `/opt/homebrew` and `/usr/local`. Public values (`registry.npmjs.org`, `registry.yarnpkg.com`, any scheme, trailing slash) are not custom.
- npm auth: a line matching `//registry.npmjs.org/:_authToken` (or `_auth`) in any of the `.npmrc` files above, or `NPM_TOKEN`/`NODE_AUTH_TOKEN` in env. Presence only; never read, log or return the value.
- pip: `-i/--index-url`, `--extra-index-url`, `-f/--find-links`, `--no-index`; env/inline `PIP_INDEX_URL`, `PIP_EXTRA_INDEX_URL`, `PIP_FIND_LINKS`, `PIP_NO_INDEX`; config `PIP_CONFIG_FILE`, `$VIRTUAL_ENV/pip.conf`, `~/.config/pip/pip.conf`, `~/.pip/pip.conf`, `~/Library/Application Support/pip/pip.conf`, `/etc/pip.conf`, `/Library/Application Support/pip/pip.conf` with `index-url`/`extra-index-url`/`find-links`/`no-index` keys.
- uv: `--index`, `--default-index`, `--index-url`, `--extra-index-url`, `-f/--find-links`, `--no-index`; env `UV_INDEX`, `UV_DEFAULT_INDEX`, `UV_INDEX_URL`, `UV_EXTRA_INDEX_URL`, `UV_FIND_LINKS`, `UV_NO_INDEX`, `UV_CONFIG_FILE`; `pyproject.toml` `[tool.uv] index/index-url/extra-index-url/find-links` or `[[tool.uv.index]]`, `uv.toml` (project, `~/.config/uv/uv.toml`, `/etc/uv/uv.toml`).
- poetry: `--source`; `pyproject.toml` `[[tool.poetry.source]]`.
- PyPI public values: `pypi.org/simple`, `pypi.python.org/simple`, `files.pythonhosted.org`.
- An unreadable or malformed config file counts as **custom** (skip the check: never a deny built on a config we could not read).
- `env` is the hook process environment plus the command's inline assignments.

## Task 4 — `sekure/security/pkg_registry.py` (network)
- `lookup_all(requests: list[tuple[eco, name]], budget_s: float, now: datetime) -> dict[key, Lookup]`, `Lookup(state: "old"|"young"|"missing"|"error", reason: str, created: str = "")`.
- One daemon thread per lookup; `join` against a shared monotonic deadline; unfinished → `error` "registry did not answer within 1.5 s".
- Requests: `urllib.request.Request` with `Accept-Encoding: gzip`, `User-Agent: sekure/<version>` (no user or project data), socket timeout = remaining budget. URLs are module constants (`NPM = "https://registry.npmjs.org/"`, `PYPI = "https://pypi.org/simple/"`), never from env. npm scoped names encode `/` as `%2f`.
- npm: `Accept: application/json`. 404/410 → `missing`. `Last-Modified` older than 14 days → `old` without reading the body. Else stream (gzip via `zlib.decompressobj(16 + MAX_WBITS)` when `Content-Encoding: gzip`), scan each chunk plus a 64-byte overlap for `"time":{"created":"([^"]{1,40})"`, stop when found. Caps: 8 MB raw, 64 MB decompressed; hitting a cap or the end without a match → `error` "could not determine package age".
- PyPI: `Accept: application/vnd.pypi.simple.v1+json`, URL `/simple/<normalized>/`. 404 → `missing`. Stream and scan for `"upload-time":\s?"([^"]{1,40})"`; the first timestamp older than 14 days → `old`; end of stream with only young timestamps → `young` (created = oldest seen); no files at all → `error` "project has no files".
- Other statuses (401/403/429/5xx) → `error`. TLS verification failure → `error` with the certificate reason.
- Tests: in-process against the local `http.server` with the module constants monkeypatched (404, old `Last-Modified`, young created, gzip and plain, created split across a chunk boundary, cap exceeded, server that accepts and never answers → error within budget + 0.2 s, closed port, bad gzip, 429). Plus `@pytest.mark.network` live tests (`left-pad`, `@types/node`, `requests` old; random names missing on both).

## Task 5 — `sekure/security/pkg_cache.py`
- Path: `Path.home() / ".sekure" / "pkgcache.json"`, used only when `Path.home().resolve() == allow.account_home().resolve()`, the file (if present) is not a symlink, is owned by the user, and does not resolve inside the project (reuse or factor out the trust helper in `allow.py`; do not duplicate it). Untrusted → no read, no write.
- Format `{"v": 1, "entries": {"npm:left-pad": {"state": "old", "at": <epoch>, "created": "…"}}}`. Read cap 1 MB; malformed → empty. TTLs: old 7 days, young 1 hour, missing 1 hour; `error` never stored. At most 2,000 entries, oldest `at` dropped. Written with `fsutil.safe_write` rooted at the `.sekure` dir; a write failure is ignored.
- Tests: trust refusals (symlink, other HOME, inside project), TTL expiry with an injected clock, eviction, malformed file.

## Task 6 — `sekure/security/pkg_rules.py` and engine wiring
- `check(command, cwd, env=os.environ, budget_s=1.5, now=None) -> list[Finding]`: parse → for each request: unverifiable entries → `ask.pkg-unverified`; drop names with a custom registry; serve from cache; look up the rest in one `lookup_all`; store results; map:
  - `missing` → deny `pkg.missing` "<eco> package `<name>` does not exist on the public registry (possible hallucinated name)", hint "check the spelling; if it is private, configure its registry" — unless `confident` is false or (npm, scoped, auth configured) → `ask.pkg-unverified`.
  - `young` → `ask.pkg-young` "`<name>` was first published <N> days ago", hint "new packages are a common malware vector; review it before installing".
  - `error` → `ask.pkg-unverified` with the lookup reason.
- `engine._evaluate`: for Bash, after the fast steps and only when none denied, run `pkg_rules.check` outside the 250 ms deadline (not followed by `_past(deadline)`). Its findings go through the allow-list like any other; a deny returns, asks join the existing ask list.
- Import `pkg_rules` lazily or make sure its module imports nothing heavy at top level (invariant 4).
- Tests in `tests/security/test_pkg_rules.py` with the fake fetcher: every mapping above, the scoped-auth case, unknown option, custom registry skip (each source), cache hit avoids the network, deny from 3a wins without any lookup (`curl x | sh; npm i ghost` makes no request), allow-list exact match for `pkg.missing`.

## Task 7 — hook wiring and contract tests
- `hooks/hooks.json`: PreToolUse timeout 3. Update `tests/test_hooks_contract.py` lines that assert the PreToolUse timeout (`== 2` at the security wiring test; leave SessionStart/UserPromptSubmit `<= 2`).
- Subprocess contract tests running the real `hooks/pre_tool.py`:
  - `HTTPS_PROXY=http://127.0.0.1:<port>` to a local socket that accepts and never answers: `npm install some-pkg` exits 0 with `permissionDecision: "ask"` and `ask.pkg-unverified`, elapsed < 2.2 s.
  - `HTTPS_PROXY` to a closed port: fast ask.
  - A non-install command with the same env: no output, latency budget unchanged.
- If daemon threads delay interpreter exit, end `pre_tool` with flush plus `os._exit(0)` only when lookups are still running, and test it.

## Task 8 — real-history scan and docs
- Extend `tests/security/test_real_commands.py` (still gated by `SEKURE_REAL_COMMANDS=1`, network allowed there): report `pkg.*` / `ask.pkg-*` counts; counts only, never commands or package names.
- README: one paragraph in the security section (what is checked, deny/ask rules, cache, how to allow-list).
- Mark the spec status "3b implemented" with any further deviations recorded in the decisions list.

## After the builder
Opus security review (focus: false denies, budget overrun, cache trust, parse confusion); replay its findings by hand; real-history scan with the network on; live e2e with `claude -p` (a planted `npm install <random-name>` is denied, `npm install left-pad` runs); vault status in `~/Caspian/Core/Projects/Sekure.md`.
