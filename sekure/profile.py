"""Profile resolution: preset chain -> overrides -> invariants."""
from __future__ import annotations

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


def _find_preset(name: str, dirs: list[Path]) -> Path:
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


def build_profile(raw: dict[str, Any], dirs: list[Path] | None = None) -> Profile:
    preset = raw.get("preset", DEFAULT_PRESET)
    priorities = tuple(raw.get("priorities", PRIORITIES))
    unknown = [p for p in priorities if p not in PRIORITIES]
    if unknown:
        raise ProfileError(f"unknown priorities: {unknown}; allowed: {list(PRIORITIES)}")
    overrides = raw.get("overrides", {})
    if not isinstance(overrides, dict):
        raise ProfileError("[overrides] must be a table")
    base = resolve_preset(preset, dirs)
    unknown_sections = sorted({k.split(".")[0] for k in overrides} - set(base))
    if unknown_sections:
        raise ProfileError(f"overrides target unknown sections: {unknown_sections}")
    config, violations = apply_invariants(deep_merge(base, unflatten(overrides)))
    critical = tuple(dict.fromkeys([*DEFAULT_CRITICAL_PATHS, *raw.get("critical_paths", [])]))
    return Profile(
        sekure_version=str(raw.get("sekure_version", "")),
        preset=preset,
        priorities=priorities,
        critical_paths=critical,
        team=bool(raw.get("team", False)),
        stack=dict(raw.get("stack", {})),
        features=dict(raw.get("features", {})),
        config=config,
        violations=violations,
    )


def load_profile(root: Path, dirs: list[Path] | None = None) -> Profile | None:
    path = paths.profile_path(root)
    if not path.is_file():
        return None
    return build_profile(read_toml(path), dirs)
