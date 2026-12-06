"""Staged, reversible migration of the user's ~/.claude config (never deletes; moves into backups)."""
from __future__ import annotations

import hashlib
import json
import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import paths


class MigrateError(ValueError):
    """Raised when a migration step cannot proceed safely."""


@dataclass(frozen=True)
class Plan:
    settings_hash: str
    plugin_changes: tuple[str, ...]
    moves: tuple[tuple[Path, str], ...]
    rules_tokens: int
    plugin_skill_counts: dict[str, int]


def load_config() -> dict:
    text = (paths.package_dir() / "migrate.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["stage1"]


def claude_dir() -> Path:
    return Path.home() / ".claude"


def settings_hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:16]


def read_settings(home: Path) -> tuple[bytes, dict]:
    """Return the raw bytes and parsed object of settings.json; a missing file is `{}`."""
    path = home / ".claude" / "settings.json"
    if not path.exists() and not path.is_symlink():
        return b"", {}
    raw = path.read_bytes()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MigrateError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise MigrateError(f"{path} must contain a JSON object")
    return raw, data


def _enabled_plugins(data: dict) -> dict:
    enabled = data.get("enabledPlugins")
    return enabled if isinstance(enabled, dict) else {}


def _plugin_changes(data: dict, disable: set[str]) -> tuple[str, ...]:
    return tuple(
        key for key, value in _enabled_plugins(data).items()
        if value is True and key.split("@", 1)[0] in disable
    )


def _rules_tokens(rules: Path) -> int:
    total = 0
    for md in rules.rglob("*.md"):
        if md.is_file() and not md.is_symlink():
            total += math.ceil(len(md.read_text(encoding="utf-8", errors="replace")) / 4)
    return total


def _skill_count(claude: Path, plugin: str) -> int:
    return sum(1 for _ in (claude / "plugins" / "cache").glob(f"*/{plugin}/*/skills/*/SKILL.md"))


def build_plan(home: Path, cfg: dict) -> Plan:
    raw, data = read_settings(home)
    claude = home / ".claude"
    disable = set(cfg["disable_plugins"])
    moves: list[tuple[Path, str]] = []
    rules_tokens = 0
    rules = claude / cfg["archive_rules_dir"]
    if rules.is_symlink():
        raise MigrateError(f"{rules} is a symlink; refusing to archive it")
    if rules.is_dir():
        moves.append((rules, "rules"))
        rules_tokens = _rules_tokens(rules)
    for name in cfg["library_skills"]:
        entry = claude / "skills" / name
        if entry.is_symlink() or entry.exists():
            moves.append((entry, f"library/{name}"))
    return Plan(
        settings_hash=settings_hash(raw),
        plugin_changes=_plugin_changes(data, disable),
        moves=tuple(moves),
        rules_tokens=rules_tokens,
        plugin_skill_counts={name: _skill_count(claude, name) for name in sorted(disable)},
    )


def render_plan(plan: Plan) -> str:
    lines = ["Plugins to disable (stay installed):"]
    lines += [f"  - {key}" for key in plan.plugin_changes] or ["  (none)"]
    lines.append("Moves (nothing is deleted):")
    lines += [f"  - {src} -> {label}" for src, label in plan.moves] or ["  (none)"]
    lines.append(f"Always-on rules tokens saved: ~{plan.rules_tokens}")
    lines.append("Skills removed per plugin:")
    lines += [f"  - {name}: {count}" for name, count in plan.plugin_skill_counts.items()]
    lines.append(f"plan hash: {plan.settings_hash}")
    return "\n".join(lines)
