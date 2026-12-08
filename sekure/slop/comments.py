"""Stdlib comment scanner: elision and chat residue (tier A) and narrating comments (tier B, unvalidated heuristic).

Comments come from the lexers in `files`, so text inside strings never counts.
Linear time: each comment is cut to MAX_COMMENT_CHARS before any regex, and the regexes have no nested repeats.
"""
from __future__ import annotations

import re

from .files import Comment, Lexed, Source, lex
from .model import Finding

MAX_COMMENT_CHARS = 300
MIN_NARRATING_PER_FILE = 3  # research: the MDPI pattern rule is precise only with >= 3 per file
MIN_NARRATING_WORDS = 2
MAX_NARRATING_WORDS = 6

_RESIDUE = re.compile("|".join([
    r"\.\.\.\s*(?:rest|remainder|existing|previous|other|remaining)\b",
    r"\b(?:rest|remainder) of (?:the )?(?:\w+ ){0,3}(?:is |are |remains? |stays? )?"
    r"(?:unchanged|the same|as before|as is|omitted|elided)\b",
    r"\b(?:existing|previous|other|remaining|original) (?:code|implementation|logic|methods|functions)"
    r"(?: \w+){0,2}? (?:unchanged|here|goes here|omitted|as before)\b",
    r"\b(?:unchanged|same) (?:from|as) (?:before|above|the original|the previous)\b",
    r"\bhere(?:'s| is) (?:the |your )?(?:updated|modified|revised|complete|full|corrected|fixed|refactored)\b",
    r"\bas an ai\b",
    r"\bas a (?:large )?language model\b",
    r"\b(?:your|the) (?:code|logic|implementation) goes here\b",
    r"\b(?:add|insert|put|implement) (?:your|the) (?:own )?(?:code|logic|implementation) here\b",
    r"\b(?:omitted|elided|truncated|abbreviated) for brevity\b",
    r"\bi hope this helps\b",
    r"\blet me know if\b",
    r"\bi(?:'ve| have) (?:updated|changed|modified|added|removed|fixed|refactored) (?:the|this|your)\b",
]), re.IGNORECASE)

# Suppressions must say why on their own line (adapted from the user's earlier slop scorer).
_PY_SUPPRESSIONS = (
    re.compile(r"(?:^|#)\s*noqa\b(?::?\s*[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*)?(?P<rest>.*)$", re.IGNORECASE),
    re.compile(r"(?:^|#)\s*(?:type|pyright):\s*ignore\b(?:\[[^\]]*\])?(?P<rest>.*)$"),
)
_JS_SUPPRESSIONS = (  # (pattern, separator before the reason or "")
    (re.compile(r"^\s*eslint-disable(?:-next-line|-line)?\b(?P<rest>.*)$"), "--"),
    (re.compile(r"^\s*@ts-(?:ignore|expect-error|nocheck)\b(?P<rest>.*)$"), ""),
    (re.compile(r"^\s*biome-ignore(?:-all|-start)?(?![-\w])(?P<rest>.*)$"), ":"),
)
# Whole-file suppressions: (pattern, separator before the reason or ""). Python ones count only on their own line;
# `type: ignore` is whole-file only above the first code line; `eslint-disable` only without a rule list.
_PY_FILE_SUPPRESSIONS = (
    (re.compile(r"^\s*(?:ruff|flake8)\s*:\s*noqa\b(?::?\s*[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*)?(?P<rest>.*)$",
                re.IGNORECASE), ""),
    (re.compile(r"^\s*mypy\s*:\s*ignore-errors\b(?P<rest>.*)$"), ""),
)
_PY_TOP_IGNORE = re.compile(r"^\s*type:\s*ignore\b(?:\[[^\]]*\])?(?P<rest>.*)$")
_JS_FILE_SUPPRESSIONS = (
    (re.compile(r"^\s*eslint-disable(?![-\w])(?P<rest>.*)$"), "--"),
    (re.compile(r"^\s*@ts-nocheck\b(?P<rest>.*)$"), ""),
    (re.compile(r"^\s*biome-ignore-all(?![-\w])(?P<rest>.*)$"), ":"),
)
_REASON = re.compile(r"[A-Za-z]{3,}")
_MARKER = re.compile(r"\b(?:TODO|FIXME|HACK|XXX)\b")

# Step narration (MDPI Narrative Comment pattern): "Step 1:", "First, we", "Now we", "This function returns",
# or an imperative verb from a closed list followed by an article ("Initialize the", "Create a new").
_STEP = re.compile(
    r"^(?:step\s*\d+\b"
    r"|(?:first|then|next|now|finally|here),?\s+(?:we|let's|let\s+us|i)\b"
    r"|this\s+(?:function|method|class|helper|block|loop|code)\s+[a-z]+"
    r"|(?:initiali[sz]e|init|calculate|compute|create|return|set|get|check|loop|iterate|define|call|import"
    r"|increment|update|add|append|print|convert|store|assign|declare|instantiate|validate|parse|build|fetch|load"
    r"|save|handle|process)\s+(?:the|a|an|new|our|all|each|over|through)\b)",
    re.IGNORECASE,
)

