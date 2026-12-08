"""Turn interview answers into file changes. Diff first; apply only on confirmation."""
from __future__ import annotations

import difflib
import json
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from . import paths
from .fsutil import UnsafePathError as UnsafePathError, safe_write  # re-exported for callers
from .profile import PRIORITIES, build_profile
from .tomlw import dumps

BEGIN = "<!-- sekure:begin -->"
END = "<!-- sekure:end -->"
IMPORT_LINE = "@AGENTS.md"
SKILL_RULE_PREFIX = "Skill(sekure:"
BRAIN_FILES = {
    "docs/brain/index.md": "# Project brain\n\nIndex of what this project knows. Agents read this first, then open only the notes they need.\n\n- [[architecture]]\n- decisions/: one note per decision (`YYYY-MM-DD title.md`)\n- gotchas/: traps and their fixes\n",
    "docs/brain/architecture.md": "# Architecture\n\nHow the system fits together. Keep it short and current.\n",
    "docs/brain/decisions/README.md": "# Decisions\n\nOne note per decision: what, why, options considered, when to revisit.\n",
    "docs/brain/gotchas/README.md": "# Gotchas\n\nOne note per trap: symptom, cause, fix.\n",
}


class OnboardError(ValueError):
    """Raised when onboarding cannot proceed safely."""


@dataclass(frozen=True)
class Answers:
    preset: str = "balanced"
    priorities: list[str] = field(default_factory=lambda: list(PRIORITIES))
    critical_paths: list[str] = field(default_factory=list)
    team: bool = False
    vault: bool = True
    browser: bool = False
    stack: dict[str, Any] = field(default_factory=dict)
    overrides: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Answers":
        allowed = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise OnboardError(f"unknown answer keys: {unknown}")
        return cls(**data)


@dataclass(frozen=True)
class Change:
    path: Path
    before: str | None
    after: str


def profile_document(ans: Answers, version: str) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "sekure_version": version,
        "preset": ans.preset,
        "priorities": list(ans.priorities),
        "critical_paths": list(ans.critical_paths),
        "team": ans.team,
        "stack": dict(ans.stack),
        "features": {"vault": ans.vault, "browser": ans.browser, "context_mode": False, "rtk": True},
    }
    if ans.overrides:
        doc["overrides"] = dict(ans.overrides)
    return doc


def plan_changes(root: Path, ans: Answers, core_rules: str, version: str, preset_dirs: list[Path] | None = None) -> list[Change]:
    doc = profile_document(ans, version)
    prof = build_profile(doc, preset_dirs)
    candidates = [
        _change(paths.profile_path(root), dumps(doc)),
        _agents_md(root / "AGENTS.md", core_rules),
        _claude_md(root / "CLAUDE.md"),
        _settings(root / ".claude" / "settings.json", sorted(prof.disabled_skills())),
    ]
    if ans.vault:
        candidates += [_create_only(root / rel, text) for rel, text in BRAIN_FILES.items()]
    return [c for c in candidates if c is not None and c.before != c.after]


def _read(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _change(path: Path, after: str) -> Change:
    return Change(path, _read(path), after)


def _create_only(path: Path, text: str) -> Change | None:
    return None if path.exists() else Change(path, None, text)


def _agents_md(path: Path, core_rules: str) -> Change:
    before = _read(path)
    block = f"{BEGIN}\n{core_rules.rstrip()}\n{END}\n"
    if before is None:
        return Change(path, None, block)
    begins, ends = before.count(BEGIN), before.count(END)
    if begins > 1 or ends > 1 or begins != ends or (begins and before.index(END) < before.index(BEGIN)):
        raise OnboardError("malformed sekure markers in AGENTS.md")
    if begins:
        head, rest = before.split(BEGIN, 1)
        tail = rest.split(END, 1)[1].lstrip("\n")
        return Change(path, before, head + block + tail)
    return Change(path, before, before.rstrip("\n") + "\n\n" + block)


def _claude_md(path: Path) -> Change:
    before = _read(path)
    if before is None:
        return Change(path, None, IMPORT_LINE + "\n")
    if any(line.strip() == IMPORT_LINE for line in before.splitlines()):
        return Change(path, before, before)
    return Change(path, before, before.rstrip("\n") + "\n\n" + IMPORT_LINE + "\n")


def check_settings_shape(data: Any, path: Path) -> None:
    """Refuse (rather than crash on or clobber) a settings.json we do not understand."""
    if not isinstance(data, dict):
        raise OnboardError(f"{path}: top level must be a JSON object")
    perms = data.get("permissions", {})
    if not isinstance(perms, dict):
        raise OnboardError(f"{path}: permissions must be an object")
    deny = perms.get("deny", [])
    if not isinstance(deny, list) or not all(isinstance(rule, str) for rule in deny):
        raise OnboardError(f"{path}: permissions.deny must be a list of strings")


def _settings(path: Path, disabled: list[str]) -> Change | None:
    before = _read(path)
    if not disabled and before is None:
        return None
    try:
        data = json.loads(before) if before else {}
    except ValueError as exc:
        raise OnboardError(f"{path}: invalid JSON, fix it before onboarding ({exc})") from exc
    check_settings_shape(data, path)
    perms = data.get("permissions", {})
    deny = list(perms.get("deny", []))
    kept = [rule for rule in deny if not rule.startswith(SKILL_RULE_PREFIX)]
    merged = kept + [f"{SKILL_RULE_PREFIX}{name})" for name in disabled]
    if merged == deny:
        return Change(path, before, before or "")
    new_data = {**data, "permissions": {**perms, "deny": merged}}
    return Change(path, before, json.dumps(new_data, indent=2) + "\n")


def render_diff(changes: list[Change], root: Path) -> str:
    chunks = []
    for change in changes:
        rel = change.path.relative_to(root).as_posix()
        chunks.extend(difflib.unified_diff(
            (change.before or "").splitlines(keepends=True),
            change.after.splitlines(keepends=True),
            fromfile="/dev/null" if change.before is None else rel,
            tofile=rel,
        ))
    return "".join(chunks)


def apply_changes(changes: list[Change], root: Path) -> None:
    for change in changes:
        safe_write(change.path, change.after, root)
