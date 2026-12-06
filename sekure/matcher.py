"""Keyword router: prompt -> likely skill. No LLM; silent unless unambiguous."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from .skills import Skill

_NON_WORD = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Match:
    skill: str
    score: int


def normalize(text: str) -> str:
    return " " + _NON_WORD.sub(" ", text.lower()).strip() + " "


def build_index(catalog: Iterable[Skill]) -> tuple[tuple[str, str], ...]:
    pairs = {(normalize(t).strip(), s.name) for s in catalog for t in s.triggers}
    return tuple(sorted((p for p in pairs if p[0]), key=lambda p: (-len(p[0]), p)))


def match(prompt: str, index: tuple[tuple[str, str], ...], disabled: frozenset[str] = frozenset()) -> Match | None:
    text = normalize(prompt)
    scores: dict[str, int] = {}
    for trigger, skill in index:
        if skill not in disabled and f" {trigger} " in text:
            scores[skill] = scores.get(skill, 0) + len(trigger.split())
    if not scores:
        return None
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return Match(skill=ranked[0][0], score=ranked[0][1])