_PRAGMA = re.compile(r"^(?:!|noqa\b|type:|pylint:|pyright:|mypy:|fmt:|isort:|ruff:|pragma\b|coding[:=]|-\*-|"
                     r"eslint|@ts-|istanbul\b|prettier-ignore|biome-ignore|c8\b|jshint|global\b|#region|#endregion)",
                     re.IGNORECASE)
_CODE_CHARS = re.compile(r"[=(){};\[\]<>]|https?://|`")
_WORD = re.compile(r"[A-Za-z][A-Za-z']*|\d+")
_IDENT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_CAMEL = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")

STOPWORDS = frozenset({
    "the", "a", "an", "to", "of", "and", "or", "this", "that", "it", "its", "is", "are", "be", "we", "our", "for",
    "in", "on", "with", "by", "from", "into", "then", "now", "here", "over", "all", "each", "every", "if", "whether",
    "as", "at", "up", "out", "new", "current", "given", "some", "any", "value", "variable", "var",
})
# A comment that gives a reason or a constraint is never narration.
EXPLAINS = frozenset({
    "because", "since", "why", "so", "otherwise", "avoid", "ensure", "ensures", "must", "should", "never", "always",
    "note", "todo", "fixme", "hack", "xxx", "workaround", "until", "unless", "but", "however", "instead", "only",
    "don't", "doesn't", "can't", "won't", "isn't", "not", "may", "might", "could", "would", "assume", "assumes",
    "keep", "careful", "important", "warning", "see", "per", "fallback", "legacy",
})
# Words a statement's shape implies, keyed by a token in the code.
SHAPES: dict[str, tuple[str, ...]] = {
    "return": ("return",), "yield": ("return", "yield"),
    "import": ("import",), "require": ("import",), "from": ("import",),
    "for": ("loop", "iterate", "go"), "while": ("loop", "iterate"), "forEach": ("loop", "iterate"),
    "if": ("check", "test"), "elif": ("check", "test", "otherwise"),
    "def": ("define", "function", "method", "helper"), "function": ("define", "function", "method", "helper"),
    "class": ("define", "class", "create"),
    "raise": ("raise", "throw", "error", "exception"), "throw": ("raise", "throw", "error", "exception"),
    "try": ("try",), "except": ("catch", "handle", "exception", "error"), "catch": ("catch", "handle", "error"),
    "print": ("print", "log", "output"), "console": ("print", "log", "output"),
    "await": ("wait", "await"), "async": ("async",), "new": ("create", "instantiate", "make", "construct"),
    "append": ("add", "append", "push"), "push": ("add", "append", "push"), "extend": ("add", "append"),
    "len": ("length", "count", "size"), "length": ("length", "count", "size"),
    "None": ("none", "null"), "null": ("null", "none"), "undefined": ("null", "undefined"),
    "True": ("true",), "False": ("false",), "true": ("true",), "false": ("false",),
}
ASSIGN_WORDS = ("set", "assign", "store", "save", "initialize", "init", "create", "define", "declare", "get",
                "compute", "calculate", "make", "update")
CALL_WORDS = ("call", "invoke", "run", "execute", "get", "fetch", "create", "make", "compute")


def _stem(word: str) -> str:
    word = word.lower().strip("'")
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _code_vocabulary(code: str) -> set[str]:
    words: set[str] = set()
    for ident in _IDENT.findall(code):
        words.add(_stem(ident))
        words.update(_stem(part) for part in _CAMEL.findall(ident.replace("$", "")))
        words.update(_stem(part) for part in ident.split("_") if part)
        words.update(SHAPES.get(ident, ()))
    if re.search(r"\+=\s*1\b|\+\+", code):
        words.update(("increment", "add", "increase", "bump"))
    if re.search(r"-=\s*1\b|--", code):
        words.update(("decrement", "subtract", "decrease"))
    if "+=" in code:
        words.update(("add", "append", "accumulate"))
    if re.search(r"(?<![=!<>])=(?![=>])", code):
        words.update(ASSIGN_WORDS)
    if "(" in code:
        words.update(CALL_WORDS)
    if "=>" in code:
        words.update(SHAPES["function"])
    return {_stem(w) for w in words}


def _content_words(text: str) -> list[str] | None:
    """Content words of a comment, or None when it explains, is a pragma, or looks like code or prose."""
    if "\n" in text or _PRAGMA.match(text) or _CODE_CHARS.search(text):
        return None
    words = [w.lower() for w in _WORD.findall(text)]
    if any(w in EXPLAINS for w in words) or text.rstrip().endswith("?"):
        return None
    content = [_stem(w) for w in words if w not in STOPWORDS]
    return content if MIN_NARRATING_WORDS <= len(content) <= MAX_NARRATING_WORDS else None


