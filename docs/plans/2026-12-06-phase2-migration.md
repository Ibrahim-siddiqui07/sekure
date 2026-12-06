# Sekure Phase 2: Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. TDD for every task: failing test, then implementation, then pass, then commit. Python ≥3.11 **stdlib only**.

**Goal:** Ship `sekure migrate plan|apply|restore|list`, a project-scoped skill library (`sekure skills enable|disable|list`), and two ported core rules. Everything follows `docs/specs/2026-12-06-phase2-migration-design.md`.

**Test command (PYTEST):** `uv run --no-project --with pytest --with pytest-cov python -m pytest --cov=sekure --cov-fail-under=80`. The suite must stay green after every task. **Tests must never read or write the real `~/.claude` or `~/.sekure`.** Use `monkeypatch.setenv("HOME", tmp)`; `Path.home()` follows `HOME`. The autouse `isolated_home` fixture already isolates `SEKURE_HOME`.

---

## Task 1: Migration config (data, not code)
`sekure/migrate.toml`, added to package-data in `pyproject.toml`:
```toml
[stage1]
# Plugin names (the part before "@" in enabledPlugins keys) to disable.
disable_plugins = ["everything-claude-code", "python-development", "javascript-typescript",
                   "backend-development", "cloud-infrastructure", "security-scanning",
                   "comprehensive-review", "full-stack-orchestration"]
archive_rules_dir = "rules"
# Skills in ~/.claude/skills to move into the Sekure skill library (project-scoped from now on).
library_skills = ["api-security-testing", "application-security-testing", "ci-security-scanning-with-strix",
                  "find-security-vulnerabilities-in-code", "fix-security-vulnerabilities-with-strix",
                  "managed-pentesting-with-strix", "owasp-top-10-testing", "penetration-testing-with-strix",
                  "web-app-penetration-testing"]
```
Test: the file loads, and the lists are non-empty and unique.

## Task 2: `sekure/migrate.py`: plan (read-only)
- `claude_dir() -> Path`: `Path.home() / ".claude"`.
- `settings_hash(raw: bytes) -> str`: sha256 hex, first 16 characters.
- `@dataclass(frozen=True) class Plan`:
  - `settings_hash: str`
  - `plugin_changes: tuple[str, ...]`: enabledPlugins keys going from true to false
  - `moves: tuple[tuple[Path, str], ...]`: (absolute source, destination label `rules` or `library/<name>`)
  - `rules_tokens: int`
  - `plugin_skill_counts: dict[str, int]`
- `build_plan(home: Path, cfg: dict) -> Plan`:
  - **settings.json:** read it. If it's missing, treat it as `{}`, hashed over b"". If it's invalid JSON or not an object, raise `MigrateError`.
  - **plugin_changes:** keys in `enabledPlugins` whose name before `@` is in `disable_plugins` and whose value is `true`.
  - **Rules dir:** if `home/.claude/rules` exists and is not a symlink, it becomes a move. `rules_tokens` = the sum of `ceil(chars/4)` over `*.md` files, recursive.
  - **Library skills:** each entry in `home/.claude/skills/` with a name in `library_skills` becomes a move. It may be a symlink or a dir; the symlink itself is moved, never its target.
  - **plugin_skill_counts:** for each disabled plugin, count `SKILL.md` files under `home/.claude/plugins/cache/*/<name>/*/skills/*/`. This is best effort; 0 if absent.
- `render_plan(plan) -> str`: human-readable, listing each change, the rules tokens saved, the skills removed per plugin, and `plan hash: <h>`.

Tests:
- Fake home with settings (enabledPlugins mixing targets and keepers), a rules dir, a strix symlink plus a real dir skill, and a plugin cache with 3 SKILL.md files.
- Keepers (`superpowers@x`) are untouched.
- Already-false plugins are not listed.
- A symlinked rules dir is refused (`MigrateError`).
- Invalid JSON raises `MigrateError`.
- `build_plan` never writes anything: compare a directory snapshot before and after.

