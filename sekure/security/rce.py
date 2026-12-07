"""Remote code execution: downloaded (or encoded) bytes reaching an interpreter.

Works on parsed words, so quoting (`"bash"`, `b''ash`), wrappers (`sudo -u root`, `command`, `exec`, `env`) and
grouping (`{ curl x; } | sh`) are normalized before any rule looks at them.
"""
from __future__ import annotations

import re

from . import shellparse as sp

FETCHERS = frozenset({"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod"})
# Every rule needs one of these words; when none is present the walk is skipped (quoting cannot hide them:
# the text is built from words after quote removal).
_HINTS = ("curl", "wget", "iwr", "irm", "invoke-", "urlopen", "requests.get", "base64", "downloadstring")


def is_rce(command: str) -> bool:
    text = sp.words_text(command)
    return any(h in text for h in _HINTS) and _scan(sp.parse(command), 0, set())


_LITERAL = re.compile(r""""([^"\\\n]{1,2000})"|'([^'\\\n]{1,2000})'|`([^`\\\n]{1,2000})`""")


def is_foreign_rce(body: str) -> bool:
    """Python/node/... code fed by a heredoc: exec of a URL, or a string literal that is itself an RCE pipeline
    (os.system("curl x | sh")). Only this check runs on such code: it is not shell, so shell rules would misfire."""
    if _python_exec_url(body):
        return True
    if not any(h in body.lower() for h in _HINTS):
        return False
    literals = (m.group(m.lastindex) for m in _LITERAL.finditer(body))
    shell = "\n".join(lit for lit in literals if any(h in lit.lower() for h in _HINTS))
    return bool(shell) and is_rce(shell)


def _scan(pipelines: list[sp.Pipeline], depth: int, seen: set[str]) -> bool:
    """`seen`: script strings already scanned (and found clean), so a repeated one is not scanned again."""
    return any(_pipe_rce(pipe, depth, seen) for pipe in pipelines)


def _pipe_rce(pipe: sp.Pipeline, depth: int, seen: set[str]) -> bool:
    untrusted = False
    for index, cmd in enumerate(pipe):
        if index and untrusted and sp.reads_code_from_stdin(cmd):
            return True
        if _cmd_rce(cmd, depth, seen):
            return True
        untrusted = untrusted or has_fetcher([[cmd]]) or _decodes([[cmd]])
    return False


def has_fetcher(pipelines: list[sp.Pipeline]) -> bool:
    return any(c.tool in FETCHERS for c in sp.walk(pipelines))


def _decodes(pipelines: list[sp.Pipeline]) -> bool:
    """base64 -d / --decode / -D (and openssl base64 -d): encoded code piped onward is as opaque as a download."""
    for cmd in sp.walk(pipelines):
        args = cmd.argv[1:]
        if cmd.tool == "openssl":
            if args[:1] in (["base64"], ["enc"]) and "-d" in args:
                return True
        elif cmd.tool == "base64" and any(a == "--decode" or (a.startswith("-") and not a.startswith("--") and set(a[1:]) & {"d", "D"}) for a in args):
            return True
    return False


def _cmd_rce(cmd: sp.Command, depth: int, seen: set[str]) -> bool:
    if cmd.body and _scan(cmd.body, depth, seen):
        return True
    if any(_scan(sub.pipelines, depth, seen) for sub in cmd.subs):
        return True
    if depth < sp.MAX_DEPTH:
        for script in sp.scripts(cmd):
            if script not in seen:
                seen.add(script)
                if _scan(sp.parse(script), depth + 1, seen):
                    return True
    tool = cmd.tool
    if tool in sp.SHELLS or tool in sp.SOURCE:
        if any(sub.kind == "<(" and has_fetcher(sub.pipelines) for sub in cmd.subs):
            return True
    if any(_fetches(code, cmd) for code in _code_strings(cmd)):
        return True
    if sp.is_interpreter(tool):
        code = sp.code_arg(cmd.argv)
        if code and _python_exec_url(code):
            return True
    if tool in sp.IEX:
        return any(has_fetcher(sub.pipelines) for sub in cmd.subs) or any("downloadstring" in w.lower() for w in cmd.argv)
    return False


def _code_strings(cmd: sp.Command) -> list[str]:
    """What this command runs as code: `sh -c CODE`, `eval ARGS`, here-strings to a shell."""
    words, tool = cmd.argv, cmd.tool
    found: list[str] = []
    if tool in sp.SHELLS or sp.is_interpreter(tool):
        code = sp.code_arg(words)
        if code is not None:
            found.append(code)
    if tool in sp.SHELLS:
        found.extend(target for op, target in cmd.redirs if op == "<<<")
    if cmd.evals:
        found.extend(words)
    return found


def _fetches(code: str, cmd: sp.Command) -> bool:
    """The code is (or contains) a substitution whose output comes from a fetcher: eval "$(curl x)"."""
    if code == sp.SUB:
        return any(has_fetcher(sub.pipelines) for sub in cmd.subs)
    if "$(" not in code and "`" not in code:
        return False
    return any(has_fetcher(sub.pipelines) for c in sp.walk(sp.parse(code)) for sub in c.subs)


def _python_exec_url(code: str) -> bool:
    return ("exec(" in code or "eval(" in code) and ("urlopen" in code or "requests.get" in code)
