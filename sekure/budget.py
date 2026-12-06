"""Always-on token budget (spec 4). chars/4 is a conservative proxy."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from .skills import load_catalog, parse_frontmatter

CHARS_PER_TOKEN = 4
LIMITS = {"agents_md": 1500, "agents_md_lines": 100, "descriptions": 2000, "session_start": 200, "total": 4000}


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


@dataclass(frozen=True)
class BudgetReport:
    agents_md: int
    agents_md_lines: int
    descriptions: int
    session_start: int

    @property
    def total(self) -> int:
        return self.agents_md + self.descriptions + self.session_start

    def violations(self, limits: dict[str, int] = LIMITS) -> list[str]:
        values = {
            "agents_md": self.agents_md,
            "agents_md_lines": self.agents_md_lines,
            "descriptions": self.descriptions,
            "session_start": self.session_start,
            "total": self.total,
        }
        return [f"{key}: {values[key]} > {limit}" for key, limit in limits.items() if values[key] > limit]


def measure(agents_md: Path, skills_root: Path, agents_root: Path, session_sample: str) -> BudgetReport:
    core = agents_md.read_text(encoding="utf-8") if agents_md.is_file() else ""
    skill_text = " ".join(s.listing_text() for s in load_catalog(skills_root))
    agent_text = " ".join(
        f"{meta.get('name', '')}: {meta.get('description', '')}"
        for meta in (parse_frontmatter(p.read_text(encoding="utf-8")) for p in sorted(agents_root.glob("*.md")))
    ) if agents_root.is_dir() else ""
    return BudgetReport(
        agents_md=estimate_tokens(core),
        agents_md_lines=len(core.splitlines()),
        descriptions=estimate_tokens(skill_text + " " + agent_text) if (skill_text or agent_text) else 0,
        session_start=estimate_tokens(session_sample),
    )
