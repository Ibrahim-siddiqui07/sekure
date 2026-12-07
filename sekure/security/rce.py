"""Remote code execution: downloaded bytes reaching an interpreter. Works on parsed words, so quoting is normalized."""
from __future__ import annotations

import re

from . import shellparse as sp

FETCHERS = frozenset({"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod"})
_IEX = frozenset({"iex", "invoke-expression"})
_SOURCE = frozenset({"source", "."})
_INTERP = re.compile(r"python[0-9.]{0,8}|pypy[0-9.]{0,8}|perl|ruby|node|php")
_STDIN_PATHS = frozenset({"-", "/dev/stdin", "/dev/fd/0"})


_HINTS = ("curl", "wget", "iwr", "irm", "invoke-", "urlopen", "requests.get")


def is_rce(command: str) -> bool:
    text = sp.words_text(command)  # every rule needs a fetch word; skip the walk when none is present
    return any(h in text for h in _HINTS) and _scan(sp.parse(command), 0)


def _scan(pipelines: list[sp.Pipeline], depth: int) -> bool:
    return any(_pipe_rce(pipe, depth) for pipe in pipelines)


def _pipe_rce(pipe: sp.Pipeline, depth: int) -> bool:
    fetched = False
    for index, cmd in enumerate(pipe):
        if index and fetched and _runs_stdin(cmd):
            return True
        if _cmd_rce(cmd, depth):
            return True
        fetched = fetched or has_fetcher([[cmd]])
    return False


def has_fetcher(pipelines: list[sp.Pipeline]) -> bool:
    return any(c.tool in FETCHERS for c in sp.walk(pipelines))


def is_interpreter(tool: str) -> bool:
    return len(tool) < 16 and bool(_INTERP.fullmatch(tool))


def _runs_stdin(cmd: sp.Command) -> bool:
    """True when this command executes what arrives on its standard input."""
    if cmd.body:
        return any(pipe and _runs_stdin(pipe[0]) for pipe in cmd.body)
    words, tool = cmd.argv, cmd.tool
    if tool in sp.SHELLS:
        return _shell_reads_stdin(words[1:])
    if is_interpreter(tool):
        return _interp_reads_stdin(words[1:])
    return tool in _IEX


def _shell_reads_stdin(args: list[str]) -> bool:
    i = 0
    while i < len(args):
        arg = args[i]
        flags = arg[1:] if arg.startswith(("-", "+")) and not arg.startswith("--") else ""
        if "c" in flags:
            return False
        if "s" in flags:
            return True
        if arg in ("-o", "+o", "-O", "+O", "--rcfile", "--init-file"):
            i += 2
        elif arg == "--":
            i += 1
            break
        elif arg.startswith(("-", "+")) and arg != "-":
            i += 1
        else:
            break
    return i >= len(args) or args[i] in _STDIN_PATHS


def _interp_reads_stdin(args: list[str]) -> bool:
    for arg in args:
        if arg == "-":
            return True
        if arg.startswith("-"):
            if not arg.startswith("--") and set(arg[1:3]) & set("cmeEr"):
                return False
            continue
        return False
    return True


def _cmd_rce(cmd: sp.Command, depth: int) -> bool:
    if cmd.body and _scan(cmd.body, depth):
        return True
    if any(_scan(sub.pipelines, depth) for sub in cmd.subs):
        return True
    words, tool = cmd.argv, cmd.tool
    if tool in sp.SHELLS or tool in _SOURCE:
        if any(sub.kind == "<(" and has_fetcher(sub.pipelines) for sub in cmd.subs):
            return True
    if tool in sp.SHELLS or is_interpreter(tool):
        code = sp.code_arg(words)
        if code is not None and _code_fetches(code, cmd, depth):
            return True
        if is_interpreter(tool) and code and _python_exec_url(code):
            return True
    if tool in _IEX and any(has_fetcher(sub.pipelines) for sub in cmd.subs):
        return True
    return False


def _code_fetches(code: str, cmd: sp.Command, depth: int) -> bool:
    if code == sp.SUB:
        return any(has_fetcher(sub.pipelines) for sub in cmd.subs)
    if depth >= sp.MAX_DEPTH:
        return False
    if any(has_fetcher(sub.pipelines) for c in sp.walk(sp.parse(code)) for sub in c.subs):
        return True
    return _scan(sp.parse(code), depth + 1)


def _python_exec_url(code: str) -> bool:
    return ("exec(" in code or "eval(" in code) and ("urlopen" in code or "requests.get" in code)
