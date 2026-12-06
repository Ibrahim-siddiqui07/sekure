from __future__ import annotations

import os
from pathlib import Path

PROJECT_DIR = ".sekure"


def package_dir() -> Path:
    return Path(__file__).resolve().parent


def plugin_root() -> Path:
    return package_dir().parent


def sekure_home() -> Path:
    return Path(os.environ.get("SEKURE_HOME") or Path.home() / ".sekure")


def skills_dir() -> Path:
    return Path(os.environ.get("SEKURE_SKILLS_DIR") or plugin_root() / "skills")


def agents_dir() -> Path:
    return plugin_root() / "agents"


def doctor_cache_path() -> Path:
    return sekure_home() / "doctor.json"


def log_path() -> Path:
    return sekure_home() / "logs" / "hooks.log"


def profile_path(root: Path) -> Path:
    return root / PROJECT_DIR / "profile.toml"


def state_path(root: Path) -> Path:
    return root / PROJECT_DIR / "state.json"


def find_project_root(start: Path) -> Path:
    start = start.resolve()
    candidates = [start, *start.parents]
    for directory in candidates:
        if (directory / PROJECT_DIR).is_dir():
            return directory
    for directory in candidates:
        if (directory / ".git").exists():
            return directory
    return start
