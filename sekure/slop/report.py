"""Human text and JSON views of a slop score."""
from __future__ import annotations

import json
from dataclasses import asdict

from .score import Score, hotspots

TOP_HOTSPOTS = 10


def render_text(result: Score, scope: str = "repo", base: str | None = None) -> str:
    where = f"diff against {base}" if base else scope
    if result.grade is None:
        return f"slop: nothing to scan ({where}: no supported files or changed lines)\n"
    lines = [
        f"slop grade: {result.grade} (uncalibrated)  weighted density {result.weighted_density:.2f} per KLOC",
        f"scope: {where}; {result.files} files, {result.logical_lines} logical lines",
        "signals:",
    ]
    width = max((len(s) for s in result.signals), default=0)
    for name, stat in sorted(result.signals.items()):
        value = f"{stat.count:4d}  tier {stat.tier}" if stat.measured else "   not measured"
        lines.append(f"  {name:<{width}} {value}")
    lines.extend(f"not measured: {tool} ({reason})" for tool, reason in result.not_measured.items())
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
        "scope": scope,
        "base": base,
        "files": result.files,
        "logical_lines": result.logical_lines,
        "signals": signals,
        "coverage": {"measured": result.measured, "not_measured": result.not_measured},
        "hotspots": [asdict(f) for f in hotspots(result, TOP_HOTSPOTS)],
        "findings": [asdict(f) for f in result.findings],
    }
    return json.dumps(payload, indent=2, sort_keys=False)
