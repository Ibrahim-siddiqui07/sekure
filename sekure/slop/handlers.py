"""Error handlers that swallow the error: the body only passes, continues, or returns nothing or a constant.

Python: stdlib `ast`, broad handlers only (bare, `Exception`, `BaseException`); a narrow `except KeyError: pass` is
everyday EAFP and is never reported. A handler that logs is handling (a worker loop logs and goes on): broad-catch,
not swallowed. TS/JS: every `catch` is broad; an empty body or one that only calls `console.*` swallows, unless a
comment explains it (as Biome's empty-block rule allows). Precision evidence (MDPI "Over-Protective Handler", P 0.88)
is in docs/research/research-slop-detection.md.
"""
from __future__ import annotations

import ast
import warnings
from dataclasses import dataclass

from .files import Lexed

BROAD_NAMES = frozenset({"Exception", "BaseException"})
MAX_CATCH_BODY = 2000  # a longer catch body is not "only console calls": skipped, which bounds the work


@dataclass(frozen=True)
class Handler:
    line: int  # the `except` line
    broad: bool
    swallows: bool


def _is_broad(node: ast.expr | None) -> bool:
    if node is None:
        return True
    if isinstance(node, ast.Tuple):
        return any(_is_broad(element) for element in node.elts)
    name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""
    return name in BROAD_NAMES


def _swallows(statement: ast.stmt) -> bool:
    if isinstance(statement, (ast.Pass, ast.Continue)):
        return True
    if isinstance(statement, ast.Return):
        return statement.value is None or isinstance(statement.value, ast.Constant)
    if isinstance(statement, ast.Expr):
        return isinstance(statement.value, ast.Constant)
    return False


def python_handlers(text: str) -> list[Handler]:
    """Every `except` handler. Unparsable source (or nesting past the parser's limits) yields nothing."""
    try:
        with warnings.catch_warnings():  # a scanned file's invalid escapes are its business, not stderr's
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    return sorted((Handler(node.lineno, _is_broad(node.type), all(_swallows(s) for s in node.body))
                   for node in ast.walk(tree) if isinstance(node, ast.ExceptHandler)), key=lambda h: h.line)


# --- TS/JS ---

def _code_with_lines(lexed: Lexed) -> tuple[str, list[int]]:
    """The code (strings blanked, comments removed) as one string, plus the line of every character."""
    chunks: list[str] = []
    lines: list[int] = []
    for number in sorted(lexed.code):
        text = lexed.code[number] + "\n"
        chunks.append(text)
        lines.extend([number] * len(text))
    return "".join(chunks), lines


def _skip_space(code: str, i: int) -> int:
    while i < len(code) and code[i].isspace():
        i += 1
    return i


def _closing(code: str, start: int, opener: str, closer: str, limit: int) -> int:
    """Index of the bracket closing the one at `start`, or -1 if not found within `limit` characters."""
    depth = 0
    for i in range(start, min(len(code), start + limit)):
        if code[i] == opener:
            depth += 1
        elif code[i] == closer:
            depth -= 1
            if depth == 0:
                return i
    return -1


def _matching(code: str) -> dict[int, int]:
    """Opening bracket index -> closing index for every matched ( ) and { }, in one stack pass."""
    pairs: dict[int, int] = {}
    stack: list[int] = []
    for i, ch in enumerate(code):
        if ch in "({":
            stack.append(i)
        elif ch in ")}" and stack and code[stack[-1]] == ("(" if ch == ")" else "{"):
            pairs[stack.pop()] = i
    return pairs


def _statements(body: str) -> list[str]:
    """Split on `;` and on newlines outside parentheses (automatic semicolon insertion)."""
    parts: list[str] = []
    depth, start = 0, 0
    for i, ch in enumerate(body):
        depth += (ch == "(") - (ch == ")")
        if ch == ";" or (ch == "\n" and depth == 0):
            parts.append(body[start:i])
            start = i + 1
    parts.append(body[start:])
    return [part.strip() for part in parts if part.strip()]


def _console_call(statement: str) -> bool:
    head = statement.replace(" ", "").replace("\n", "")
    if not head.startswith("console."):
        return False
    first = statement.find("(")
    return first > 0 and _closing(statement, first, "(", ")", len(statement)) == len(statement) - 1


def js_swallowing(lexed: Lexed) -> list[int]:
    """Lines of unexplained `catch` blocks whose body is empty or only calls `console.*`. Linear overall."""
    code, line_of = _code_with_lines(lexed)
    if "catch" not in code:
        return []
    pairs = _matching(code)
    commented = {comment.line for comment in lexed.comments}
    found: list[int] = []
    start = code.find("catch")
    while start >= 0:
        back = start - 1
        while back >= 0 and code[back].isspace():
            back -= 1
        before = code[back] if back >= 0 else ""
        after = start + len("catch")
        nxt = code[after:after + 1]
        is_word = not (before.isalnum() or before in "_$.") and not (nxt.isalnum() or nxt in "_$")
        if is_word:
            i = _skip_space(code, after)
            if code[i:i + 1] == "(":
                i = _skip_space(code, pairs[i] + 1) if i in pairs else len(code)
            if code[i:i + 1] == "{" and i in pairs and pairs[i] - i <= MAX_CATCH_BODY:
                explained = any(line in commented for line in range(line_of[i], line_of[pairs[i]] + 1))
                if not explained and all(_console_call(s) for s in _statements(code[i + 1:pairs[i]])):
                    found.append(line_of[start])
        start = code.find("catch", after)
    return found
