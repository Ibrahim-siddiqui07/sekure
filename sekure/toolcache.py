"""Read-only view of the doctor cache. Kept import-light: hooks load this on the hot path."""
from __future__ import annotations

import json

from . import paths


def read_cache() -> dict[str, bool] | None:
    try:
        data = json.loads(paths.doctor_cache_path().read_text(encoding="utf-8"))
        return {name: bool(info.get("ok")) for name, info in data["tools"].items()}
    except (OSError, ValueError, KeyError, AttributeError):
        return None


def missing(cache: dict[str, bool] | None, required: tuple[str, ...]) -> tuple[str, ...]:
    if cache is None:
        return ()
    return tuple(name for name in required if name in cache and not cache[name])
