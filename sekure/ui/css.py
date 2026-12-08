"""A small linear CSS tokenizer and rule walker: enough to find literals, selectors and at-rule preludes.

One forward pass; comments, strings and url() bodies are skipped with str.find or a single scan, never rescanned.
"""
from __future__ import annotations

from dataclasses import dataclass, field

NAME_EXTRA = frozenset("-_")
PAIRS = {"(": ")", "[": "]", "{": "}"}


@dataclass(frozen=True)
class Token:
    kind: str     # ident function at hash string url number percentage dimension delim ( ) [ ] { } ; : , ws
    value: str
    line: int
    unit: str = ""
    number: float = 0.0


@dataclass(frozen=True)
class Declaration:
    prop: str
    value: tuple[Token, ...]
    line: int
    keyframes: bool = False


@dataclass(frozen=True)
class Rule:
    selector: tuple[Token, ...]
    line: int


@dataclass
class Sheet:
    declarations: list[Declaration] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)
    at_rules: list[tuple[str, tuple[Token, ...], int]] = field(default_factory=list)
    errors: list[tuple[int, str]] = field(default_factory=list)


def _is_name(ch: str) -> bool:
    return ch.isalnum() or ch in NAME_EXTRA or ord(ch) > 127


def _is_name_start(ch: str) -> bool:
    return ch.isalpha() or ch == "_" or ord(ch) > 127


def _read_name(text: str, i: int) -> int:
    n = len(text)
    while i < n:
        ch = text[i]
        if _is_name(ch):
            i += 1
        elif ch == "\\" and i + 1 < n and text[i + 1] != "\n":
            i += 2
        else:
            break
    return i


def _starts_ident(text: str, i: int) -> bool:
    n = len(text)
    if i >= n:
        return False
    ch = text[i]
    if _is_name_start(ch) or (ch == "\\" and i + 1 < n and text[i + 1] != "\n"):
        return True
    if ch == "-" and i + 1 < n:
        nxt = text[i + 1]
        return nxt == "-" or _is_name_start(nxt) or (nxt == "\\" and i + 2 < n)
    return False


def _read_number(text: str, i: int) -> int:
    n = len(text)
    if i < n and text[i] in "+-":
        i += 1
    while i < n and text[i].isdigit():
        i += 1
    if i + 1 < n and text[i] == "." and text[i + 1].isdigit():
        i += 1
        while i < n and text[i].isdigit():
            i += 1
    if i + 1 < n and text[i] in "eE":
        j = i + 1
        if j < n and text[j] in "+-":
            j += 1
        if j < n and text[j].isdigit():
            i = j
            while i < n and text[i].isdigit():
                i += 1
    return i


def _starts_number(text: str, i: int) -> bool:
    n = len(text)
    ch = text[i]
    if ch.isdigit():
        return True
    if ch == "." and i + 1 < n and text[i + 1].isdigit():
        return True
    if ch in "+-" and i + 1 < n:
        nxt = text[i + 1]
        return nxt.isdigit() or (nxt == "." and i + 2 < n and text[i + 2].isdigit())
    return False


def tokenize(text: str, line: int = 1, errors: list[tuple[int, str]] | None = None) -> list[Token]:
    errors = [] if errors is None else errors
    tokens: list[Token] = []
    n, i = len(text), 0
    while i < n:
        ch = text[i]
        start_line = line
        if ch == "/" and text.startswith("/*", i):
            end = text.find("*/", i + 2)
            stop = n if end == -1 else end + 2
            if end == -1:
                errors.append((line, "unterminated comment"))
            line += text.count("\n", i, stop)
            i = stop
            continue
        if ch.isspace():
            j = i
            while j < n and text[j].isspace():
                j += 1
            line += text.count("\n", i, j)
            tokens.append(Token("ws", " ", start_line))
            i = j
            continue
        if ch in "\"'":
            j = i + 1
            while j < n and text[j] != ch and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            if j >= n or text[j] == "\n":
                errors.append((line, "unterminated string"))
            j = min(j, n)
            line += text.count("\n", i, j)
            tokens.append(Token("string", text[i + 1:j], start_line))
            i = j + 1 if j < n and text[j] == ch else j
            continue
        if _starts_number(text, i):
            j = _read_number(text, i)
            number = float(text[i:j]) if text[i:j] not in ("+", "-") else 0.0
            if j < n and text[j] == "%":
                tokens.append(Token("percentage", text[i:j + 1], line, "%", number))
                i = j + 1
            elif _starts_ident(text, j):
                k = _read_name(text, j)
                tokens.append(Token("dimension", text[i:k], line, text[j:k].lower(), number))
                i = k
            else:
                tokens.append(Token("number", text[i:j], line, "", number))
                i = j
            continue
        if _starts_ident(text, i):
            j = _read_name(text, i)
            name = text[i:j]
            if j < n and text[j] == "(":
                if name.lower() == "url":
                    k = j + 1
                    while k < n and text[k] in " \t":
                        k += 1
                    if k < n and text[k] not in "\"'":
                        end = text.find(")", k)
                        stop = n if end == -1 else end + 1
                        if end == -1:
                            errors.append((line, "unterminated url()"))
                        line += text.count("\n", j, stop)
                        tokens.append(Token("url", text[k:stop - 1 if end != -1 else n], start_line))
                        i = stop
                        continue
                tokens.append(Token("function", name.lower(), line))
                i = j + 1
                tokens.append(Token("(", "(", line))
                continue
            tokens.append(Token("ident", name, line))
            i = j
            continue
        if ch == "#" and i + 1 < n and (_is_name(text[i + 1]) or text[i + 1] == "\\"):
            j = _read_name(text, i + 1)
            tokens.append(Token("hash", text[i + 1:j], line))
            i = j
            continue
        if ch == "@" and _starts_ident(text, i + 1):
            j = _read_name(text, i + 1)
            tokens.append(Token("at", text[i + 1:j].lower(), line))
            i = j
            continue
        if ch in "()[]{};:,":
            tokens.append(Token(ch, ch, line))
        else:
            tokens.append(Token("delim", ch, line))
        i += 1
    return tokens


