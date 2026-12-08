from __future__ import annotations

import hashlib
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


def bundled_library_dir() -> Path:
    """Opt-in skills shipped with the plugin. They never load until `sekure skills enable` links them into a project."""
    return plugin_root() / "library"


def agents_dir() -> Path:
    return plugin_root() / "agents"


def doctor_cache_path() -> Path:
    return sekure_home() / "doctor.json"


def log_path() -> Path:
    return sekure_home() / "logs" / "hooks.log"


def profile_path(root: Path) -> Path:
    return root / PROJECT_DIR / "profile.toml"


def state_path(root: Path) -> Path:
    """Per-project runtime state lives under sekure_home(), never inside the (untrusted) repo."""
    digest = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:16]
    return sekure_home() / "projects" / f"{digest}.json"


def find_project_root(start: Path) -> Path:
    """Nearest dir with a project .sekure/, bounded by the git root.

    Machine-level homes (sekure_home() and the default ~/.sekure) share the .sekure name,
    so they are never project markers, even when SEKURE_HOME points elsewhere.
    """
    start = start.resolve()
    homes = {sekure_home().resolve(), (Path.home() / PROJECT_DIR).resolve()}
    for directory in (start, *start.parents):
        marker = directory / PROJECT_DIR
        if marker.is_dir() and marker.resolve() not in homes:
            return directory
        if (directory / ".git").exists():
            return directory
    return start
