"""Recursive deletes (rm, find -delete / -exec rm) and chmod that reach /, system directories, home, a parent
directory or the repo root. Pure functions over parsed words."""
from __future__ import annotations

import os
import posixpath
import pwd
from pathlib import Path

from .types import Finding

# Always catastrophic, even for a filtered `find`.
_PROTECTED = frozenset({
    "/", "/Users", "/home", "/usr", "/etc", "/bin", "/sbin", "/var", "/System", "/Library", "/Applications",
    "/private", "/opt", "/usr/bin", "/usr/lib", "/usr/sbin", "/usr/local", "/usr/share", "/private/etc",
    "/private/var", "/System/Library",
})
_WORLD_WRITABLE = frozenset({"777", "0777", "a+rwx", "ugo+rwx", "a=rwx"})
_FIND_EXEC = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
_FIND_NOT_FILTERS = frozenset({"-delete", "-depth", "-d", "-xdev", "-mount", "-print", "-print0", "-follow",
                               "-mindepth", "-maxdepth", "-ignore_readdir_race", "-noleaf", "-daystart"})
_DELETERS = frozenset({"rm", "unlink", "shred"})
_RM_HINT = "delete a specific subdirectory such as ./build instead"
_RM_REASON = "recursive delete of /, a system directory, home, the repo root or a parent directory"


def homes() -> frozenset[str]:
    """$HOME and the account's real home: a project-set HOME must not hide the real one."""
    found = {os.path.normpath(str(Path.home()))}
    try:
        found.add(os.path.normpath(pwd.getpwuid(os.getuid()).pw_dir))
    except (KeyError, OSError):
        pass
    return frozenset(found)


def _expand(token: str) -> str:
    expanded = os.path.normpath(os.path.expandvars(os.path.expanduser(token)))
    return "/" + expanded.lstrip("/") if expanded.startswith("//") else expanded


def _target(token: str) -> tuple[str, bool]:
    """(directory reached, whether only its contents are named by a glob such as dir/* or *)."""
    if token in ("*", ".*"):
        return ".", True
    base = token.rstrip("/") or "/"
    for glob in ("/*", "/.*"):
        if base.endswith(glob):
            return base[: -len(glob)] or "/", True
    return base, False


def is_catastrophic(token: str, cwd: Path, home_dirs: frozenset[str], strict: bool = True) -> bool:
    """`strict` (rm, unfiltered find) also covers any direct child of / and wiping the cwd at the repo root or home."""
    base, _ = _target(token)
    if all(part == ".." for part in base.split("/")):
        return True  # .., ../.., and their contents
    expanded = _expand(base)
    if not expanded.startswith("/"):
        return strict and expanded == "." and _is_root_or_home(cwd, home_dirs)
    if expanded in _PROTECTED or expanded in home_dirs or any(expanded == posixpath.dirname(h) for h in home_dirs):
        return True
    return strict and expanded.count("/") == 1  # /tmp, /cores, ...: any direct child of /


def _is_root_or_home(cwd: Path, home_dirs: frozenset[str]) -> bool:
    return os.path.normpath(str(cwd)) in home_dirs or (cwd / ".git").exists()


def _finding() -> list[Finding]:
    return [Finding("bash.destructive-rm", _RM_REASON, _RM_HINT)]


def check_rm(args: list[str], cwd: Path) -> list[Finding]:
    recursive = False
    targets: list[str] = []
    ended = False
    for arg in args:
        if not ended and arg == "--":
            ended = True
        elif not ended and arg.startswith("--"):
            recursive = recursive or arg == "--recursive"
        elif not ended and arg.startswith("-") and len(arg) > 1:
            recursive = recursive or bool(set(arg[1:]) & {"r", "R"})
        else:
            targets.append(arg)
    home_dirs = homes()
    if recursive and any(is_catastrophic(t, cwd, home_dirs) for t in targets):
        return _finding()
    return []


def _find_parts(args: list[str]) -> tuple[list[str], list[str]]:
    """(starting points, expression). GNU/BSD leading options -H -L -P -E -X -s -x -f and -O/-D levels are skipped."""
    i = 0
    while i < len(args):
        if args[i] in ("-H", "-L", "-P", "-E", "-X", "-s", "-x") or args[i].startswith("-O"):
            i += 1
        elif args[i] == "-D":
            i += 2
        else:
            break
    starts: list[str] = []
    while i < len(args) and not args[i].startswith(("-", "(", "!")):
        starts.append(args[i])
        i += 1
    return starts or ["."], args[i:]


def _find_deletes(expr: list[str]) -> tuple[bool, bool]:
    """(deletes files, has a filtering test). Words inside -exec .. ; are not tests."""
    deletes = filtered = False
    i = 0
    while i < len(expr):
        word = expr[i]
        if word in _FIND_EXEC:
            end = i + 1
            while end < len(expr) and expr[end] not in (";", "+"):
                end += 1
            deletes = deletes or (i + 1 < len(expr) and expr[i + 1].rpartition("/")[2] in _DELETERS)
            i = end + 1
            continue
        if word == "-delete":
            deletes = True
        elif word.startswith("-") and word not in _FIND_NOT_FILTERS:
            filtered = True
        i += 1
    return deletes, filtered


def check_find(args: list[str], cwd: Path) -> list[Finding]:
    starts, expr = _find_parts(args)
    deletes, filtered = _find_deletes(expr)
    home_dirs = homes()
    if deletes and any(is_catastrophic(s, cwd, home_dirs, strict=not filtered) for s in starts):
        return _finding()
    return []


def check_chmod(args: list[str], cwd: Path) -> list[Finding]:
    recursive = any(a.startswith("-") and not a.startswith("--") and "R" in a for a in args) or "--recursive" in args
    plain = [a for a in args if not a.startswith("-")]
    home_dirs = homes()
    if recursive and any(a in _WORLD_WRITABLE for a in plain) and any(is_catastrophic(a, cwd, home_dirs, strict=False) for a in plain):
        return [Finding("bash.chmod-root", "recursive world-writable chmod on / or home", "chmod a specific directory instead")]
    return []