def _strip(tokens: list[Token]) -> tuple[Token, ...]:
    lo, hi = 0, len(tokens)
    while lo < hi and tokens[lo].kind == "ws":
        lo += 1
    while hi > lo and tokens[hi - 1].kind == "ws":
        hi -= 1
    return tuple(tokens[lo:hi])


DECLARATION_AT_RULES = frozenset({"font-face", "page", "property", "counter-style", "font-palette-values"})


def parse(text: str, line: int = 1, inline: bool = False) -> Sheet:
    """Walk the token stream once. `inline` parses a style="" attribute (a bare declaration list)."""
    sheet = Sheet()
    tokens = tokenize(text, line, sheet.errors)
    # Each frame: "rules" (top level, @media...), "decls" (a style rule), "keyframes" (keyframe selectors).
    stack: list[str] = ["decls" if inline else "rules"]
    buf: list[Token] = []
    depth = 0          # () and [] nesting inside the current buffer
    for tok in tokens:
        kind = tok.kind
        if kind in ("(", "["):
            depth += 1
            buf.append(tok)
            continue
        if kind in (")", "]"):
            depth = max(depth - 1, 0)
            buf.append(tok)
            continue
        if depth:
            buf.append(tok)
            continue
        frame = stack[-1]
        if kind == "{":
            prelude = _strip(buf)
            buf = []
            if prelude and prelude[0].kind == "at":
                name = prelude[0].value
                sheet.at_rules.append((name, prelude[1:], prelude[0].line))
                if name.endswith("keyframes"):
                    stack.append("keyframes")
                elif name in DECLARATION_AT_RULES:
                    stack.append("decls")
                else:
                    stack.append("rules")
            elif frame == "keyframes":
                stack.append("kdecls")
            else:
                if prelude:
                    sheet.rules.append(Rule(prelude, prelude[0].line))
                stack.append("decls")
            continue
        if kind == "}":
            if frame in ("decls", "kdecls"):
                _declaration(sheet, buf, frame == "kdecls")
            buf = []
            if len(stack) > 1:
                stack.pop()
            else:
                sheet.errors.append((tok.line, "unmatched }"))
            continue
        if kind == ";":
            if frame in ("decls", "kdecls"):
                _declaration(sheet, buf, frame == "kdecls")
            else:
                prelude = _strip(buf)
                if prelude and prelude[0].kind == "at":
                    sheet.at_rules.append((prelude[0].value, prelude[1:], prelude[0].line))
            buf = []
            continue
        buf.append(tok)
    if stack[-1] in ("decls", "kdecls") and inline:
        _declaration(sheet, buf, False)
    if depth:
        sheet.errors.append((tokens[-1].line, "unclosed ( or ["))
    if len(stack) > 1 and not inline:
        sheet.errors.append((tokens[-1].line if tokens else line, "unclosed {"))
    return sheet


def _declaration(sheet: Sheet, buf: list[Token], keyframes: bool) -> None:
    toks = _strip(buf)
    if not toks:
        return
    if toks[0].kind != "ident":
        sheet.errors.append((toks[0].line, "declaration without a property name"))
        return
    rest = _strip(list(toks[1:]))
    if not rest or rest[0].kind != ":":
        sheet.errors.append((toks[0].line, f"expected ':' after {toks[0].value}"))
        return
    value = [t for t in _strip(list(rest[1:]))]
    if len(value) >= 2 and value[-1].kind == "ident" and value[-1].value.lower() == "important" \
            and value[-2].kind == "delim" and value[-2].value == "!":
        value = list(_strip(value[:-2]))
    sheet.declarations.append(Declaration(toks[0].value.lower() if not toks[0].value.startswith("--")
                                          else toks[0].value, tuple(value), toks[0].line, keyframes))
