"""Status line text. Claude Code pipes session JSON on stdin; we print one line."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .profile import Profile
from .state import State

SEP = " ▸ "


def render(prof: Profile | None, st: State, cost: float | None, tools: dict[str, bool] | None) -> str:
    if prof is None:
        return f"sekure{SEP}not configured"
    parts = ["sekure", prof.preset, st.step or "idle"]
    if cost is not None:
        parts.append(f"${cost:.2f}")
    if st.off:
        parts.append("OFF")
    degraded = sorted(name for name, ok in (tools or {}).items() if not ok)
    if degraded:
        parts.append("degraded: " + ", ".join(degraded))
    return SEP.join(parts)


def cost_from(payload: dict[str, Any]) -> float | None:
    cost = payload.get("cost")
    if isinstance(cost, dict) and isinstance(cost.get("total_cost_usd"), (int, float)):
        return float(cost["total_cost_usd"])
    return None


def cwd_from(payload: dict[str, Any]) -> Path:
    workspace = payload.get("workspace")
    current = workspace.get("current_dir") if isinstance(workspace, dict) else None
    return Path(current or payload.get("cwd") or os.getcwd())