## Task 3: apply with backup
`apply_plan(plan, home, backups_root, expected_hash, now=datetime.now(timezone.utc)) -> str` (returns the backup id `YYYYMMDDTHHMMSSZ`):
1. Re-read settings. If `settings_hash != expected_hash` or `!= plan.settings_hash`, raise `MigrateError("settings.json changed since plan; re-run sekure migrate plan")`.
2. Create `backups_root/<id>/` with `exist_ok=False`.
3. Copy the original settings bytes to `settings.json.orig`.
4. Write `manifest.json`: `{"version":1,"settings_hash":…,"plugins":[…],"moves":[{"from":abs,"to":rel}]}`.
5. Execute the moves:
   - `rules` goes to `<backup>/rules`.
   - `library/<name>` goes to `paths.sekure_home()/library/skills/<name>`. If that already exists, raise `MigrateError`.
   - Use `os.rename` / `shutil.move` and never follow symlinks: a symlink is moved as a link.
6. Write the new settings: the same JSON with the listed plugins set to `false`, indented 2, trailing newline. Write it via `fsutil.safe_write(path, text, root=home/".claude")`.

If any step after 2 fails, raise. The backup folder still holds the manifest, so `restore` can recover.

Tests:
- Happy path: settings updated, rules moved, symlink moved as a symlink (target untouched), manifest correct.
- Hash mismatch → error, nothing changed.
- Library collision → error.
- `~/.claude/settings.json` that is a symlink → refused (safe_write).

## Task 4: restore and list
`restore(backup_id, home, backups_root, force=False)`:
1. Validate that `backup_id` matches `^\d{8}T\d{6}Z$` (no path traversal).
2. Read the manifest.
3. For each move in reverse order: if the destination (original location) exists, raise `MigrateError` unless `force`. Otherwise move it back from the backup or library.
4. Write `settings.json.orig` bytes back to `home/.claude/settings.json` (safe_write with the original text).

`list_backups(backups_root) -> list[str]`, sorted.

Tests:
- Plan, apply, then restore gives a byte-identical settings file, the rules dir restored, and the symlink restored pointing at the same target.
- Conflict without force → error.
- A bad id like `../x` → error.

## Task 5: skill library (project-scoped skills)
`sekure/library.py`:
- `library_dir() = paths.sekure_home()/"library"/"skills"`
- `list_library() -> list[str]`
- `enable(root, name)`: creates the symlink `root/.claude/skills/<name>` pointing at `library_dir()/<name>`. It refuses if `name` doesn't match `^[a-z0-9-]+$`, isn't in the library, or the destination exists. It also appends `.claude/skills/<name>` to `root/.git/info/exclude` when `.git` is a dir, so the personal path is never committed.
- `disable(root, name)`: removes the symlink only, and only if it is a symlink into the library.

Tests cover each case, including that `.git/info/exclude` is updated once (idempotent).

## Task 6: CLI
- `sekure migrate plan` prints `render_plan`.
- `sekure migrate apply --plan-hash H` applies and prints the backup id plus the restore command.
- `sekure migrate restore ID [--force]`.
- `sekure migrate list`.
- `sekure skills list|enable NAME|disable NAME [--root]`.

`MigrateError` maps to exit 2. Add CLI tests on a fake home.

## Task 7: Core rules port
In `sekure/templates/agents_core.md` under "Code quality", add exactly:
- `- Prefer immutable data: return new values instead of mutating inputs.`
- `- No magic numbers or hardcoded config; use named constants or configuration.`

`tests/test_content.py` (budget) must still pass.

## Task 8: Docs
- README: a "Migrating from other plugins" section covering plan, apply and restore, plus `sekure skills`.
- Spec: no change.

Commit after each task with `feat:`/`test:`/`docs:` messages. Each message ends with a blank line, then:
`Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>`
