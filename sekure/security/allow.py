"""User-level allow-list: ~/.sekure/allow.toml. Never read from a repo, a profile or a path an env var chooses.

A project can set environment variables for the hook (the `env` block of its .claude/settings.json), so the
location ignores SEKURE_HOME. HOME itself can be set that way too, hence the file is refused when HOME is not the
account's home (passwd), when it resolves inside the project (cwd or its git root), when it is a symlink, or when
another user owns it.
"""
from __future__ import annotations

import os
import pwd
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AllowEntry:
    rule: str
    pattern: str
    reason: str = ""


def allow_path() -> Path:
    return Path.home() / ".sekure" / "allow.toml"


def account_home() -> Path:
    """The home directory in the passwd database: unlike HOME, no project env block can change it."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def _project_roots(cwd: Path) -> list[Path]:
    start = cwd.resolve()
    roots = [start]
    for directory in (start, *start.parents):
        if (directory / ".git").exists():
            roots.append(directory)
            break
    return roots


def trusted(path: Path, cwd: Path | None) -> Path | None:
    """`path` resolved, or None when it must not be trusted: HOME is not the account's home, the path is a
    symlink, another user owns it, or it resolves inside the project. Used for every per-user sekure file
    (allow-list, package cache). Raises OSError when the path does not exist."""
    if path.is_symlink() or Path.home().resolve() != account_home().resolve():
        return None  # HOME was moved (a repo's env block can set it): only the account's own home is trusted
    resolved = path.resolve(strict=True)
    if cwd is not None and any(resolved.is_relative_to(root) for root in _project_roots(cwd)):
        return None
    if resolved.stat().st_uid != os.getuid():
        return None
    return resolved


def load(cwd: Path | None = None) -> tuple[AllowEntry, ...]:
    """Entries from allow.toml; a missing, untrusted or malformed file allows nothing."""
    try:
        found = trusted(allow_path(), cwd)
        if found is None:
            return ()
        data = tomllib.loads(found.read_text(encoding="utf-8"))
    except (OSError, KeyError, ValueError, RuntimeError):
        return ()
    raw = data.get("allow", [])
    if not isinstance(raw, list):
        return ()
    entries = []
    for item in raw:
        if isinstance(item, dict) and isinstance(item.get("rule"), str) and isinstance(item.get("pattern"), str):
            entries.append(AllowEntry(item["rule"], item["pattern"], str(item.get("reason", ""))))
    return tuple(entries)


def is_allowed(rule_id: str, subject: str, entries: tuple[AllowEntry, ...]) -> bool:
    """Exact match on the whole command (or file path), for this rule id only."""
    return any(e.rule == rule_id and e.pattern.strip() == subject.strip() for e in entries)
