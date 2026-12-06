"""Render the SessionStart block: tiny, stable ordering, <=200 tokens."""
from __future__ import annotations

from typing import Sequence

from . import toolcache
from .profile import Profile
from .skills import Skill

MAX_CHARS = 800  # 200 tokens at 4 chars/token
_SHOWN_CRITICAL = 5


def render_session_context(
    prof: Profile | None,
    catalog: Sequence[Skill],
    tool_cache: dict[str, bool] | None,
    off: bool,
    plugin_version: str,
    resume_step: str = "",
    security_error: str | None = None,
) -> str:
    if prof is None:
        return with_security_notice(
            "sekure: not configured in this repo. Before other work, use the onboard skill "
            "(short interview -> .sekure/profile.toml).",
            security_error,
        )
    lines = [
        f"sekure {plugin_version} | preset {prof.preset} | priorities {' > '.join(prof.priorities)}",
        _critical_line(prof.critical_paths),
        "skills: " + _skills_line(catalog, prof.disabled_skills(), tool_cache),
        "Before acting on a request, invoke the matching sekure skill with the Skill tool. Flow: build -> verify -> review. Critical paths: opus + security review; 4by1 on high-stakes calls.",
    ]
    if security_error:
        lines.insert(1, security_notice(security_error))
    if resume_step:
        lines.append(f"sekure: context was compacted; resume step: {resume_step} (continue that skill's procedure).")
    if off:
        lines.append("sekure OFF: warnings, hints and auto-panels paused; hard blocks still on.")
    if prof.sekure_version and prof.sekure_version != plugin_version:
        lines.append(f"sekure: project pins {prof.sekure_version}, plugin is {plugin_version}; run `sekure update`.")
    if prof.violations:
        lines.append("sekure: ignored overrides: " + "; ".join(prof.violations))
    if tool_cache is None:
        lines.append("sekure: tools unchecked; run `sekure doctor`.")
    return _clip("\n".join(lines))


def security_notice(cause: str) -> str:
    return f"sekure: security hooks DISABLED: {cause}"


def with_security_notice(text: str, cause: str | None) -> str:
    return f"{text}\n{security_notice(cause)}" if cause else text


def _critical_line(critical: Sequence[str]) -> str:
    shown = ", ".join(critical[:_SHOWN_CRITICAL])
    extra = len(critical) - _SHOWN_CRITICAL
    return f"critical: {shown}" + (f" (+{extra} more)" if extra > 0 else "")


def _skills_line(catalog: Sequence[Skill], disabled: frozenset[str], cache: dict[str, bool] | None) -> str:
    parts = []
    for skill in catalog:
        if skill.name in disabled:
            continue
        gone = toolcache.missing(cache, skill.requires)
        parts.append(f"{skill.name} (needs {', '.join(gone)})" if gone else skill.name)
    return ", ".join(parts) if parts else "(none)"


def _clip(text: str) -> str:
    return text if len(text) <= MAX_CHARS else text[: MAX_CHARS - 3] + "..."
