"""Symlink-safe file writes: never follow a link planted inside a repo or config dir."""
from __future__ import annotations

import os
from pathlib import Path


class UnsafePathError(ValueError):
    """Raised when a write target escapes its root or crosses a symlink."""


def _relative_to_root(path: Path, root: Path, resolved_root: Path) -> Path:
    absolute = Path(os.path.abspath(path))
    for base in (Path(os.path.abspath(root)), resolved_root):
        try:
            return absolute.relative_to(base)
        except ValueError:
            continue
    raise UnsafePathError(f"{path} is outside {root}")


def _check_no_symlinks(root: Path, rel: Path) -> None:
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise UnsafePathError(f"{current} is a symlink; refusing to write through it")
        if not current.exists():
            return


def safe_write(path: Path, text: str, root: Path) -> None:
    import tempfile  # deferred: only writers pay for it, not the read-only hook path

    resolved_root = root.resolve()
    rel = _relative_to_root(path, root, resolved_root)
    if not rel.parts:
        raise UnsafePathError(f"{path} is the root itself")
    _check_no_symlinks(resolved_root, rel)
    target = resolved_root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        try:
            mode = os.stat(target).st_mode & 0o777
        except FileNotFoundError:
            mode = None
        if mode is not None:
            os.chmod(tmp_name, mode)
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
