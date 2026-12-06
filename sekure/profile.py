"""Profile resolution: preset chain -> overrides -> invariants."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import paths

PRIORITIES = ("security", "speed", "performance", "readability", "cost")
DEFAULT_PRESET = "balanced"
DEFAULT_CRITICAL_PATHS = (
    "**/auth/**",
    "**/session*/**",
    "**/payment*/**",
    "**/billing/**",
    "**/checkout/**",
    "**/crypto/**",
    "**/secrets/**",
    "**/permissions/**",
    "**/rbac/**",
    "**/migrations/**",
    "infra/**",
    "terraform/**",
    ".github/workflows/**",
    ".claude/**",
    ".mcp.json",
)
INVARIANTS: dict[str, Any] = {"critical.model": "opus", "hooks.block_tier": True}
_PRESET_NAME = re.compile(r"^[a-z0-9-]+$")
_PRESET_META_KEYS = ("extends", "description")


class ProfileError(ValueError):
    """Raised for any invalid preset or profile content."""


@dataclass(frozen=True)
class Profile:
    sekure_version: str
    preset: str
    priorities: tuple[str, ...]
    critical_paths: tuple[str, ...]
    team: bool
    stack: dict[str, Any]
    features: dict[str, Any]
    config: dict[str, Any]
    violations: tuple[str, ...] = ()

    def disabled_skills(self) -> frozenset[str]:
        disabled = set(self.config.get("skills", {}).get("disabled", []))
        if self.features.get("browser") is False:
            disabled.add("browser")
        if self.features.get("vault") is False:
            disabled.add("vault")
        return frozenset(disabled)


def preset_dirs() -> list[Path]:
    return [paths.sekure_home() / "presets", paths.package_dir() / "presets"]


def read_toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ProfileError(f"{path}: invalid TOML: {exc}") from exc


def deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def unflatten(flat: dict[str, Any]) -> dict[str, Any]:
    nested: dict[str, Any] = {}
    for dotted, value in flat.items():
        nested = deep_merge(nested, _nest(dotted.split("."), value))
    return nested


def _nest(parts: list[str], value: Any) -> dict[str, Any]:
    return {parts[0]: value} if len(parts) == 1 else {parts[0]: _nest(parts[1:], value)}


def _get(cfg: dict[str, Any], dotted: str) -> Any:
    node: Any = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _check_preset_name(name: Any, field: str) -> str:
    if not isinstance(name, str) or not _PRESET_NAME.fullmatch(name):
        raise ProfileError(f"{field} must match [a-z0-9-]+, got {name!r}")
    return name


def _find_preset(name: str, dirs: list[Path]) -> Path:
    _check_preset_name(name, "preset")
    for directory in dirs:
        candidate = directory / f"{name}.toml"
        if candidate.is_file():
            return candidate
    searched = ", ".join(str(d) for d in dirs)
    raise ProfileError(f"unknown preset '{name}' (searched: {searched})")


def resolve_preset(name: str, dirs: list[Path] | None = None) -> dict[str, Any]:
    search = dirs if dirs is not None else preset_dirs()
    chain: list[dict[str, Any]] = []
    seen: list[str] = []
    current: str | None = name
    while current:
        if current in seen:
            raise ProfileError(f"preset cycle: {' -> '.join([*seen, current])}")
        seen.append(current)
        layer = read_toml(_find_preset(current, search))
        chain.append(layer)
        current = layer.get("extends")
        if current is not None:
            _check_preset_name(current, "extends")
    resolved: dict[str, Any] = {}
    for layer in reversed(chain):
        body = {k: v for k, v in layer.items() if k not in _PRESET_META_KEYS}
        resolved = deep_merge(resolved, body)
    return resolved


def apply_invariants(cfg: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, ...]]:
    violations = tuple(
        f"{dotted}={_get(cfg, dotted)!r} ignored; invariant requires {required!r}"
        for dotted, required in INVARIANTS.items()
        if _get(cfg, dotted) is not None and _get(cfg, dotted) != required
    )
    return deep_merge(cfg, unflatten(INVARIANTS)), violations


def _typed(raw: dict[str, Any], field: str, default: Any, kind: type, label: str) -> Any:
    value = raw.get(field, default)
    if isinstance(value, bool) != (kind is bool) or not isinstance(value, kind):
        raise ProfileError(f"{field} must be {label}")
    return value


def _str_list(raw: dict[str, Any], field: str, default: Any) -> list[str]:
    value = _typed(raw, field, default, list, "a list of strings")
    if not all(isinstance(item, str) for item in value):
        raise ProfileError(f"{field} must be a list of strings")
    return value


def build_profile(raw: dict[str, Any], dirs: list[Path] | None = None) -> Profile:
    preset = _typed(raw, "preset", DEFAULT_PRESET, str, "a string")
    version = _typed(raw, "sekure_version", "", str, "a string")
    priorities = tuple(_str_list(raw, "priorities", list(PRIORITIES)))
    extra_critical = _str_list(raw, "critical_paths", [])
    team = _typed(raw, "team", False, bool, "true or false")
    stack = _typed(raw, "stack", {}, dict, "a table")
    features = _typed(raw, "features", {}, dict, "a table")
    if not all(isinstance(v, bool) for v in features.values()):
        raise ProfileError("features values must be true or false")
    unknown = [p for p in priorities if p not in PRIORITIES]
    if unknown:
        raise ProfileError(f"unknown priorities: {unknown}; allowed: {list(PRIORITIES)}")
    overrides = _typed(raw, "overrides", {}, dict, "a table")
    _check_preset_name(preset, "preset")
    base = resolve_preset(preset, dirs)
    unknown_sections = sorted({k.split(".")[0] for k in overrides} - set(base))
    if unknown_sections:
        raise ProfileError(f"overrides target unknown sections: {unknown_sections}")
    config, violations = apply_invariants(deep_merge(base, unflatten(overrides)))
    critical = tuple(dict.fromkeys([*DEFAULT_CRITICAL_PATHS, *extra_critical]))
    return Profile(
        sekure_version=version,
        preset=preset,
        priorities=priorities,
        critical_paths=critical,
        team=team,
        stack=dict(stack),
        features=dict(features),
        config=config,
        violations=violations,
    )


def load_profile(root: Path, dirs: list[Path] | None = None) -> Profile | None:
    path = paths.profile_path(root)
    if not path.is_file():
        return None
    return build_profile(read_toml(path), dirs)
