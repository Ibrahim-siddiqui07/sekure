"""Package existence check (Phase 3b): deny an install of a name the public registry has never seen.

A deny needs all of: a definite 404 from the public registry, a confident parse, no custom registry for that name,
no local workspace that could provide it, and (for a scoped npm name) no npmjs login, since npm answers 404 for
private packages fetched without auth. Everything uncertain asks. A package younger than 14 days asks too.

This module imports nothing heavy: config, cache and network modules load only once an install is found, so other
commands pay nothing.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from . import pkg_parse
from .types import Finding

BUDGET_S = 1.5
_LABEL = {"npm": "npm", "pypi": "PyPI"}
_ORDER = {"pkg.missing": 0, "ask.pkg-young": 1, "ask.pkg-unverified": 2}
_MISSING_HINT = "check the spelling; if it is private, configure its registry"
_YOUNG_HINT = "new packages are a common malware vector; review it before installing"
_UNVERIFIED_HINT = "confirm the package and where it comes from before approving"


def _asked(question, *args) -> bool:
    """A config question; any failure answers yes, so a config we could not read never turns into a deny."""
    try:
        return bool(question(*args))
    except Exception:  # noqa: BLE001 - a config we could not read must ask, never deny
        return True


def _missing(request: pkg_parse.InstallRequest, name: str, view) -> Finding:
    label = _LABEL[request.ecosystem]
    doubt = request.doubt
    if not doubt and request.ecosystem == "npm" and name.startswith("@") and _asked(view.npm_auth, request):
        doubt = "an npm login is configured, so it may be a private package"
    if not doubt and _asked(view.workspace, request):
        doubt = "a local workspace may provide it"
    if doubt:
        return Finding("ask.pkg-unverified",
                       f"`{name}` was not found on the public {label} registry, but {doubt}", _MISSING_HINT)
    return Finding("pkg.missing",
                   f"{label} package `{name}` does not exist on the public registry (possible hallucinated name)",
                   _MISSING_HINT)


def _young(name: str, created: str, now: datetime) -> Finding:
    try:
        stamp = datetime.fromisoformat(created)
        days = (now - (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc))).days
    except ValueError:
        days = -1
    when = "recently" if days < 0 else "today" if days == 0 else "1 day ago" if days == 1 else f"{days} days ago"
    return Finding("ask.pkg-young", f"`{name}` was first published {when}", _YOUNG_HINT)


def check(command: str, cwd: Path, env: Mapping[str, str] | None = None, budget_s: float = BUDGET_S,
          now: datetime | None = None) -> list[Finding]:
    """Findings for every install in `command`, denies first. Network and config failures are asks."""
    requests = pkg_parse.parse(command)
    if not requests:
        return []
    from . import pkg_cache, registry_config  # deferred: only installs pay for them

    env = os.environ if env is None else env
    now = now or datetime.now(timezone.utc)
    view = registry_config.Registries(cwd, env)
    findings: list[Finding] = []
    targets: dict[tuple[str, str], list[pkg_parse.InstallRequest]] = {}
    for request in requests:
        if request.unverifiable:
            specs = ", ".join(f"`{spec}`" for spec in request.unverifiable)
            plural = "specs" if len(request.unverifiable) > 1 else "spec"
            findings.append(Finding("ask.pkg-unverified",
                                    f"cannot check {_LABEL[request.ecosystem]} package {plural} {specs}",
                                    _UNVERIFIED_HINT))
        for name in request.names:
            if not _asked(view.custom, request, name):
                targets.setdefault((request.ecosystem, name), []).append(request)
    if targets:
        cache = pkg_cache.Cache(cwd, now.timestamp(), env)
        results = {key: cache.get(key) for key in targets}
        pending = [key for key, found in results.items() if found is None]
        if pending:
            from . import pkg_registry

            fresh = pkg_registry.lookup_all(pending, budget_s, now)
            results.update(fresh)
            cache.put(fresh)
        for (ecosystem, name), users in targets.items():
            found = results[(ecosystem, name)]
            if found is None or found.state == "old":
                continue
            if found.state == "missing":
                verdicts = [_missing(request, name, view) for request in users]
                findings.append(min(verdicts, key=lambda f: _ORDER[f.rule_id]))
            elif found.state == "young":
                findings.append(_young(name, found.created, now))
            else:
                findings.append(Finding("ask.pkg-unverified",
                                        f"could not check {_LABEL[ecosystem]} package `{name}`: {found.reason}",
                                        _UNVERIFIED_HINT))
    return sorted(findings, key=lambda f: _ORDER[f.rule_id])
