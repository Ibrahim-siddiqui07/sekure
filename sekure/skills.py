"""Parse SKILL.md frontmatter into an immutable catalog.

Sekure's own keys (triggers, requires) live under the standard `metadata:` map, because the
Agent Skills reference validator rejects unknown top-level keys. Values are comma-separated strings.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


_BLOCK_INDICATOR = re.compile(r"[>|][+-]?")


class SkillError(ValueError):
    """Raised for malformed SKILL.md files."""


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    when_to_use: str
    triggers: tuple[str, ...]
    requires: tuple[str, ...]
    path: Path

    def listing_text(self) -> str:
        return f"{self.name}: {self.description} {self.when_to_use}".strip()


def parse_frontmatter(text: str) -> dict[str, Any]:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        raise SkillError("unterminated frontmatter")
    meta: dict[str, Any] = {}
    section: dict[str, Any] | None = None
    lines = text[4:end].splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.strip().partition(":")
        if not sep:
            continue
        if line[0].isspace():
            if section is not None:
                section[key.strip()] = _parse_value(value.strip())
            continue
        value = value.strip()
        if _BLOCK_INDICATOR.fullmatch(value):
            block: list[str] = []
            while index < len(lines) and (not lines[index].strip() or lines[index][0].isspace()):
                block.append(lines[index].strip())
                index += 1
            meta[key.strip()] = _join_block(value[0], block)
            section = None
        elif value:
            meta[key.strip()] = _parse_value(value)
            section = None
        else:
            section = {}
            meta[key.strip()] = section
    return meta


def _join_block(style: str, block: list[str]) -> str:
    if style == ">":
        return " ".join(part for part in block if part).strip()
    return "\n".join(block).strip()


def _parse_value(raw: str) -> Any:
    if raw.startswith("[") and raw.endswith("]"):
        return [_unquote(item.strip()) for item in raw[1:-1].split(",") if item.strip()]
    return _unquote(raw)


def _unquote(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        return raw[1:-1]
    return raw


def _csv(value: Any) -> tuple[str, ...]:
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = value.split(",")
    else:
        return ()
    return tuple(item.strip() for item in items if item.strip())


def load_skill(skill_md: Path) -> Skill:
    meta = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    folder = skill_md.parent.name
    name = meta.get("name", "")
    if name != folder:
        raise SkillError(f"{skill_md}: name '{name}' does not match folder '{folder}'")
    if not meta.get("description"):
        raise SkillError(f"{skill_md}: description is required")
    extra = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    return Skill(
        name=name,
        description=meta["description"],
        when_to_use=meta.get("when_to_use", ""),
        triggers=_csv(extra.get("triggers")),
        requires=_csv(extra.get("requires")),
        path=skill_md,
    )


def load_catalog(root: Path) -> tuple[Skill, ...]:
    if not root.is_dir():
        return ()
    return tuple(load_skill(p) for p in sorted(root.glob("*/SKILL.md")))
