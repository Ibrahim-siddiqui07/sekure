"""Weighted findings per KLOC of logical lines, graded A-E. Uncalibrated by design (see the Phase 4 spec)."""
from __future__ import annotations

from dataclasses import dataclass, field

from .model import SIGNAL_TIERS, Finding, ToolRun

KLOC_FLOOR = 0.2  # 200 logical lines: a tiny file or diff cannot jump to E on one finding
BANDS = (("A", 2.0), ("B", 5.0), ("C", 10.0), ("D", 20.0))
WORST = "E"


@dataclass(frozen=True)
class SignalStat:
    signal: str
    tier: str
    measured: bool
    count: int = 0
    weighted: float = 0.0


@dataclass
class Score:
    grade: str | None  # None: nothing to scan
    weighted_density: float
    logical_lines: int
    files: int
    signals: dict[str, SignalStat] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    measured: list[str] = field(default_factory=list)
    not_measured: dict[str, str] = field(default_factory=dict)

    @property
    def kloc(self) -> float:
        return max(self.logical_lines / 1000, KLOC_FLOOR)


def grade(density: float) -> str:
    return next((band for band, limit in BANDS if density <= limit), WORST)


def dedupe(findings: list[Finding]) -> list[Finding]:
    """One finding per (path, line, signal): several rules on one construct count once, at the highest tier."""
    best: dict[tuple[str, int, str], Finding] = {}
    for finding in sorted(findings, key=lambda f: (-f.weight, f.rule, f.message)):
        best.setdefault((finding.path, finding.line, finding.signal), finding)
    return sorted(best.values())


def score(runs: list[ToolRun], logical_lines: int, files: int) -> Score:
    measured_signals = {s for run in runs if run.measured for s in run.signals}
    all_signals = sorted({s for run in runs for s in run.signals})
    findings = dedupe([f for run in runs if run.measured for f in run.findings])
    stats: dict[str, SignalStat] = {}
    for signal in all_signals:
        hits = [f for f in findings if f.signal == signal]
        tier = SIGNAL_TIERS.get(signal, hits[0].tier if hits else "B")
        stats[signal] = SignalStat(signal, tier, signal in measured_signals, len(hits), sum(f.weight for f in hits))
    result = Score(
        grade=None, weighted_density=0.0, logical_lines=logical_lines, files=files, signals=stats,
        findings=findings, measured=sorted(run.tool for run in runs if run.measured),
        not_measured={run.tool: run.error for run in sorted(runs, key=lambda r: r.tool) if run.error is not None},
    )
    if files:
        result.weighted_density = round(sum(f.weight for f in findings) / result.kloc, 4)
        result.grade = grade(result.weighted_density)
    return result


def hotspots(result: Score, limit: int) -> list[Finding]:
    """Heaviest findings first; ties go to the file carrying the most weight."""
    per_file: dict[str, float] = {}
    for finding in result.findings:
        per_file[finding.path] = per_file.get(finding.path, 0.0) + finding.weight
    ranked = sorted(result.findings, key=lambda f: (-f.weight, -per_file[f.path], f.path, f.line, f.signal))
    return ranked[:limit]
