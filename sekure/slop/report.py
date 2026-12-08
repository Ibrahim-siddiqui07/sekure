"""Human text and JSON views of a slop score."""
from __future__ import annotations

import json
from dataclasses import asdict

from .scan import Ratchet
from .score import Score, hotspots

TOP_HOTSPOTS = 10
MAX_SKIPPED_NAMED = 10
LANGUAGE_LABELS = {"python": "Python", "js": "TS/JS"}


def _languages(result: Score) -> dict:
    """Per-language view; empty when the score was not split by language."""
    return {} if "all" in result.languages else result.languages


def render_text(result: Score, scope: str = "repo", base: str | None = None) -> str:
    where = f"diff against {base}" if base else scope
    if not result.files:
        return f"slop: nothing to scan ({where}: no supported files or changed lines)\n"
    headline = (f"slop grade: {result.grade} (uncalibrated)  weighted density {result.weighted_density:.2f} per KLOC; "
                f"{result.tier_a} tier-A findings"
                if result.grade else "slop grade: not measured (no language's linter ran; see below)")
    lines = [headline, f"scope: {where}; {result.files} files, {result.logical_lines} logical lines"]
    for name, lang in _languages(result).items():
        label = LANGUAGE_LABELS.get(name, name)
        status = (f"{lang.grade}  {lang.weighted_density:.2f} per KLOC" if lang.measured
                  else f"not measured ({lang.reason}); left out of the overall grade")
        lines.append(f"  {label}: {status}  [{lang.files} files, {lang.lines} logical lines]")
    if result.elapsed_s is not None:
        lines.append(f"scanned {result.files} files in {result.elapsed_s:.2f} s")
    lines.append("signals:")
    width = max((len(s) for s in result.signals), default=0)
    for name, stat in sorted(result.signals.items()):
        value = f"{stat.count:4d}  tier {stat.tier}" if stat.measured else "   not measured"
        lines.append(f"  {name:<{width}} {value}")
    lines.extend(f"not measured: {tool} ({reason})" for tool, reason in result.not_measured.items())
    tier_a = [f for f in result.findings if f.tier == "A"]
    if scope == "diff" and tier_a:  # never hidden by the grade: one swallowed error in a big diff still shows
        lines.append(f"tier A findings ({len(tier_a)}):")
        lines.extend(f"  {f.path}:{f.line} {f.signal} {f.rule} {f.message}" for f in tier_a)
    top = hotspots(result, TOP_HOTSPOTS)
    if top:
        lines.append(f"top {len(top)} hotspots:")
        lines.extend(f"  {f.path}:{f.line} {f.signal} {f.rule} {f.message}" for f in top)
    else:
        lines.append("no findings")
    return "\n".join(lines) + "\n"


def to_json(result: Score, scope: str = "repo", base: str | None = None) -> str:
    signals = {name: ({"tier": s.tier, "count": s.count, "weighted": s.weighted} if s.measured else "not measured")
               for name, s in sorted(result.signals.items())}
    payload = {
        "grade": result.grade,
        "uncalibrated": True,
        "weighted_density": result.weighted_density,
        "tier_a_count": result.tier_a,
        "scope": scope,
        "base": base,
        "files": result.files,
        "logical_lines": result.logical_lines,
        "graded_lines": result.graded_lines,
        "languages": {name: {"grade": lang.grade, "weighted_density": lang.weighted_density, "files": lang.files,
                             "logical_lines": lang.lines, "measured": lang.measured, "reason": lang.reason}
                      for name, lang in _languages(result).items()},
        "signals": signals,
        "coverage": {"measured": result.measured, "not_measured": result.not_measured},
        "hotspots": [asdict(f) for f in hotspots(result, TOP_HOTSPOTS)],
        "findings": [asdict(f) for f in result.findings],
    }
    return json.dumps(payload, indent=2, sort_keys=False)


def render_ratchet(result: Ratchet, base: str) -> str:
    head = f"slop ratchet against {base}: {len(result.files)} changed files"
    lines = [f"{head}, {len({w.path for w in result.worse})} got worse" if result.worse
             else f"{head}; no changed file got worse"]
    lines.extend(f"  {w.path}: {w.signal} was {w.was} → now {w.now}" for w in result.worse)
    if result.skipped:
        named = [f"{path} ({reason})" for path, reason in result.skipped.items()]
        more = f" and {len(named) - MAX_SKIPPED_NAMED} more" if len(named) > MAX_SKIPPED_NAMED else ""
        lines.append("skipped (generated / too large / filtered): " + ", ".join(named[:MAX_SKIPPED_NAMED]) + more)
    lines.extend(f"not measured: {tool} ({reason})" for tool, reason in result.not_measured.items())
    return "\n".join(lines) + "\n"


def ratchet_json(result: Ratchet, base: str) -> str:
    return json.dumps({"base": base, "files": result.files, "worse": [asdict(w) for w in result.worse],
                       "not_measured": result.not_measured, "skipped": result.skipped,
                       "unmeasured": result.unmeasured}, indent=2, ensure_ascii=False)
