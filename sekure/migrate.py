"""Staged, reversible migration of the user's ~/.claude config (never deletes; moves into backups)."""
from __future__ import annotations

import tomllib

from . import paths


class MigrateError(ValueError):
    """Raised when a migration step cannot proceed safely."""


def load_config() -> dict:
    text = (paths.package_dir() / "migrate.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["stage1"]
