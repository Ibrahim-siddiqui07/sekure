"""Duplicated code blocks: a stdlib stand-in for jscpd, adapted from the user's earlier slop scorer.

Lines are whitespace-normalized; blank, comment, import and bracket-only lines are skipped. Every run of WINDOW kept
lines is hashed; a run whose hash appears twice or more (across files or within one) marks its lines duplicated.
Work is linear in the lines scanned, and bounded: past MAX_LINES the signal is not measured.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Iterable

from .files import Lexed, Source, is_test_path, lex

WINDOW = 8
MAX_LINES = 300_000
_PUNCTUATION = frozenset("{}()[];,:")
_TRIVIAL = frozenset({"else:", "try:", "finally:", "pass", "return", "break", "continue", "} else {", "</div>"})
_IMPORTS = ("import ", "from ", "export * from ", "export {")


class TooLarge(Exception):
    """More lines than MAX_LINES: the signal is reported as not measured."""


@dataclass(frozen=True, order=True)
class Block:
    path: str
    start: int  # first and last line of the duplicated run
    end: int
    lines: int  # duplicated lines in the run (skipped lines not counted)
    other: tuple[str, int]  # where another copy starts


def _kept(source: Source, lexed: Lexed) -> list[tuple[int, str]]:
    raw = source.text.split("\n")  # only "\n" ends a line, as for the lexer and linters (not \f, \x85, U+2028)
    kept: list[tuple[int, str]] = []
    for number in sorted(lexed.code_lines):
        line = " ".join(raw[number - 1].split()) if number <= len(raw) else ""
        if line and line not in _TRIVIAL and not set(line) <= _PUNCTUATION and not line.startswith(_IMPORTS):
            kept.append((number, line))
    return kept


def find(sources: Iterable[Source], lexed: dict[str, Lexed] | None = None) -> list[Block]:
    """Duplicated blocks in non-test files. Raises TooLarge past MAX_LINES kept lines."""
    kept: dict[str, list[tuple[int, str]]] = {}
    total = 0
    for source in sources:
        if is_test_path(source.path):
            continue
        lines = _kept(source, (lexed or {}).get(source.path) or lex(source.text, source.lang))
        total += len(lines)
        if total > MAX_LINES:
            raise TooLarge(f"over {MAX_LINES} lines to compare")
        kept[source.path] = lines
    seen: dict[bytes, list[tuple[str, int]]] = {}
    for path, lines in kept.items():
        for k in range(len(lines) - WINDOW + 1):
            window = "\n".join(text for _, text in lines[k:k + WINDOW])
            seen.setdefault(hashlib.blake2b(window.encode(), digest_size=16).digest(), []).append((path, k))
    marked: dict[str, set[int]] = {}
    other_at: dict[tuple[str, int], tuple[str, int]] = {}
    for places in seen.values():
        if len(places) < 2:
            continue
        for path, k in places:
            marked.setdefault(path, set()).update(range(k, k + WINDOW))
            twin = next(p for p in places if p != (path, k))
            other_at.setdefault((path, k), (twin[0], kept[twin[0]][twin[1]][0]))
    return sorted(block for path, indexes in marked.items() for block in _blocks(path, indexes, kept[path], other_at))


def _blocks(path: str, indexes: set[int], lines: list[tuple[int, str]],
            other_at: dict[tuple[str, int], tuple[str, int]]) -> list[Block]:
    runs: list[list[int]] = []
    for index in sorted(indexes):
        if runs and index == runs[-1][-1] + 1:
            runs[-1].append(index)
        else:
            runs.append([index])
    return [Block(path, lines[run[0]][0], lines[run[-1]][0], len(run), other_at[(path, run[0])]) for run in runs]
