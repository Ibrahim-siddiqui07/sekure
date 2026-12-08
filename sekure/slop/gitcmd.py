"""The one way slop runs git: read-only, and no command the repo configures (fsmonitor, hooks) ever runs."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

GIT_TIMEOUT_S = 60
HARDENING = (
    "--no-optional-locks",  # never refresh and rewrite .git/index as a side effect
    "-c", "core.fsmonitor=false",  # a repo's fsmonitor setting names a command git would run
    "-c", "core.hooksPath=/dev/null",
    "-c", "core.quotePath=false",
)
# For diff and show: no external diff driver, no textconv command, and `-diff`/binary attributes can't hide text.
DIFF_FLAGS = ("--no-ext-diff", "--no-textconv", "--text")


def argv(root: Path, *args: str) -> list[str]:
    return ["git", *HARDENING, "-C", str(root), *args]


def run(root: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    """Raises OSError or subprocess.TimeoutExpired; callers decide what a failed git means."""
    return subprocess.run(argv(root, *args), capture_output=True, timeout=GIT_TIMEOUT_S, check=False, env=env)


@contextmanager
def snapshot(root: Path) -> Iterator[dict[str, str]]:
    """An environment whose index holds the whole working state (tracked edits, moves, untracked files), so
    `diff --cached` sees renames git can't see in the working tree. The real index is copied, never written, and
    `add -A` writes its blobs to a temp object directory with the real one as an alternate."""
    out = run(root, "rev-parse", "--git-path", "index", "--git-path", "objects")
    if out.returncode != 0:
        raise OSError(f"git rev-parse failed: {out.stderr.decode('utf-8', 'replace').strip()[:200]}")
    lines = out.stdout.decode("utf-8", "surrogateescape").split("\n")
    real_index, real_objects = root / lines[0], root / lines[1]
    with tempfile.TemporaryDirectory(prefix="sekure-git-") as tmp:
        index, objects = Path(tmp) / "index", Path(tmp) / "objects"
        objects.mkdir()
        if real_index.is_file():
            shutil.copy2(real_index, index)  # keep the mtime: git rechecks "racily clean" entries by it
        alternates = [str(real_objects.resolve()), os.environ.get("GIT_ALTERNATE_OBJECT_DIRECTORIES", "")]
        env = {**os.environ, "GIT_INDEX_FILE": str(index), "GIT_OBJECT_DIRECTORY": str(objects),
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": os.pathsep.join(a for a in alternates if a)}
        added = run(root, "add", "-A", env=env)
        if added.returncode != 0:
            raise OSError(f"git add failed: {added.stderr.decode('utf-8', 'replace').strip()[:200]}")
        yield env
