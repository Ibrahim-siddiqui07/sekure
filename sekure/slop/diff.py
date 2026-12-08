"""`--diff BASE`: which lines changed since BASE, from `git diff -U0`, plus untracked files as wholly changed."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

GIT_TIMEOUT_S = 60
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}


class DiffError(ValueError):
    """A usage error: BASE is not a commit, or the root is not a git work tree."""


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(["git", "-c", "core.quotePath=false", "-C", str(root), *args],
                              capture_output=True, timeout=GIT_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DiffError(f"git failed: {exc}") from exc


def resolve_base(root: Path, base: str) -> str:
    """The commit id BASE names. A BASE starting with `-` never reaches git, so it can't become an option."""
    if not base or base.startswith("-") or "\0" in base:
        raise DiffError(f"--diff needs a commit, branch or tag, not {base!r}")
    if _git(root, "rev-parse", "--is-inside-work-tree").returncode != 0:
        raise DiffError(f"--diff needs a git work tree; {root} is not one")
    out = _git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    sha = out.stdout.decode("ascii", "replace").strip()
    if out.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40,64}", sha):
        raise DiffError(f"--diff: {base!r} is not a commit in this repository")
    return sha


def unquote(path: str) -> str:
    """Undo git's C-style quoting of unusual path names ("b/we\\"ird.py", octal UTF-8 bytes)."""
    if not (len(path) >= 2 and path[0] == path[-1] == '"'):
        return path
    body, out, i = path[1:-1], bytearray(), 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            if nxt in "01234567" and re.fullmatch(r"[0-7]{3}", body[i + 1:i + 4]):
                out.append(int(body[i + 1:i + 4], 8))
                i += 4
                continue
            out.append(_ESCAPES.get(nxt, ord(nxt)))
            i += 2
            continue
        out.extend(ch.encode("utf-8", "surrogateescape"))
        i += 1
    return out.decode("utf-8", "surrogateescape")


def parse_unified(text: str) -> dict[str, set[int]]:
    """New-side line numbers per file. Headers are read only between `diff --git` and the first hunk, so an added
    line whose content starts with `++ ` can never be mistaken for a `+++` header. Deleted files are skipped."""
    changed: dict[str, set[int]] = {}
    current: str | None = None
    in_header = False
    for line in text.split("\n"):
        if line.startswith("diff --git "):
            current, in_header = None, True
        elif in_header and line.startswith("+++ "):
            target = unquote(line[4:].rstrip("\t"))
            current = target[2:] if target.startswith("b/") else None
            if current is not None:
                changed.setdefault(current, set())
        elif line.startswith("@@"):
            in_header = False
            match = _HUNK.match(line)
            if match and current is not None:
                start, count = int(match.group(1)), int(match.group(2) if match.group(2) is not None else 1)
                changed[current].update(range(start, start + count))
    return changed


def changed_lines(root: Path, base: str) -> dict[str, set[int] | None]:
    """{path relative to root: changed new-side lines}; None means the whole file (untracked)."""
    sha = resolve_base(root, base)
    out = _git(root, "diff", "-U0", "--no-color", "--no-ext-diff", "--no-textconv", "-M", "--relative",
               "--src-prefix=a/", "--dst-prefix=b/", sha, "--")
    if out.returncode != 0:
        raise DiffError(f"git diff failed: {out.stderr.decode('utf-8', 'replace').strip()[:200]}")
    result: dict[str, set[int] | None] = dict(parse_unified(out.stdout.decode("utf-8", "surrogateescape")))
    untracked = _git(root, "ls-files", "-z", "--others", "--exclude-standard")
    if untracked.returncode == 0:
        for rel in untracked.stdout.decode("utf-8", "surrogateescape").split("\0"):
            if rel:
                result[rel] = None
    return result


def changed_files(root: Path, sha: str) -> dict[str, str | None]:
    """{path now: path at `sha`} for files changed since `sha`; None for files new since then (added or untracked).
    Renames map to their old path; deleted files are left out."""
    out = _git(root, "diff", "--name-status", "-z", "-M", "--relative", "--no-ext-diff", sha, "--")
    if out.returncode != 0:
        raise DiffError(f"git diff failed: {out.stderr.decode('utf-8', 'replace').strip()[:200]}")
    tokens = out.stdout.decode("utf-8", "surrogateescape").split("\0")
    result: dict[str, str | None] = {}
    i = 0
    while i < len(tokens) and tokens[i]:
        status = tokens[i][:1]
        if status in "RC":
            result[tokens[i + 2]] = tokens[i + 1]
            i += 3
            continue
        if status != "D":
            result[tokens[i + 1]] = None if status == "A" else tokens[i + 1]
        i += 2
    untracked = _git(root, "ls-files", "-z", "--others", "--exclude-standard")
    if untracked.returncode == 0:
        result.update((rel, None) for rel in untracked.stdout.decode("utf-8", "surrogateescape").split("\0") if rel)
    return result


def show(root: Path, sha: str, path: str) -> str | None:
    """The file's text at `sha` (path relative to `root`), or None when it did not exist there."""
    out = _git(root, "show", f"{sha}:./{path}")
    return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else None
