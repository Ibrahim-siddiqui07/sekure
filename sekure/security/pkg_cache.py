"""Per-user cache of registry facts: ~/.sekure/pkgcache.json, under the same trust rules as the allow-list.

A project can move HOME (its settings `env` block) or plant files, so the cache is used only when HOME is the
account's home and neither the directory nor the file is a symlink, owned by someone else, or inside the project.
An untrusted cache is neither read nor written. Entries are facts, not decisions (a cached `missing` still goes
through the confidence and login checks), every entry is validated on load, and errors are never stored.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Mapping

from .. import fsutil
from . import allow
from .types import Lookup

MAX_BYTES = 1024 * 1024
MAX_ENTRIES = 2000
TTL = {"old": 7 * 86400.0, "young": 3600.0, "missing": 3600.0}  # age only grows; new names may appear any minute
_FUTURE_SLACK = 60.0
# Settings that change what answers a lookup (a proxy or CA bundle can serve anything). Entries made under them
# live in their own namespace, so one project's proxy cannot poison what another project reads.
NETWORK_ENV = ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR",
               "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")


def namespace(env: Mapping[str, str]) -> str:
    """'' when none of NETWORK_ENV is set, else a short hash of their values."""
    values = [f"{key}={env.get(key) or ''}" for key in NETWORK_ENV]
    if not any(env.get(key) for key in NETWORK_ENV):
        return ""
    return hashlib.sha256("\0".join(values).encode("utf-8", "surrogateescape")).hexdigest()[:12]


def _valid(entry: object, now: float) -> bool:
    if not isinstance(entry, dict) or entry.get("state") not in TTL:
        return False
    at, created = entry.get("at"), entry.get("created", "")
    if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at) or at > now + _FUTURE_SLACK:
        return False
    if not isinstance(created, str) or len(created) > 40:
        return False
    if created:
        try:
            datetime.fromisoformat(created)
        except ValueError:
            return False
    return entry["state"] != "young" or bool(created)


class Cache:
    def __init__(self, cwd: Path, now: float, env: Mapping[str, str] | None = None) -> None:
        self.cwd = Path(cwd)
        self.now = now
        self.space = namespace(env or {})
        self.entries: dict[str, dict] = {}
        self.path = self._location(create=False)
        if self.path is not None:
            self.entries = self._load(self.path)

    def _location(self, create: bool) -> Path | None:
        """The trusted cache file (it may not exist yet), or None."""
        try:
            home = Path.home()
            directory = home / ".sekure"
            if not directory.exists() and not directory.is_symlink():
                if not create or allow.trusted(home, self.cwd) is None:
                    return None
                directory.mkdir(mode=0o700)
            if allow.trusted(directory, self.cwd) is None:
                return None
            target = directory / "pkgcache.json"
            if (target.exists() or target.is_symlink()) and allow.trusted(target, self.cwd) is None:
                return None
            return target
        except (OSError, KeyError, RuntimeError):
            return None

    def _load(self, path: Path) -> dict[str, dict]:
        try:
            raw = fsutil.read_capped(path, MAX_BYTES)
            data = json.loads(raw) if raw else None
        except (OSError, ValueError, RecursionError):
            return {}
        if not isinstance(data, dict) or data.get("v") != 1 or not isinstance(data.get("entries"), dict):
            return {}
        return {k: v for k, v in data["entries"].items()
                if isinstance(k, str) and len(k) < 300 and _valid(v, self.now)}

    def _key(self, key: tuple[str, str]) -> str:
        plain = f"{key[0]}:{key[1]}"
        return f"{self.space}|{plain}" if self.space else plain

    def get(self, key: tuple[str, str]) -> Lookup | None:
        entry = self.entries.get(self._key(key))
        if entry is None or self.now - entry["at"] > TTL[entry["state"]]:
            return None
        return Lookup(entry["state"], created=entry.get("created", ""))

    def put(self, results: dict[tuple[str, str], Lookup]) -> None:
        """Store what the registries said; never raises (a cache that cannot be written is just slower)."""
        fresh = {self._key(k): {"state": v.state, "at": self.now, "created": v.created}
                 for k, v in results.items() if v.state in TTL}
        if not fresh:
            return
        try:
            path = self._location(create=True)
            if path is None:
                return
            entries = {k: v for k, v in self._load(path).items() if self.now - v["at"] <= TTL[v["state"]]}
            entries.update(fresh)
            if len(entries) > MAX_ENTRIES:
                keep = sorted(entries, key=lambda k: entries[k]["at"], reverse=True)[:MAX_ENTRIES]
                entries = {k: entries[k] for k in keep}
            fsutil.safe_write(path, json.dumps({"v": 1, "entries": entries}, separators=(",", ":")), path.parent)
        except (OSError, ValueError):
            return
