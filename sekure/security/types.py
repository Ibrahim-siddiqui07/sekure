"""Shared value types for the security engine."""
from __future__ import annotations

from dataclasses import dataclass

ALLOW_HINT = "To allow a reviewed exact command, add it to ~/.sekure/allow.toml."


@dataclass(frozen=True)
class Finding:
    """A detector hit. `subject` is what an allow-list entry must match exactly."""

    rule_id: str
    reason: str
    hint: str = ""


@dataclass(frozen=True)
class Decision:
    kind: str  # "allow" | "ask" | "deny"
    rule_id: str = ""
    reason: str = ""
    hint: str = ""

    def message(self) -> str:
        hint = self.hint.rstrip(". ")
        middle = f" {hint}." if hint else ""
        return f"sekure blocked ({self.rule_id}): {self.reason}.{middle} {ALLOW_HINT}"


@dataclass(frozen=True)
class Warning:
    rule_id: str
    line: int
    text: str

    def render(self, label: str) -> str:
        return f"{label}:{self.line} {self.rule_id}: {self.text}"


@dataclass(frozen=True)
class Lookup:
    """What a public registry says about one package name."""

    state: str  # "old" | "young" | "missing" | "error"
    reason: str = ""
    created: str = ""
