"""Small quote-aware shell splitter. Heuristic by design: it finds command words, not shell semantics."""
from __future__ import annotations

import re
import shlex

_SEPARATORS = {";", "\n", "&"}
_WRAPPERS = {"sudo", "env", "command", "nice", "time", "nohup", "exec", "builtin", "xargs", "doas"}
_SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
_SUBST = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")
MAX_DEPTH = 3


_HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_]\w*)\1")


def strip_heredocs(command: str) -> str:
    """Drop heredoc bodies (data, e.g. a script being written) unless the heredoc feeds a shell."""
    lines = command.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        match = _HEREDOC.search(line)
        if not match:
            continue
        end = i
        while end < len(lines) and lines[end].strip() != match.group(2):
            end += 1
        prefix = strip_wrappers(tokens(line[: match.start()]))
        if not (prefix and prefix[0] in _SHELLS):
            i = min(end + 1, len(lines))
    return "\n".join(out)


def blank_quoted(text: str) -> str:
    """Replace the contents of quoted strings with spaces (same length), keeping the quotes."""
    out: list[str] = []
    quote = ""
    escaped = False
    for ch in text:
        if escaped:
            out.append(" " if quote else ch)
            escaped = False
        elif ch == "\\" and quote != "'":
            out.append(" " if quote else ch)
            escaped = True
        elif quote:
            if ch == quote:
                quote = ""
                out.append(ch)
            else:
                out.append(" ")
        elif ch in "'\"":
            quote = ch
            out.append(ch)
        else:
            out.append(ch)
    return "".join(out)


def split_statements(command: str) -> list[str]:
    """Split on ; && || & newline outside quotes. Pipes stay inside a statement."""
    parts: list[str] = []
    current: list[str] = []
    quote = ""
    escaped = False
    for ch in command:
        if escaped:
            current.append(ch)
            escaped = False
        elif ch == "\\" and quote != "'":
            current.append(ch)
            escaped = True
        elif quote:
            current.append(ch)
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
            current.append(ch)
        elif ch in _SEPARATORS:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return [p.strip() for p in parts if p.strip()]


def split_pipeline(statement: str) -> list[str]:
    """Split one statement on | (not ||, which split_statements has no special case for)."""
    out: list[str] = []
    current: list[str] = []
    quote = ""
    for ch in statement:
        if quote:
            current.append(ch)
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
            current.append(ch)
        elif ch == "|":
            out.append("".join(current))
            current = []
        else:
            current.append(ch)
    out.append("".join(current))
    return [p.strip() for p in out if p.strip()]


def tokens(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def strip_wrappers(words: list[str]) -> list[str]:
    """Drop leading sudo/env/nice/... and their flags and VAR=x assignments."""
    i = 0
    while i < len(words):
        word = words[i]
        if word in _WRAPPERS or re.fullmatch(r"[A-Za-z_]\w*=.*", word):
            i += 1
            while i < len(words) and (words[i].startswith("-") or re.fullmatch(r"[A-Za-z_]\w*=.*", words[i])):
                i += 1
            continue
        break
    return words[i:]


def commands(command: str, depth: int = 0) -> list[list[str]]:
    """Every simple command's words (wrappers stripped), including `$(..)`, backticks and `sh -c '..'`."""
    found: list[list[str]] = []
    for statement in split_statements(command):
        for segment in split_pipeline(statement):
            words = strip_wrappers(tokens(segment))
            if words:
                found.append(words)
                if depth < MAX_DEPTH and words[0] in _SHELLS and "-c" in words[1:-1]:
                    found.extend(commands(words[words.index("-c") + 1], depth + 1))
        if depth < MAX_DEPTH:
            for match in _SUBST.finditer(statement):
                found.extend(commands(match.group(1) or match.group(2) or "", depth + 1))
    return found
