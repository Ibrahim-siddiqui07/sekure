"""Staged, reversible migration of the user's ~/.claude config (never deletes; moves into backups)."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import tomllib
from datetime import datetime, timezone
from dataclasses import dataclass, field
from pathlib import Path

from . import fsutil, paths


class MigrateError(ValueError):
    """Raised when a migration step cannot proceed safely."""


@dataclass(frozen=True)
class Plan:
    settings_hash: str
    plugin_changes: tuple[str, ...]
    moves: tuple[tuple[Path, str], ...]
    rules_tokens: int
    plugin_skill_counts: dict[str, int]
    plan_hash: str = ""
    cfg: dict | None = field(default=None, compare=False, repr=False)


def load_config(stage: str = "1") -> dict:
    data = tomllib.loads((paths.package_dir() / "migrate.toml").read_text(encoding="utf-8"))
    key = f"stage{stage}"
    if key not in data:
        raise MigrateError(f"unknown stage '{stage}' (available: {', '.join(sorted(data))})")
    return data[key]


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
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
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


def _entry_fingerprint(path: Path) -> list:
    """A link by its target; a directory by its recursive names and file sizes; else its type."""
    if path.is_symlink():
        return ["link", os.readlink(path)]
    if path.is_dir():
        listing = []
        for p in sorted(path.rglob("*")):
            rel = str(p.relative_to(path))
            if p.is_symlink():
                listing.append([rel, "link", os.readlink(p)])
            elif p.is_file():
                listing.append([rel, "file", p.stat().st_size])
            else:
                listing.append([rel, "dir"])
        return ["dir", listing]
    return ["other", path.stat().st_size if path.exists() else -1]


def _plan_hash(settings_digest: str, plugin_changes: tuple[str, ...], moves: list[tuple[Path, str]]) -> str:
    rendered = json.dumps(
        {
            "settings": settings_digest,
            "plugins": sorted(plugin_changes),
            "moves": sorted(
                [str(src), label, src.is_symlink(), _entry_fingerprint(src)] for src, label in moves
            ),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()[:16]


def build_plan(home: Path, cfg: dict) -> Plan:
    raw, data = read_settings(home)
    claude = home / ".claude"
    disable = set(cfg["disable_plugins"])
    moves: list[tuple[Path, str]] = []
    rules_tokens = 0
    rules_dir = cfg.get("archive_rules_dir")
    rules = claude / rules_dir if rules_dir else None
    if rules is not None and rules.is_symlink():
        raise MigrateError(f"{rules} is a symlink; refusing to archive it")
    if rules is not None and rules.is_dir():
        moves.append((rules, "rules"))
        rules_tokens = _rules_tokens(rules)
    for name in cfg.get("library_skills", []):
        entry = claude / "skills" / name
        if entry.is_symlink() or entry.exists():
            moves.append((entry, f"library/{name}"))
    digest = settings_hash(raw)
    changes = _plugin_changes(data, disable)
    return Plan(
        settings_hash=digest,
        plugin_changes=changes,
        moves=tuple(moves),
        rules_tokens=rules_tokens,
        plugin_skill_counts={name: _skill_count(claude, name) for name in sorted(disable)},
        plan_hash=_plan_hash(digest, changes, moves),
        cfg=cfg,
    )


def render_plan(plan: Plan) -> str:
    lines = ["Plugins to disable (stay installed):"]
    lines += [f"  - {key}" for key in plan.plugin_changes] or ["  (none)"]
    lines.append("Moves (nothing is deleted):")
    lines += [f"  - {src} -> {label}" for src, label in plan.moves] or ["  (none)"]
    lines.append(f"Always-on rules tokens saved: ~{plan.rules_tokens}")
    lines.append("Skills removed per plugin:")
    lines += [f"  - {name}: {count}" for name, count in plan.plugin_skill_counts.items()]
    lines.append(f"plan hash: {plan.plan_hash}")
    return "\n".join(lines)


def _settings_path(home: Path) -> Path:
    return home / ".claude" / "settings.json"


def _library_dest(label: str) -> Path:
    return paths.sekure_home() / "library" / "skills" / label.split("/", 1)[1]


def _restore_source(move: dict, backup: Path) -> Path:
    """Where a moved entry currently lives (the backup, or the library for a moved real directory)."""
    label = move["to"]
    if label == "rules" or move.get("created_link"):
        return backup / label
    return _library_dest(label)


def _apply_move(src: Path, label: str, backup: Path, created_link: bool) -> None:
    if label == "rules":
        _move(src, backup / "rules")
    elif created_link:
        # Keep the original entry untouched in the backup; the library gets a fresh absolute link.
        real = os.path.realpath(src)
        _move(src, backup / label)
        dest = _library_dest(label)
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(real, dest)
    else:
        _move(src, _library_dest(label))


def _move(src: Path, dest: Path) -> None:
    """Move without following symlinks: a link moves as a link."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(dest):
        raise MigrateError(f"{dest} already exists")
    shutil.move(str(src), str(dest))


