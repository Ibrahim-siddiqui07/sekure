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


def _names(directory: Path) -> set[str]:
    if not directory.is_dir():
        return set()
    return {p.name for p in directory.iterdir() if NAME.fullmatch(p.name)}


def list_library() -> list[str]:
    """User-library skills plus the opt-in skills bundled with the plugin."""
    return sorted(_names(library_dir()) | _names(paths.bundled_library_dir()))


def _stage_bundled(name: str) -> None:
    """Link a bundled skill into the user library, so the project link (and `disable`) always point there."""
    source = paths.bundled_library_dir() / name
    staged = library_dir() / name
    if os.path.lexists(staged) or not source.is_dir():
        return
    if library_dir().is_symlink():
        raise LibraryError(f"{library_dir()} is a symlink; refusing to write through it")
    library_dir().mkdir(parents=True, exist_ok=True)
    staged.symlink_to(source)


def _check_name(name: str) -> None:
    if not NAME.fullmatch(name):
        raise LibraryError(f"invalid skill name {name!r}")


def _skills_dir(root: Path) -> Path:
    return root / ".claude" / "skills"


def _exclude_line(name: str) -> str:
    return f".claude/skills/{name}"


def _exclude_path(root: Path) -> Path | None:
    """Where to record the ignore line, or None when `root` is not a git checkout.

    A `.git` file (worktree/submodule) is resolved through git itself; if that fails we refuse.
    """
    git = root / ".git"
    if git.is_symlink():
        return None
    if git.is_dir():
        return git / "info" / "exclude"
    if not git.is_file():
        return None
    import subprocess  # deferred: only the worktree path needs it

    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-path", "info/exclude"],
            cwd=root, capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LibraryError(f"{root} has a .git file and git is unavailable: {exc}") from exc
    out = result.stdout.strip()
    if result.returncode != 0 or not out:
        raise LibraryError(f"git could not resolve the exclude file for {root}: {result.stderr.strip()}")
    return Path(os.path.abspath(root / out))


def _add_exclude(exclude: Path | None, name: str) -> None:
    if exclude is None:
        return
    current = exclude.read_text(encoding="utf-8") if exclude.is_file() and not exclude.is_symlink() else ""
    line = _exclude_line(name)
    if line in current.splitlines():
        return
    separator = "" if not current or current.endswith("\n") else "\n"
    fsutil.safe_write(exclude, f"{current}{separator}{line}\n", root=exclude.parent.parent)


def enable(root: Path, name: str) -> Path:
    _check_name(name)
    _stage_bundled(name)
    source = library_dir() / name
    if not os.path.lexists(source):
        raise LibraryError(f"{name} is not in the library ({library_dir()})")
    for parent in (root / ".claude", _skills_dir(root)):
        if parent.is_symlink():
            raise LibraryError(f"{parent} is a symlink; refusing to write through it")
    link = _skills_dir(root) / name
    if os.path.lexists(link):
        raise LibraryError(f"{link} already exists")
    exclude = _exclude_path(root)  # resolve first: a refusal must not leave a link behind
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(source)
    _add_exclude(exclude, name)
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