def _step_narration(text: str) -> bool:
    if "\n" in text or _PRAGMA.match(text) or _CODE_CHARS.search(text) or text.rstrip().endswith("?"):
        return False
    if any(word.lower() in EXPLAINS for word in _WORD.findall(text)):
        return False
    return bool(_STEP.match(text.strip()))


def _narrates(comment: Comment, lexed: Lexed, comment_lines: set[int], vocabulary: dict[int, set[str]]) -> bool:
    """`vocabulary` caches each code line's words: a line carrying many comments is analysed once, not per comment."""
    if comment.trailing:
        line = comment.line
    else:
        if comment.line - 1 in comment_lines or comment.line + 1 in comment_lines:
            return False  # part of a comment block: prose, not narration
        line = comment.line + 1
    if line not in vocabulary:
        code = lexed.code.get(line, "")
        vocabulary[line] = _code_vocabulary(code) if code.strip() else set()
    words = _content_words(comment.text[:MAX_COMMENT_CHARS])
    return bool(words) and bool(vocabulary[line]) and set(words) <= vocabulary[line]


def unexplained(text: str, lang: str) -> bool:
    """A lint or type suppression with no reason after it on the same comment."""
    if lang == "python":
        found = next((m for m in (p.search(text) for p in _PY_SUPPRESSIONS) if m), None)
        return found is not None and not _REASON.search(found.group("rest"))
    for pattern, separator in _JS_SUPPRESSIONS:
        found = pattern.search(text)
        if found:
            rest = found.group("rest")
            return not _REASON.search(rest.partition(separator)[2] if separator else rest)
    return False


def file_suppression(comment: Comment, text: str, lang: str, first_code: float) -> bool | None:
    """None: not a whole-file suppression. Otherwise whether it gives a reason."""
    if lang == "python":
        if comment.trailing:
            return None
        patterns = list(_PY_FILE_SUPPRESSIONS)
        if comment.line < first_code:
            patterns.append((_PY_TOP_IGNORE, ""))
    else:
        patterns = list(_JS_FILE_SUPPRESSIONS)
    for pattern, separator in patterns:
        found = pattern.search(text)
        if found:
            before, _, reason = found.group("rest").partition(separator) if separator else ("", "", found.group("rest"))
            if separator == "--" and before.strip():
                return None  # `eslint-disable rule-a, rule-b`: scoped to those rules
            return bool(_REASON.search(reason))
    return None


def narrating_lines(lexed: Lexed) -> list[int]:
    """Lines of narrating comments (restating the code, or step narration), before the per-file threshold."""
    standalone = {c.line for c in lexed.comments if not c.trailing}
    vocabulary: dict[int, set[str]] = {}
    lines: list[int] = []
    for comment in lexed.comments:
        head = comment.text[:MAX_COMMENT_CHARS]
        if not _RESIDUE.search(head) and (_step_narration(head) or _narrates(comment, lexed, standalone, vocabulary)):
            lines.append(comment.line)
    return lines


def scan(source: Source, lexed: Lexed) -> list[Finding]:
    found: list[Finding] = []
    narrating = narrating_lines(lexed)
    if len(narrating) >= MIN_NARRATING_PER_FILE:
        found.extend(Finding(source.path, line, "narrating-comment", "B", "sekure.narrating-comment",
                             "comment narrates the code it labels; delete it or say why")
                     for line in narrating)
    first_code = min((n for n, code in lexed.code.items() if code.strip()), default=float("inf"))
    for comment in lexed.comments:
        head = comment.text[:MAX_COMMENT_CHARS]
        whole_file = file_suppression(comment, head, source.lang, first_code)
        if whole_file is False or (whole_file is None and unexplained(head, source.lang)):
            found.append(Finding(source.path, comment.line, "unexplained-suppression", "A",
                                 "sekure.unexplained-suppression", "suppression without a reason; say why after it"))
        elif whole_file:
            found.append(Finding(source.path, comment.line, "file-suppression", "B", "sekure.file-suppression",
                                 "suppression silences the whole file"))
        if _MARKER.search(head):
            found.append(Finding(source.path, comment.line, "todo-marker", "B", "sekure.todo-marker",
                                 "TODO/FIXME/HACK/XXX left in the code"))
        residue = _RESIDUE.search(head)
        if residue:
            found.append(Finding(source.path, comment.line, "chat-residue", "A", "sekure.chat-residue",
                                 f"elision or chat residue: {residue.group(0)!r}"))
    return sorted(found, key=lambda f: (f.line, f.rule))


def scan_text(text: str, lang: str, path: str = "<text>") -> list[Finding]:
    return scan(Source(path, lang, text), lex(text, lang))