def _exists(path: Path) -> bool:
    return os.path.lexists(path)


def _disabled_settings_text(data: dict, plugins: tuple[str, ...]) -> str:
    updated = {**data, "enabledPlugins": {**data["enabledPlugins"], **{key: False for key in plugins}}}
    return json.dumps(updated, indent=2, ensure_ascii=False) + "\n"


def _write_settings_if_unchanged(home: Path, expected_digest: str, text: str) -> None:
    path = _settings_path(home)
    current = path.read_bytes() if path.exists() else b""
    if settings_hash(current) != expected_digest:
        raise MigrateError("settings.json changed while applying; it was not rewritten")
    fsutil.safe_write(path, text, root=home / ".claude")


def apply_plan(plan: Plan, home: Path, backups_root: Path, expected_hash: str, now: datetime | None = None) -> str:
    """Back up, then apply `plan`. Returns the backup id. Raises before touching anything if unsafe."""
    fresh = build_plan(home, plan.cfg if plan.cfg is not None else load_config())
    if not (fresh.plan_hash == plan.plan_hash == expected_hash):
        raise MigrateError("the plan (settings.json, plugins, or files to move) changed since plan; re-run sekure migrate plan")
    plan = fresh
    raw, data = read_settings(home)
    if _settings_path(home).is_symlink():
        raise MigrateError(f"{_settings_path(home)} is a symlink; refusing to write through it")
    for src, label in plan.moves:
        if label != "rules" and _exists(_library_dest(label)):
            raise MigrateError(f"{_library_dest(label)} already exists")
        if src.is_symlink() and not os.path.exists(src):
            raise MigrateError(f"{src} is a dangling link; fix or remove it before migrating")
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    backup = backups_root / stamp
    try:
        backup.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise MigrateError(f"backup {backup} exists; retry in a second") from exc
    (backup / "settings.json.orig").write_bytes(raw)
    new_text = _disabled_settings_text(data, plan.plugin_changes) if plan.plugin_changes else None
    applied_hash = settings_hash(new_text.encode("utf-8")) if new_text is not None else plan.settings_hash
    manifest = {
        "version": 1,
        "settings_hash": plan.settings_hash,
        "applied_settings_hash": applied_hash,
        "settings_existed": _settings_path(home).exists(),
        "plugins": list(plan.plugin_changes),
        "moves": [
            {"from": str(src), "to": label, "created_link": label != "rules" and src.is_symlink()}
            for src, label in plan.moves
        ],
    }
    (backup / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    try:
        for (src, label), entry in zip(plan.moves, manifest["moves"]):
            _apply_move(src, label, backup, entry["created_link"])
        if new_text is not None:
            _write_settings_if_unchanged(home, plan.settings_hash, new_text)
    except Exception as exc:
        raise MigrateError(
            f"apply failed part-way: {exc}. Your originals are in backup {stamp}; "
            f"undo with: sekure migrate restore {stamp}"
        ) from exc
    return stamp


BACKUP_ID = re.compile(r"\d{8}T\d{6}Z")


def _load_manifest(backup_id: str, backups_root: Path) -> tuple[Path, dict]:
    if not BACKUP_ID.fullmatch(backup_id):
        raise MigrateError(f"invalid backup id {backup_id!r}")
    backup = backups_root / backup_id
    try:
        return backup, json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise MigrateError(f"no such backup {backup_id}") from exc
    except json.JSONDecodeError as exc:
        raise MigrateError(f"backup {backup_id} has a corrupt manifest: {exc}") from exc


def _settings_edited_since_apply(manifest: dict, home: Path) -> bool:
    """True when settings.json is neither what apply wrote nor the untouched original."""
    if not manifest.get("settings_existed"):
        return False
    path = _settings_path(home)
    current = settings_hash(path.read_bytes() if path.exists() else b"")
    known = {manifest.get("applied_settings_hash"), manifest.get("settings_hash")}
    return current not in known


LIBRARY_LABEL = re.compile(r"library/[a-z0-9-]+")


def _validated_moves(manifest: object, claude: Path) -> list[dict]:
    """Return the manifest's moves with normalised paths, or raise MigrateError on anything unexpected."""
    moves = manifest.get("moves") if isinstance(manifest, dict) else None
    if not isinstance(moves, list):
        raise MigrateError("backup manifest is malformed: no list of moves")
    base = os.path.abspath(claude)
    clean = []
    for m in moves:
        if not isinstance(m, dict) or not isinstance(m.get("from"), str) or not isinstance(m.get("to"), str):
            raise MigrateError(f"backup manifest is malformed: bad move entry {m!r}")
        label = m["to"]
        if label != "rules" and not LIBRARY_LABEL.fullmatch(label):
            raise MigrateError(f"backup manifest has an unexpected move label {label!r}")
        source = os.path.abspath(m["from"])
        if source == base or os.path.commonpath([source, base]) != base:
            raise MigrateError(f"manifest path {m['from']} is outside {claude}")
        clean.append({**m, "from": source})
    return clean


def restore(backup_id: str, home: Path, backups_root: Path, force: bool = False) -> None:
    """Undo `apply_plan`. A conflicting path is an error, or (force) is displaced into the backup, never deleted."""
    backup, manifest = _load_manifest(backup_id, backups_root)
    claude = home / ".claude"
    manifest = {**manifest, "moves": _validated_moves(manifest, claude)}
    # A move whose source is gone never happened (interrupted apply) or was already restored.
    pending = [
        (m, _restore_source(m, backup), Path(m["from"]))
        for m in reversed(manifest["moves"])
        if _exists(_restore_source(m, backup))
    ]
    settings_edited = _settings_edited_since_apply(manifest, home)
    if settings_edited and not force:
        raise MigrateError(
            f"{_settings_path(home)} changed after apply; restore would overwrite your edits "
            "(use --force to restore anyway; your current file is kept in the backup)"
        )
    conflicts = [target for _, _, target in pending if _exists(target)]
    if conflicts and not force:
        raise MigrateError(f"{conflicts[0]} exists; restore would overwrite it (use --force to displace it)")
    for index, (move, source, target) in enumerate(pending):
        if _exists(target):
            _move(target, backup / "displaced" / f"{index}-{target.name}")
        _move(source, target)
        if move.get("created_link"):
            link = _library_dest(move["to"])
            if link.is_symlink():  # only the link apply created; never a directory
                link.unlink()
    if manifest.get("settings_existed"):
        original = (backup / "settings.json.orig").read_bytes().decode("utf-8")
        if settings_edited and _settings_path(home).is_file():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            displaced = backup / "displaced" / f"settings.json.{stamp}"
            displaced.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(_settings_path(home), displaced)
        fsutil.safe_write(_settings_path(home), original, root=home / ".claude")


def list_backups(backups_root: Path) -> list[str]:
    if not backups_root.is_dir():
        return []
    return sorted(p.name for p in backups_root.iterdir() if BACKUP_ID.fullmatch(p.name) and p.is_dir())
