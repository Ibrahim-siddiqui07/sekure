"""Weighted findings per KLOC of logical lines, graded A-E. Uncalibrated by design (see the Phase 4 spec).

Each language is graded on its own lines, and only when its structural linter ran: lines a linter never saw must
not dilute the findings of the languages it did see. "Not measured" never improves a grade.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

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


@dataclass(frozen=True)
class Lang:
    """A language's share of the scan: its logical lines, files, and whether its structural linter ran."""
    lines: int
    files: int
    measured: bool
    reason: str = ""  # why it is not measured


@dataclass(frozen=True)
class LangScore:
    grade: str | None  # None: its linter did not run
    weighted_density: float | None
    lines: int
    files: int
    measured: bool
    reason: str = ""


@dataclass
class Score:
    grade: str | None  # None: nothing to scan (files == 0), or no language's linter ran
    weighted_density: float
    logical_lines: int  # every scanned line
    files: int
    signals: dict[str, SignalStat] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    measured: list[str] = field(default_factory=list)
    not_measured: dict[str, str] = field(default_factory=dict)
    languages: dict[str, LangScore] = field(default_factory=dict)
    graded_lines: int = 0  # lines of the graded languages: the overall denominator
    tier_a: int = 0  # tier-A findings in graded languages: shown beside the density, which a large change dilutes
    unchecked: dict[str, str] = field(default_factory=dict)  # scanned files a linter ran on but could not check
    elapsed_s: float | None = None

    @property
    def kloc(self) -> float:
        return _kloc(self.graded_lines)

    @property
    def unmeasured(self) -> dict[str, str]:
        """Scanned languages whose structural linter did not run, and files a linter could not check, with why."""
        found = {name: lang.reason for name, lang in self.languages.items() if not lang.measured and lang.files}
        return {**found, **self.unchecked}


def _kloc(lines: int) -> float:
    return max(lines / 1000, KLOC_FLOOR)


def grade(density: float) -> str:
    return next((band for band, limit in BANDS if density <= limit), WORST)


def dedupe(findings: list[Finding]) -> list[Finding]:
    """One finding per (path, line, signal): several rules on one construct count once, at the highest tier."""
    best: dict[tuple[str, int, str], Finding] = {}
    for finding in sorted(findings, key=lambda f: (-f.weight, f.rule, f.message)):
        best.setdefault((finding.path, finding.line, finding.signal), finding)
    return sorted(best.values())


def score(runs: list[ToolRun], logical_lines: int, files: int, languages: dict[str, Lang] | None = None,
          lang_of: Callable[[str], str] | None = None) -> Score:
    """Without `languages`, everything is one graded group."""
    if languages is None or lang_of is None:
        languages, lang_of = {"all": Lang(logical_lines, files, True)}, (lambda _path: "all")
    measured_signals = {s for run in runs if run.measured for s in run.signals}
    all_signals = sorted({s for run in runs for s in run.signals})
    findings = dedupe([f for run in runs if run.measured for f in run.findings])
    stats: dict[str, SignalStat] = {}
    for signal in all_signals:
        hits = [f for f in findings if f.signal == signal]
        tier = SIGNAL_TIERS.get(signal, hits[0].tier if hits else "B")
        stats[signal] = SignalStat(signal, tier, signal in measured_signals, len(hits), sum(f.weight for f in hits))
    weight: dict[str, float] = {}
    for finding in findings:
        weight[lang_of(finding.path)] = weight.get(lang_of(finding.path), 0.0) + finding.weight
    per_lang: dict[str, LangScore] = {}
    for name, lang in sorted(languages.items()):
        if lang.measured and lang.files:
            density = round(weight.get(name, 0.0) / _kloc(lang.lines), 4)
            per_lang[name] = LangScore(grade(density), density, lang.lines, lang.files, True)
        else:
            per_lang[name] = LangScore(None, None, lang.lines, lang.files, False, lang.reason)
    graded = [name for name, lang in per_lang.items() if lang.measured]
    result = Score(
        grade=None, weighted_density=0.0, logical_lines=logical_lines, files=files, signals=stats,
        findings=findings, measured=sorted(run.tool for run in runs if run.measured),
        not_measured={**{run.tool: run.error for run in sorted(runs, key=lambda r: r.tool) if run.error is not None},
                      **{k: v for run in runs for k, v in run.partial_note().items()}},
        languages=per_lang, graded_lines=sum(per_lang[name].lines for name in graded),
    )
    if files and graded:
        result.weighted_density = round(sum(weight.get(name, 0.0) for name in graded) / result.kloc, 4)
        result.tier_a = sum(1 for f in findings if f.tier == "A" and lang_of(f.path) in graded)
        result.grade = grade(result.weighted_density)
    return result


def hotspots(result: Score, limit: int) -> list[Finding]:
    """Heaviest findings first; ties go to the file carrying the most weight."""
    per_file: dict[str, float] = {}
    for finding in result.findings:
        per_file[finding.path] = per_file.get(finding.path, 0.0) + finding.weight
    ranked = sorted(result.findings, key=lambda f: (-f.weight, -per_file[f.path], f.path, f.line, f.signal))
    return ranked[:limit]
