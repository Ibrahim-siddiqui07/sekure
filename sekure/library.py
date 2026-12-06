"""Project-scoped skill library: skills live in ~/.sekure/library/skills and are linked per project."""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import fsutil, paths

NAME = re.compile(r"[a-z0-9-]+")


class LibraryError(ValueError):
    """Raised when a library operation is unsafe or invalid."""


def library_dir() -> Path:
    return paths.sekure_home() / "library" / "skills"


def list_library() -> list[str]:
    directory = library_dir()
    if not directory.is_dir():
        return []
    return sorted(p.name for p in directory.iterdir() if NAME.fullmatch(p.name))


def _check_name(name: str) -> None:
    if not NAME.fullmatch(name):
        raise LibraryError(f"invalid skill name {name!r}")


def _skills_dir(root: Path) -> Path:
    return root / ".claude" / "skills"


def _exclude_line(name: str) -> str:
    return f".claude/skills/{name}"


def _add_exclude(root: Path, name: str) -> None:
    git = root / ".git"
    if git.is_symlink() or not git.is_dir():
        return
    exclude = git / "info" / "exclude"
    current = exclude.read_text(encoding="utf-8") if exclude.is_file() and not exclude.is_symlink() else ""
    line = _exclude_line(name)
    if line in current.splitlines():
        return
    separator = "" if not current or current.endswith("\n") else "\n"
    fsutil.safe_write(exclude, f"{current}{separator}{line}\n", root=git)


def enable(root: Path, name: str) -> Path:
    _check_name(name)
    source = library_dir() / name
    if not os.path.lexists(source):
        raise LibraryError(f"{name} is not in the library ({library_dir()})")
    for parent in (root / ".claude", _skills_dir(root)):
        if parent.is_symlink():
            raise LibraryError(f"{parent} is a symlink; refusing to write through it")
    link = _skills_dir(root) / name
    if os.path.lexists(link):
        raise LibraryError(f"{link} already exists")
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(source)
    _add_exclude(root, name)
    return link


def disable(root: Path, name: str) -> None:
    _check_name(name)
    link = _skills_dir(root) / name
    if not link.is_symlink():
        raise LibraryError(f"{link} is not a symlink; refusing to remove it")
    target = Path(os.path.abspath(link.parent / os.readlink(link)))
    if target.parent != Path(os.path.abspath(library_dir())):
        raise LibraryError(f"{link} does not point into the Sekure library; refusing to remove it")
    link.unlink()
