"""Quote-aware shell lexer and parser. Heuristic by design: it finds commands and their words, not full shell semantics.

Linear time on any input: word runs are taken with one compiled regex, every token is visited once, nesting is
capped (MAX_NEST) and strings re-parsed as code (`sh -c`, `eval`, "$(..)") are capped too (MAX_DEPTH).
"""
from __future__ import annotations

import codecs
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from typing import Iterator, NamedTuple

MAX_DEPTH = 3  # strings re-parsed as code
MAX_NEST = 12  # nested groups and substitutions within one parse
MAX_TOKENS = 8_000  # real history peaks near 1.2k tokens; beyond this a command is too complex to check in budget
SUB = "\x00"  # placeholder word where a $(..), `..`, <(..) or >(..) stood

SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
_KEYWORDS = frozenset({"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "for", "case", "esac",
                       "!", "time", "function", "select"})
_PIPES = frozenset({"|", "|&"})
_SEPARATORS = frozenset({";", "&&", "||", "&", "\n", ";;"})
_OPENERS = frozenset({"$(", "<(", ">(", "`", "("})
_OPS3 = frozenset({"<<<", "<<-", "&>>"})
_OPS2 = frozenset({"<<", ">>", "&&", "||", "|&", ";;", "<(", ">(", "&>", ">&", ">|", "<&", "<>"})
_RUN = re.compile(r"(?:[^\s'\"\\$`|&;()<>]|\$(?![('\"]))+")
_ESCAPES = re.compile(r"(?:\\[^\n])+")
_BLANKS = re.compile(r"[ \t\r]+")
_DQ_RUN = re.compile(r'[^"\\]+')
_ANSI = re.compile(r"(?:[^'\\]|\\.)*", re.S)
_HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*(['\"]?)([A-Za-z_]\w{0,63})\1")


class Token(NamedTuple):
    text: str
    op: bool
    live: bool = False  # a word holding a double-quoted $(..) or `..` that the shell would run
    quoted: bool = False


class Sub(NamedTuple):
    kind: str  # "$(", "`", "<(", ">(" or "(" (an argument group such as `iex (iwr x)`)
    pipelines: list[list["Command"]]


_NONE: tuple = ()


class Command:
    """One simple command (or group). Lists other than `words` stay a shared empty tuple until used."""

    def __init__(self) -> None:
        self.words: list[str] = []
        self.redirs: list[tuple[str, str]] | tuple = _NONE  # (operator, target word or SUB)
        self.subs: list[Sub] | tuple = _NONE  # every substitution in this command, arguments and redirect targets
        self.live: list[str] | tuple = _NONE  # words with a live substitution inside double quotes
        self.body: list[list[Command]] | None = None  # ( .. ) or { ..; }

    def empty(self) -> bool:
        return not (self.words or self.redirs or self.subs or self.body)

    def add_redir(self, op: str, target: str) -> None:
        if self.redirs:
            self.redirs.append((op, target))  # type: ignore[union-attr] - truthy means a list, not the shared _NONE
        else:
            self.redirs = [(op, target)]

    def add_sub(self, sub: Sub) -> None:
        if self.subs:
            self.subs.append(sub)  # type: ignore[union-attr] - truthy means a list, not the shared _NONE
        else:
            self.subs = [sub]

    def add_live(self, word: str) -> None:
        if self.live:
            self.live.append(word)  # type: ignore[union-attr] - truthy means a list, not the shared _NONE
        else:
            self.live = [word]

    @cached_property
    def argv(self) -> list[str]:
        """Words with leading wrappers (sudo, env, ...) stripped. Computed once per parsed command."""
        return strip_wrappers(self.words)

    @cached_property
    def tool(self) -> str:
        return name(self.argv)

    @cached_property
    def evals(self) -> bool:
        """`eval` appears among the wrappers: the remaining words are shell code."""
        return any(w.rpartition("/")[2] == "eval" for w in self.words[: len(self.words) - len(self.argv)])


Pipeline = list[Command]  # commands joined by |


class TooComplex(ValueError):
    """More tokens than the hook can check within its time budget; the engine asks instead."""


@dataclass
class Budget:
    """Tokens one detector run may parse, summed over the command and every string re-parsed as code.

    Inside `bounded()`, text past the budget is parsed only up to it and `skipped` is set, so a finding in the
    part that was checked (a deny) still stands; the caller turns "skipped and nothing denied" into ask.
    """
    remaining: int = 2 * MAX_TOKENS
    skipped: bool = False
    limits: dict[str, int] = field(default_factory=dict)
    charged: set[str] = field(default_factory=set)


_BUDGET: ContextVar[Budget | None] = ContextVar("sekure_budget", default=None)


@contextmanager
def bounded() -> Iterator[Budget]:
    budget = Budget()
    token = _BUDGET.set(budget)
    try:
        yield budget
    finally:
        _BUDGET.reset(token)


def _limit(text: str) -> int:
    budget = _BUDGET.get()
    if budget is None:
        return MAX_TOKENS
    if text not in budget.limits:  # the same text always gets the same limit, so cached results agree
        budget.limits[text] = max(0, min(MAX_TOKENS, budget.remaining))
    return budget.limits[text]


def _settle(text: str, count: int, truncated: bool) -> None:
    budget = _BUDGET.get()
    if budget is None:
        if truncated:
            raise TooComplex(f"more than {MAX_TOKENS} tokens")
        return
    budget.skipped = budget.skipped or truncated
    if text not in budget.charged:
        budget.charged.add(text)
        budget.remaining -= count


def too_complex(text: str) -> bool:
    return _lex(text, MAX_TOKENS)[1]


# ---------- lexer ----------

def _ansi_c(body: str) -> str:
    try:
        return codecs.decode(body.encode("latin-1", "backslashreplace"), "unicode_escape")
    except (UnicodeError, ValueError):
        return body


def _double_quoted(text: str, i: int) -> tuple[int, str, bool]:
    parts: list[str] = []
    live = False
    n = len(text)
    while i < n:
        match = _DQ_RUN.match(text, i)
        if match:
            chunk = match.group()
            parts.append(chunk)
            live = live or "$(" in chunk or "`" in chunk
            i = match.end()
            continue
        if text[i] == '"':
            return i + 1, "".join(parts), live
        nxt = text[i + 1:i + 2]
        if nxt in ("$", "`", '"', "\\"):
            parts.append(nxt)
            i += 2
        elif nxt == "\n":
            i += 2
        else:
            parts.append("\\")
            i += 1
    return n, "".join(parts), live


def _operator(text: str, i: int) -> str:
    ch = text[i]
    if ch == "$":
        return "$("
    if ch == "`":
        return "`"
    if text[i:i + 3] in _OPS3:
        return text[i:i + 3]
    if text[i:i + 2] in _OPS2:
        return text[i:i + 2]
    return ch


def lex(text: str) -> tuple[Token, ...]:
    """Tokens (quotes removed, operators separate). Past the limit: TooComplex, or the prefix inside `bounded()`."""
    toks, truncated = _lex(text, _limit(text))
    _settle(text, len(toks), truncated)
    return toks


@lru_cache(maxsize=128)
def _lex(text: str, limit: int) -> tuple[tuple[Token, ...], bool]:
    """(tokens, truncated). Stops after `limit` tokens, so the work is bounded on any input."""
    toks: list[Token] = []
    parts: list[str] = []
    quoted = live = False
    i, n = 0, len(text)
    while i < n:
        if len(toks) >= limit:
            return tuple(toks), True
        ch = text[i]
        if ch in " \t\r\n":
            if parts or quoted:
                toks.append(Token("".join(parts), False, live, quoted))
                parts, quoted, live = [], False, False
            if ch == "\n":
                toks.append(Token("\n", True))
                i += 1
            else:
                i = _BLANKS.match(text, i).end()
        elif ch == "#" and not parts and not quoted:
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif ch == "\\":
            match = _ESCAPES.match(text, i)
            if match:
                parts.append(match.group()[1::2])  # every escaped character, taken literally
                quoted = True
                i = match.end()
            else:
                i += 2  # a line continuation (or a trailing backslash)
        elif ch == "'":
            j = text.find("'", i + 1)
            j = n if j < 0 else j
            parts.append(text[i + 1:j])
            quoted = True
            i = j + 1
        elif ch == '"':
            i, piece, has_live = _double_quoted(text, i + 1)
            parts.append(piece)
            quoted = True
            live = live or has_live
        elif ch == "$" and text.startswith("'", i + 1):
            match = _ANSI.match(text, i + 2)
            parts.append(_ansi_c(match.group()))
            quoted = True
            i = match.end() + 1
        elif ch in "|&;()<>`" or (ch == "$" and text.startswith("(", i + 1)):
            op = _operator(text, i)
            i += len(op)
            word = "".join(parts)
            if op[0] in "<>" and word.isdigit() and not quoted:
                op = word + op  # an fd prefix such as 2> or 1>&
            elif parts or quoted:
                toks.append(Token(word, False, live, quoted))
            parts, quoted, live = [], False, False
            toks.append(Token(op, True))
        else:
            match = _RUN.match(text, i)
            if match:
                parts.append(match.group())
                i = match.end()
            else:
                parts.append(ch)
                i += 1
    if parts or quoted:
        toks.append(Token("".join(parts), False, live, quoted))
    return tuple(toks), len(toks) > limit


# ---------- parser ----------

class _Parser:
    def __init__(self, toks: tuple[Token, ...]) -> None:
        self.toks = toks
        self.i = 0

    def parse(self, closer: str | None, depth: int) -> list[Pipeline]:
        pipelines: list[Pipeline] = []
        pipe: Pipeline = []
        cmd = Command()
        pending: str | None = None
        toks, n = self.toks, len(self.toks)
        while self.i < n:
            tok = toks[self.i]
            if tok.op:
                if tok.text == closer:
                    break
                self.i += 1
                text = tok.text
                if text in _PIPES or text in _SEPARATORS:
                    pending = None
                    if not cmd.empty():
                        pipe.append(cmd)
                    cmd = Command()
                    if text in _SEPARATORS and pipe:
                        pipelines.append(pipe)
                        pipe = []
                elif text in _OPENERS:
                    if depth >= MAX_NEST:
                        continue
                    inner = self.parse("`" if text == "`" else ")", depth + 1)
                    self.i += 1  # the closer (or the end)
                    if text == "(" and cmd.empty() and pending is None:
                        cmd.body = inner
                    elif pending is not None:
                        cmd.add_redir(pending, SUB)
                        cmd.add_sub(Sub(text, inner))
                        pending = None
                    else:
                        cmd.add_sub(Sub(text, inner))
                        cmd.words.append(SUB)
                elif text not in (")", "`"):
                    pending = text  # a redirect operator; its target is the next word
                continue
            self.i += 1
            if pending is not None:
                cmd.add_redir(pending, tok.text)
                pending = None
                continue
            if not cmd.words and cmd.body is None and not tok.quoted:
                if tok.text == "}" and closer == "}":
                    self.i -= 1
                    break
                if tok.text == "{" and depth < MAX_NEST:
                    cmd.body = self.parse("}", depth + 1)
                    self.i += 1
                    continue
                if tok.text in _KEYWORDS:
                    continue
            cmd.words.append(tok.text)
            if tok.live:
                cmd.add_live(tok.text)
        if not cmd.empty():
            pipe.append(cmd)
        if pipe:
            pipelines.append(pipe)
        return pipelines


@lru_cache(maxsize=128)
def _parse_cached(text: str, limit: int) -> tuple[tuple[tuple[Command, ...], ...], int, bool]:
    toks, truncated = _lex(text, limit)
    return tuple(tuple(p) for p in _Parser(toks).parse(None, 0)), len(toks), truncated


def parse(text: str) -> list[Pipeline]:
    """Pipelines (commands joined by |) in order. Separators ; && || & and newlines end a pipeline."""
    pipelines, count, truncated = _parse_cached(text, _limit(text))
    _settle(text, count, truncated)
    return [list(p) for p in pipelines]


def clear_cache() -> None:
    _lex.cache_clear()
    _parse_cached.cache_clear()


def walk(pipelines: list[Pipeline] | tuple) -> Iterator[Command]:
    """Every command at every nesting level: groups, $(..), `..`, <(..)."""
    for pipe in pipelines:
        for cmd in pipe:
            yield cmd
            if cmd.body:
                yield from walk(cmd.body)
            for sub in cmd.subs:
                yield from walk(sub.pipelines)


# ---------- words ----------

def name(words: list[str]) -> str:
    """Lower-cased basename of the command word (macOS file systems are case-insensitive)."""
    return words[0].rpartition("/")[2].lower() if words else ""


def is_assignment(word: str) -> bool:
    head, eq, _ = word.partition("=")
    return bool(eq) and head.isidentifier()


class _Wrapper(NamedTuple):
    arg_flags: str = ""  # short options that take a value (-u root, or glued -uroot)
    arg_longs: frozenset[str] = frozenset()  # long options that take a separate value (--user root)
    positional: int = 0  # leading operands before the command (timeout DURATION)
    chdir: frozenset[str] = frozenset()  # options that run the command in another directory (-C, --chdir)


# Commands that run another command. `eval a b` runs `a b`: treating it as a wrapper finds the command
# without re-parsing plain words.
_WRAPPERS: dict[str, _Wrapper] = {
    "sudo": _Wrapper("ugChprtUDRT", frozenset({"--user", "--group", "--close-from", "--host", "--prompt", "--role",
                                               "--type", "--other-user", "--chdir", "--chroot", "--command-timeout"}),
                     chdir=frozenset({"-D", "--chdir", "-R", "--chroot"})),
    "doas": _Wrapper("uC"),
    "env": _Wrapper("uCPS", frozenset({"--unset", "--chdir", "--split-string"}), chdir=frozenset({"-C", "--chdir"})),
    "timeout": _Wrapper("sk", frozenset({"--signal", "--kill-after"}), positional=1),
    "nice": _Wrapper("n", frozenset({"--adjustment"})),
    "nohup": _Wrapper(),
    "command": _Wrapper(),
    "builtin": _Wrapper(),
    "exec": _Wrapper("a"),
    "time": _Wrapper("fo", frozenset({"--format", "--output"})),
    # BSD xargs (macOS `man xargs`): -E -I -J -L -n -P -R -S -s take a value. GNU findutils adds -a -d and the long
    # forms; GNU's --eof, --replace and --max-lines take an optional `=value` only, so they never take the next word.
    "xargs": _Wrapper("adEIJLnPRSs", frozenset({"--max-args", "--max-procs", "--delimiter", "--max-chars",
                                                "--arg-file", "--process-slot-var"})),
    "stdbuf": _Wrapper("ioe", frozenset({"--input", "--output", "--error"})),
    "eval": _Wrapper(),
}
_SYNTAX = re.compile(r"[\s|&;()<>$`'\"\\]")


def _skip_options(words: list[str], i: int, spec: _Wrapper, used: list[str] | None = None) -> int:
    """Index after the wrapper's options (and their values) and leading operands. `used` collects the options
    seen (`--long`, or `-x` for each short letter)."""
    while i < len(words):
        word = words[i]
        if word == "--":
            i += 1
            break
        if word.startswith("--"):
            if used is not None:
                used.append(word.partition("=")[0])
            i += 2 if "=" not in word and word in spec.arg_longs else 1
            continue
        if word.startswith("-") and len(word) > 1:
            i += 1
            for pos, flag in enumerate(word[1:], start=2):
                if used is not None:
                    used.append("-" + flag)
                if flag in spec.arg_flags:
                    i += pos == len(word)  # the value is the next word unless it is glued on (-uroot)
                    break
            continue
        break
    return min(i + spec.positional, len(words))


def wrapper_prefix(words: list[str]) -> int:
    """Index of the first word after leading wrappers (sudo, env, timeout, ...), their options and VAR=x assignments."""
    if not words or ("=" not in words[0] and words[0].rpartition("/")[2].lower() not in _WRAPPERS):
        return 0
    i = 0
    while i < len(words):
        word = words[i]
        spec = _WRAPPERS.get(word.rpartition("/")[2].lower())
        if is_assignment(word):
            i += 1
        elif spec is not None:
            i = _skip_options(words, i + 1, spec)
        else:
            break
    return i


def _wrapper_chain(words: list[str]) -> Iterator[tuple[str, list[str]]]:
    """(wrapper name, options it was given) for each leading wrapper (`sudo -u x env -C d npm i`)."""
    i = 0
    while i < len(words):
        word = words[i]
        wrapper = word.rpartition("/")[2].lower()
        spec = _WRAPPERS.get(wrapper)
        if is_assignment(word):
            i += 1
        elif spec is not None:
            used: list[str] = []
            i = _skip_options(words, i + 1, spec, used)
            yield wrapper, used
        else:
            return


def wrapper_changes_directory(words: list[str]) -> bool:
    """A leading wrapper runs the command elsewhere (`env -C dir`, `sudo -D dir`, `sudo --chdir=dir`)."""
    return any(_WRAPPERS[name].chdir.intersection(used) for name, used in _wrapper_chain(words))


def wrapped_by(words: list[str], wrapper: str) -> bool:
    """`wrapper` is among the leading wrappers (`cat list | sudo xargs npm i`)."""
    return any(name == wrapper for name, _ in _wrapper_chain(words))


def strip_wrappers(words: list[str]) -> list[str]:
    return words[wrapper_prefix(words):]


def _short_flags(word: str) -> str:
    return word[1:] if word.startswith("-") and not word.startswith("--") else ""


def code_arg(words: list[str]) -> str | None:
    """The code string of `sh -c CODE` (also -ec, -lc, ...), or None."""
    for i, word in enumerate(words[1:], start=1):
        if "c" in _short_flags(word):
            return words[i + 1] if i + 1 < len(words) else None
        if not word.startswith(("-", "+")):
            return None
    return None


def scripts(cmd: Command) -> list[str]:
    """Strings this command runs as shell code: `sh -c`, `eval`, here-strings to a shell, live "$(..)" words."""
    found = list(cmd.live)
    words, tool = cmd.argv, cmd.tool
    if tool in SHELLS:
        code = code_arg(words)
        if code is not None and code != SUB:
            found.append(code)
        found.extend(target for op, target in cmd.redirs if op == "<<<" and target != SUB)
    if cmd.evals and any(_SYNTAX.search(w) for w in words if w != SUB):
        found.append(" ".join(w for w in words if w != SUB))  # eval re-splits its arguments as shell code
    return found


def commands(command: str, depth: int = 0, seen: set[str] | None = None) -> list[list[str]]:
    """Every simple command's words (wrappers stripped), including $(..), backticks, groups and `sh -c '..'`.
    Each distinct script string is expanded once (`seen`), so repeating it cannot multiply the work."""
    seen = set() if seen is None else seen
    found: list[list[str]] = []
    for cmd in walk(parse(command)):
        words = [w for w in cmd.argv if w != SUB] if SUB in cmd.argv else cmd.argv
        if words:
            found.append(words)
        if depth < MAX_DEPTH:
            for script in scripts(cmd):
                if script not in seen:
                    seen.add(script)
                    found.extend(commands(script, depth + 1, seen))
    return found


def pipeline_commands(pipe: Pipeline, depth: int = 0, seen: set[str] | None = None) -> Iterator[Command]:
    """Every command in one pipeline, including nested ones and those inside `sh -c` / eval strings."""
    seen = set() if seen is None else seen
    for cmd in walk([pipe]):
        yield cmd
        if depth < MAX_DEPTH:
            for script in scripts(cmd):
                if script in seen:
                    continue
                seen.add(script)
                for inner in parse(script):
                    yield from pipeline_commands(inner, depth + 1, seen)


def words_text(command: str) -> str:
    """Every word after quote removal, lower-cased and space-joined: a cheap prefilter that quoting cannot evade."""
    return " ".join(t.text for t in lex(command) if not t.op).lower()


def plain_text(command: str) -> str:
    """Tokens joined by spaces with quoted words blanked: shell structure without string contents."""
    return " ".join('""' if t.quoted else t.text for t in lex(command))


# ---------- code read from standard input ----------

_INTERP = re.compile(r"python[0-9.]{0,8}|pypy[0-9.]{0,8}|perl|ruby|node|php")
_STDIN_PATHS = frozenset({"-", "/dev/stdin", "/dev/fd/0"})
SOURCE = frozenset({"source", "."})
IEX = frozenset({"iex", "invoke-expression"})


def is_interpreter(tool: str) -> bool:
    return len(tool) < 16 and bool(_INTERP.fullmatch(tool))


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


def reads_code_from_stdin(cmd: Command) -> bool:
    """True when this command executes what arrives on its standard input (sh, python -, iex, source /dev/stdin)."""
    if cmd.body:
        return any(pipe and reads_code_from_stdin(pipe[0]) for pipe in cmd.body)
    args, tool = cmd.argv[1:], cmd.tool
    if tool in SHELLS:
        return _shell_reads_stdin(args)
    if is_interpreter(tool):
        return _interp_reads_stdin(args)
    if tool in SOURCE:
        return bool(args) and args[0] in _STDIN_PATHS
    return tool in IEX


# ---------- heredocs ----------

def _heredoc_consumer(line: str) -> str:
    """"shell" when the heredoc on this line feeds a shell, "interpreter" for python/node/..., else "" (data)."""
    for cmd in walk(parse(line)):
        if reads_code_from_stdin(cmd):
            return "interpreter" if is_interpreter(cmd.tool) or cmd.tool in IEX else "shell"
    return ""


def split_heredocs(command: str) -> tuple[str, tuple[str, ...]]:
    """(shell text, bodies fed to other interpreters). A heredoc feeding a shell stays in the text as code;
    one feeding python/node/... is returned separately (it is code, but not shell); any other body is data."""
    if "<<" not in command:
        return command, ()
    lines = command.split("\n")
    out: list[str] = []
    foreign: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        match = _HEREDOC.search(line)
        if not match:
            continue
        consumer = _heredoc_consumer(line)
        if consumer == "shell":
            continue  # the body is scanned as commands; no terminator search needed (stays linear)
        tag, start = match.group(2), i
        while i < len(lines) and lines[i].strip() != tag:
            i += 1
        if consumer:
            foreign.append("\n".join(lines[start:i]))
        i += 1
    return "\n".join(out), tuple(foreign)


def strip_heredocs(command: str) -> str:
    """The command with heredoc bodies removed, except bodies that feed a shell."""
    return split_heredocs(command)[0]
