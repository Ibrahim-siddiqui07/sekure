"""Probe external tools once; hooks read the cache, never probe on the hot path."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone

from . import paths

_VERSION = re.compile(r"\d+\.\d+(?:\.\d+)?")
PROBE_TIMEOUT_S = 5


@dataclass(frozen=True)
class Tool:
    name: str
    check: tuple[str, ...]
    install: tuple[tuple[str, ...], ...]
    license: str
    used_by: tuple[str, ...]
    tested_version: str


@dataclass(frozen=True)
class ProbeResult:
    name: str
    ok: bool
    version: str
    path: str


def load_registry() -> dict[str, Tool]:
    data = tomllib.loads((paths.package_dir() / "deps.toml").read_text(encoding="utf-8"))
    return {
        name: Tool(
            name=name,
            check=tuple(spec["check"]),
            install=tuple(tuple(step) for step in spec["install"]),
            license=spec["license"],
            used_by=tuple(spec.get("used_by", [])),
            tested_version=spec.get("tested_version", ""),
        )
        for name, spec in data["tools"].items()
    }


def probe(tool: Tool) -> ProbeResult:
    executable = shutil.which(tool.check[0])
    if executable is None:
        return ProbeResult(tool.name, False, "", "")
    try:
        out = subprocess.run(
            [executable, *tool.check[1:]],
            capture_output=True, text=True, timeout=PROBE_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ProbeResult(tool.name, False, "", executable)
    found = _VERSION.search(out.stdout + out.stderr)
    return ProbeResult(tool.name, out.returncode == 0, found.group(0) if found else "", executable)


def probe_all(registry: dict[str, Tool]) -> dict[str, ProbeResult]:
    with ThreadPoolExecutor(max_workers=max(1, len(registry))) as pool:
        return dict(zip(registry, pool.map(probe, registry.values())))


def write_cache(results: dict[str, ProbeResult]) -> None:
    target = paths.doctor_cache_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "tools": {n: {"ok": r.ok, "version": r.version, "path": r.path} for n, r in results.items()},
    }
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, target)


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
