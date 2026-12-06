"""Reuse the system Chrome for agent-browser instead of downloading Chrome for Testing."""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Callable, Mapping, Sequence

ENV_VAR = "AGENT_BROWSER_EXECUTABLE_PATH"
_CHROME_APP = "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
_CHROMIUM_APP = "Applications/Chromium.app/Contents/MacOS/Chromium"
_WHICH_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")


def default_candidates() -> tuple[Path, ...]:
    return (Path("/") / _CHROME_APP, Path.home() / _CHROME_APP, Path("/") / _CHROMIUM_APP)


def _is_exe(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def chrome_path(
    env: Mapping[str, str] | None = None,
    candidates: Sequence[Path] | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> str | None:
    env = os.environ if env is None else env
    candidates = default_candidates() if candidates is None else candidates
    configured = env.get(ENV_VAR)
    if configured and _is_exe(Path(configured)):
        return configured
    for candidate in candidates:
        if _is_exe(Path(candidate)):
            return str(candidate)
    for name in _WHICH_NAMES:
        found = which(name)
        if found:
            return found
    return None


def agent_browser_argv(args: Sequence[str], chrome: str | None) -> list[str]:
    if chrome:
        return ["agent-browser", "--executable-path", chrome, *args]
    return ["agent-browser", *args]
