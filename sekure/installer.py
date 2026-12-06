"""One-time machine setup: install missing pinned tools; offer the status line."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Callable

from . import paths
from .doctor import ProbeResult, Tool
from .onboard import Change, OnboardError, check_settings_shape



def statusline_setting() -> dict[str, str]:
    # The status line runs outside the Bash tool, where the plugin's bin/ is not on PATH,
    # so it needs an absolute path. Known limitation: re-run `sekure setup --statusline`
    # after a plugin update moves the install directory.
    return {"type": "command", "command": f'python3 -I "{paths.plugin_root() / "bin" / "sekure"}" statusline'}


def install_plan(
    registry: dict[str, Tool], probes: dict[str, ProbeResult], chrome: str | None = None
) -> list[tuple[str, ...]]:
    plan: list[tuple[str, ...]] = []
    for name, tool in registry.items():
        if probes[name].ok:
            continue
        plan.extend(tool.install)
        if tool.browser_download and chrome is None:
            plan.append(tool.browser_download)
    return plan


def default_runner(argv: tuple[str, ...]) -> int:
    return subprocess.run(list(argv), check=False).returncode


def run_plan(plan: list[tuple[str, ...]], runner: Callable[[tuple[str, ...]], int] = default_runner) -> tuple[str, ...] | None:
    for step in plan:
        if runner(step) != 0:
            return step
    return None


def statusline_change(settings: Path) -> Change | None:
    before = settings.read_text(encoding="utf-8") if settings.is_file() else None
    try:
        data = json.loads(before) if before else {}
    except ValueError as exc:
        raise OnboardError(f"{settings}: invalid JSON ({exc})") from exc
    check_settings_shape(data, settings)
    if "statusLine" in data:
        return None
    return Change(settings, before, json.dumps({**data, "statusLine": statusline_setting()}, indent=2) + "\n")
