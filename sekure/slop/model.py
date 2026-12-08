"""Shared value types for the slop scanner."""
from __future__ import annotations

from dataclasses import dataclass

TIER_WEIGHTS = {"A": 1.0, "B": 0.5}
# Every signal and its tier. A: high precision. B: judgment, or an unvalidated heuristic.
SIGNAL_TIERS = {
    "swallowed-error": "A", "unused-code": "A", "undefined-name": "A", "stub": "A", "debug-output": "A",
    "chat-residue": "A",
    "unused-argument": "B", "commented-out-code": "B", "footgun": "B", "too-many-params": "B", "complexity": "B",
    "narrating-comment": "B", "type-escape": "B", "shadowing": "B",
    "unexplained-suppression": "A", "duplicated-block": "B", "todo-marker": "B",
    "broad-catch": "B", "useless-catch": "B", "bare-except": "A", "file-suppression": "B",
}
# Signals that weigh less than their tier: a marker is a note, not a defect.
SIGNAL_WEIGHTS = {"todo-marker": 0.25}


@dataclass(frozen=True, order=True)
class Finding:
    path: str
    line: int
    signal: str
    tier: str  # "A" high precision, "B" judgment
    rule: str  # tool rule id, e.g. "F401" or "sekure.chat-residue"
    message: str

    @property
    def weight(self) -> float:
        return SIGNAL_WEIGHTS.get(self.signal, TIER_WEIGHTS[self.tier])


@dataclass(frozen=True)
class ToolRun:
    tool: str
    signals: tuple[str, ...]  # what this tool measures
    findings: tuple[Finding, ...] = ()
    error: str | None = None  # set: the tool did not run, so its signals are "not measured"
    unmeasured_paths: tuple[str, ...] = ()  # the tool ran, but could not check these files

    def partial_note(self) -> dict[str, str]:
        """For a not-measured listing: the files this run could not check, if any."""
        if not self.unmeasured_paths:
            return {}
        paths = sorted(self.unmeasured_paths)
        more = f" and {len(paths) - 5} more" if len(paths) > 5 else ""
        return {f"{self.tool} on {len(paths)} file(s)": ", ".join(paths[:5]) + more}

    @property
    def measured(self) -> bool:
        return self.error is None
