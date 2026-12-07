"""Files a shell command writes (or deletes). Reads never count: `cat`, `jq`, `cp FROM` and fd redirects do not."""
from __future__ import annotations

import posixpath

from . import shellparse as sp

_COPIERS = frozenset({"cp", "mv", "install", "ln", "rsync"})
_DELETERS = frozenset({"rm", "unlink", "shred", "truncate"})
_TARGET_DIR_LONG = "--target-directory"
# Options whose value is a separate word, per tool, so values are not mistaken for files.
_ARG_FLAGS = {
    "install": "mogSt", "cp": "St", "mv": "St", "ln": "St", "rsync": "efT", "sed": "ef", "perl": "eEIMm",
    "truncate": "sr", "shred": "nsu", "tee": "", "rm": "", "unlink": "",
}


def _split(args: list[str], arg_flags: str) -> tuple[list[str], dict[str, str]]:
    """(positional words, option values) with `--` honoured and glued values (-t.claude) understood."""
    positional: list[str] = []
    values: dict[str, str] = {}
    i = 0
    while i < len(args):
        arg = args[i]
        i += 1
        if arg == "--":
            positional.extend(args[i:])
            break
        if arg.startswith("--"):
            key, eq, value = arg.partition("=")
            if eq:
                values[key] = value
            continue
        if arg.startswith("-") and len(arg) > 1:
            for pos, flag in enumerate(arg[1:], start=2):
                if flag in arg_flags:
                    if pos < len(arg):
                        values["-" + flag] = arg[pos:]
                    elif i < len(args):
                        values["-" + flag] = args[i]
                        i += 1
                    break
            continue
        positional.append(arg)
    return positional, values


def _copy_targets(tool: str, args: list[str]) -> list[str]:
    """What a copy creates. A destination directory itself is not a target (cp CLAUDE.md .claude/ is fine);
    the file or directory it receives, dir/basename(source), is."""
    positional, values = _split(args, _ARG_FLAGS.get(tool, ""))
    directory = values.get("-t") or values.get(_TARGET_DIR_LONG)
    if directory:
        return [posixpath.join(directory, posixpath.basename(s.rstrip("/"))) for s in positional]
    if tool == "ln" and len(positional) == 1:
        return [posixpath.basename(positional[0].rstrip("/"))]
    if len(positional) < 2:
        return []
    dest, sources = positional[-1], positional[:-1]
    if dest.endswith("/") or dest in (".", "..") or is_config_dir(dest):
        return [posixpath.join(dest, posixpath.basename(s.rstrip("/"))) for s in sources]
    return [dest]


def _in_place(args: list[str]) -> bool:
    """sed -i / -i.bak / -Ei / --in-place, perl -i / -pi -e."""
    for arg in args:
        if arg == "--in-place" or arg.startswith("--in-place="):
            return True
        if arg.startswith("-") and not arg.startswith("--"):
            flags = arg[1:]
            for stop in "ef":  # -e/-f take the script: nothing after them in the cluster is a flag
                flags = flags.split(stop, 1)[0]
            if "i" in flags:
                return True
    return False


def _download_targets(tool: str, args: list[str]) -> list[str]:
    flag, long = ("o", "--output") if tool == "curl" else ("O", "--output-document")
    found: list[str] = []
    for i, arg in enumerate(args):
        if arg in ("-" + flag, long) and i + 1 < len(args):
            found.append(args[i + 1])
        elif arg.startswith(long + "="):
            found.append(arg.partition("=")[2])
        elif arg.startswith("-" + flag) and len(arg) > 2 and not arg.startswith("--"):
            found.append(arg[2:])
    return found


def _redirect_targets(cmd: sp.Command) -> list[str]:
    found: list[str] = []
    for op, target in cmd.redirs:
        if ">" not in op or target == sp.SUB or target.startswith("/dev/"):
            continue
        if op.endswith("&") and (target.isdigit() or target == "-"):
            continue  # 2>&1, >&2: duplicates a descriptor, writes no file
        found.append(target)
    return found


def targets(cmd: sp.Command) -> list[str]:
    """Paths this command writes, creates or replaces (files; a copy into a directory names dir/basename)."""
    found = _redirect_targets(cmd)
    tool, args = cmd.tool, cmd.argv[1:]
    if tool in _COPIERS:
        found.extend(_copy_targets(tool, args))
    elif tool == "tee" or tool in _DELETERS:
        found.extend(_split(args, _ARG_FLAGS.get(tool, ""))[0])
    elif tool in ("sed", "perl") and _in_place(args):
        found.extend(_split(args, _ARG_FLAGS[tool])[0])
    elif tool in ("curl", "wget"):
        found.extend(_download_targets(tool, args))
    elif tool == "dd":
        found.extend(a[3:] for a in args if a.startswith("of="))
    return found


def parts(path: str) -> list[str]:
    """Normalized, case-folded path components (macOS and Windows file systems are case-insensitive)."""
    normalized = posixpath.normpath(path.replace("\\", "/"))
    return [p.casefold() for p in normalized.split("/") if p]


def is_config_dir(path: str) -> bool:
    """A directory holding agent or CI configuration: .claude, .claude/hooks, .github, .github/workflows."""
    tail = parts(path)[-2:]
    return tail[-1:] in ([".claude"], [".github"]) or tail in ([".claude", "hooks"], [".github", "workflows"])
