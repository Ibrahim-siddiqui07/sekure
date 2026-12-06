"""User-level allow-list: ~/.sekure/allow.toml. Never read from a repo or a profile."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from .. import paths


@dataclass(frozen=True)
class AllowEntry:
    rule: str
    pattern: str
    reason: str = ""


def allow_path() -> Path:
    return paths.sekure_home() / "allow.toml"


def load() -> tuple[AllowEntry, ...]:
    """Entries from allow.toml; a missing or malformed file allows nothing."""
    try:
        data = tomllib.loads(allow_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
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
