"""Hook I/O. Every entry point returns 0 and never raises: hooks must not break sessions."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, TextIO

from . import __version__, context, matcher, paths, skills, state, toolcache
from . import statusline as statusline_mod
from .profile import Profile, ProfileError, load_profile

_log = logging.getLogger("sekure.hooks")


def _setup_logging() -> None:
    target = paths.log_path()
    current = next((h for h in _log.handlers if isinstance(h, logging.FileHandler)), None)
    if current is not None and Path(current.baseFilename) == target:
        return
    for old in list(_log.handlers):
        _log.removeHandler(old)
        old.close()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = logging.FileHandler(target, encoding="utf-8", delay=True)
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    _log.addHandler(handler)


def _guard(fn: Callable[[dict[str, Any], TextIO], None]) -> Callable[[TextIO, TextIO], int]:
    def runner(stdin: TextIO, stdout: TextIO) -> int:
        _setup_logging()
        try:
            payload = json.loads(stdin.read() or "{}")
            fn(payload if isinstance(payload, dict) else {}, stdout)
        except Exception:  # noqa: BLE001 - hooks must fail open and log, never crash the session
            _log.exception("hook %s failed", fn.__name__)
        return 0
    return runner


def _root(payload: dict[str, Any]) -> Path:
    return paths.find_project_root(Path(payload.get("cwd") or Path.cwd()))


def _emit(stdout: TextIO, event: str, text: str) -> None:
    stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


def _load(root: Path) -> tuple[Profile | None, str | None]:
    try:
        return load_profile(root), None
    except ProfileError as exc:
        return None, str(exc)


def security_status() -> str | None:
    """None when the security engine imports and answers; otherwise the cause (never raises)."""
    try:
        from .security import engine
        probe = engine.evaluate_pre("Bash", {"command": "true"}, Path.cwd())
        return None if probe.kind == "allow" else f"self-check returned {probe.kind} ({probe.rule_id})"
    except Exception as exc:  # noqa: BLE001 - the whole point is to report any failure
        return f"{type(exc).__name__}: {exc}"[:200]


@_guard
def session_start(payload: dict[str, Any], stdout: TextIO) -> None:
    root = _root(payload)
    disabled = security_status()
    prof, error = _load(root)
    if error:
        _emit(stdout, "SessionStart", context.with_security_notice(f"sekure: profile error, fix .sekure/profile.toml: {error}"[:800], disabled))
        return
    step = state.read_state(root).step if payload.get("source") == "compact" else ""
    text = context.render_session_context(
        prof, skills.load_catalog(paths.skills_dir()), toolcache.read_cache(), state.is_off(root), __version__,
        resume_step="" if step in ("", "idle") else step, security_error=disabled,
    )
    _emit(stdout, "SessionStart", text)


@_guard
def prompt_hint(payload: dict[str, Any], stdout: TextIO) -> None:
    root = _root(payload)
    if state.is_off(root):
        return
    prof, _ = _load(root)
    if prof is None or not prof.config.get("matcher", {}).get("enabled", True):
        return
    index = matcher.build_index(skills.load_catalog(paths.skills_dir()))
    hit = matcher.match(str(payload.get("prompt", "")), index, prof.disabled_skills())
    if hit:
        _emit(stdout, "UserPromptSubmit", f"sekure: this request matches the `{hit.skill}` skill. Invoke it first with the Skill tool (sekure:{hit.skill}), then follow its steps.")


def _tool_call(stdin: TextIO) -> tuple[dict[str, Any], Path]:
    payload = json.loads(stdin.read() or "{}")
    payload = payload if isinstance(payload, dict) else {}
    return payload, Path(payload.get("cwd") or Path.cwd())


def pre_tool(stdin: TextIO, stdout: TextIO) -> int:
    """PreToolUse: deny/ask via hookSpecificOutput, silence to allow. Block and ask tiers ignore `sekure off`
    and the profile on purpose. Always exits 0; an unreadable payload or missing engine fails open."""
    _setup_logging()
    try:
        from .security import engine
        payload, cwd = _tool_call(stdin)
        decision = engine.evaluate_pre(str(payload.get("tool_name", "")), payload.get("tool_input"), cwd)
        if decision.kind != "allow":
            stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision.kind,
                "permissionDecisionReason": decision.message(),
            }}))
    except Exception:  # noqa: BLE001 - environment problems fail open; SessionStart reports them
        _log.exception("pre_tool failed")
    return 0


@_guard
def post_tool(payload: dict[str, Any], stdout: TextIO) -> None:
    """PostToolUse: warn-tier findings as additionalContext. Honours `sekure off` and hooks.warn_tier."""
    root = _root(payload)
    if state.is_off(root):
        return
    prof, _ = _load(root)
    if prof is not None and prof.config.get("hooks", {}).get("warn_tier", True) is False:
        return
    from .security import engine
    tool_input = payload.get("tool_input")
    found = engine.evaluate_post(str(payload.get("tool_name", "")), tool_input, payload.get("tool_response"))
    if not found:
        return
    label = Path(str(tool_input.get("file_path", "") if isinstance(tool_input, dict) else "")).name or "fetched"
    lines = [w.render(label) for w in found]
    _emit(stdout, "PostToolUse", "sekure warnings (advisory, fix or ignore):\n" + "\n".join(lines))


def statusline(stdin: TextIO, stdout: TextIO) -> int:
    """Status line command: any failure prints a placeholder instead of nothing."""
    _setup_logging()
    try:
        payload = json.loads(stdin.read() or "{}")
        payload = payload if isinstance(payload, dict) else {}
        root = paths.find_project_root(statusline_mod.cwd_from(payload))
        prof = load_profile(root)
        line = statusline_mod.render(prof, state.read_state(root), statusline_mod.cost_from(payload), toolcache.read_cache())
    except Exception:  # noqa: BLE001 - never crash the status line; log and show a placeholder
        _log.exception("statusline failed")
        line = "sekure ?"
    stdout.write(line + "\n")
    return 0
