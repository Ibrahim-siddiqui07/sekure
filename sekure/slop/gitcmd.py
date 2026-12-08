"""The one way slop runs git: read-only, and no command the repo configures (fsmonitor, hooks) ever runs."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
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


def run(root: Path, *args: str, env: dict[str, str] | None = None,
        stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    """Raises OSError or subprocess.TimeoutExpired; callers decide what a failed git means."""
    return subprocess.run(argv(root, *args), input=stdin, capture_output=True, timeout=GIT_TIMEOUT_S, check=False,
                          env=env)


def _checked(root: Path, *args: str, env: dict[str, str] | None = None, stdin: bytes | None = None) -> bytes:
    out = run(root, *args, env=env, stdin=stdin)
    if out.returncode != 0:
        raise OSError(f"git {args[0]} failed: {out.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return out.stdout


def _filtered(top: Path, names: list[str]) -> set[str]:
    """Paths with a `filter` attribute: their blobs are the filter's output, so raw content can't be compared."""
    out = _checked(top, "check-attr", "-z", "--stdin", "filter", stdin=b"".join(_raw(n) + b"\0" for n in names))
    fields = out.split(b"\0")
    return {fields[i].decode("utf-8", "surrogateescape") for i in range(0, len(fields) - 2, 3)
            if fields[i + 2] not in (b"unspecified", b"unset")}


def _raw(name: str) -> bytes:
    return name.encode("utf-8", "surrogateescape")


def _mode(path: Path) -> str | None:
    """Index mode of a regular file, or None (missing, symlink, directory or gitlink: left to the copied index)."""
    try:
        st = path.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    return "100755" if st.st_mode & stat.S_IXUSR else "100644"


@dataclass
class Snapshot:
    env: dict[str, str]
    filtered: set[str]  # root-relative paths with a filter attribute: not comparable, so left out


@contextmanager
def snapshot(root: Path, scanned: Callable[[str], bool]) -> Iterator[Snapshot]:
    """An environment whose index holds the working state of every scanned file (edits, moves, deletions, untracked
    files), so `diff --cached` sees renames git can't see in the working tree.

    Built without running anything the repo configures: no `git add` (which runs clean filters). Scanned files are
    hashed with `hash-object --no-filters` and staged with `update-index --index-info` into a copy of the index;
    every other entry stays as it is. Blobs go to a temp object directory with the real one as an alternate, so
    neither the real index nor the object store is written."""
    paths = _checked(root, "rev-parse", "--show-toplevel", "--show-prefix", "--git-path", "index",
                     "--git-path", "objects").decode("utf-8", "surrogateescape").split("\n")
    top, prefix = Path(paths[0]), paths[1]
    real_index, real_objects = root / paths[2], root / paths[3]
    listed = _checked(root, "ls-files", "-z", "--full-name", "--cached", "--others", "--exclude-standard", "--", ".")
    names = [n for n in dict.fromkeys(listed.decode("utf-8", "surrogateescape").split("\0")) if n and scanned(n)]
    filtered = _filtered(top, names) if names else set()
    with tempfile.TemporaryDirectory(prefix="sekure-git-") as tmp:
        index, objects = Path(tmp) / "index", Path(tmp) / "objects"
        objects.mkdir()
        if real_index.is_file():
            shutil.copy2(real_index, index)
        alternates = [str(real_objects.resolve()), os.environ.get("GIT_ALTERNATE_OBJECT_DIRECTORIES", "")]
        env = {**os.environ, "GIT_INDEX_FILE": str(index), "GIT_OBJECT_DIRECTORY": str(objects),
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": os.pathsep.join(a for a in alternates if a)}
        present = [(n, mode) for n in names if n not in filtered and "\n" not in n and (mode := _mode(top / n))]
        gone = [n for n in names if n not in filtered and not os.path.lexists(top / n)]
        records = [f"0 {'0' * 40}\t".encode() + _raw(n) + b"\0" for n in gone]
        if present:
            shas = _checked(top, "hash-object", "--no-filters", "-w", "--stdin-paths", env=env,
                            stdin=b"".join(_raw(n) + b"\n" for n, _ in present)).decode("ascii").split()
            records += [f"{mode} {sha}\t".encode() + _raw(n) + b"\0" for (n, mode), sha in zip(present, shas)]
        if records:
            _checked(top, "update-index", "-z", "--index-info", env=env, stdin=b"".join(records))
        cut = len(prefix)
        yield Snapshot(env, {n[cut:] for n in filtered if n.startswith(prefix)})
