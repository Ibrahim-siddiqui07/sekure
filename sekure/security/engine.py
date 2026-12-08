"""Pure decision engine: tool call in, Decision (pre) or Warnings (post) out."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from . import allow, ask_rules, bash_rules, pkg_rules, secret_rules, shellparse, warn_rules
from .secret_rules import MAX_SCAN_BYTES
from .types import Decision, Finding, Warning

DEADLINE_S = 0.25
MAX_COMMAND_BYTES = 64 * 1024
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
CHECK_ERROR = "sekure.check-error"


_OVERSIZED = Decision("ask", "sekure.oversized", "command too large to check",
                      "split it into smaller commands or review it by hand")


class _Deadline(Exception):
    pass


def evaluate_pre(tool_name: str, tool_input: Any, cwd: Path, deadline_s: float = DEADLINE_S) -> Decision:
    """Never raises. A detector exception denies this one action; a missed deadline asks."""
    try:
        return _evaluate(tool_name, tool_input, cwd, time.monotonic() + deadline_s)
    except _Deadline:
        return Decision("ask", "sekure.deadline", "security checks ran out of time", "confirm this action manually")
    except shellparse.TooComplex:  # more tokens than the detectors can check in budget
        return _OVERSIZED
    except Exception as exc:  # noqa: BLE001 - a broken detector must not silently allow
        return Decision("deny", CHECK_ERROR, f"security check failed ({type(exc).__name__})", "rerun the action or report it")


def _evaluate(tool_name: str, tool_input: Any, cwd: Path, deadline: float) -> Decision:
    if tool_name != "Bash" and tool_name not in EDIT_TOOLS:
        return Decision("allow")
    if not isinstance(tool_input, dict):
        raise TypeError("tool_input is not an object")
    if tool_name == "Bash" and _oversized(tool_input.get("command")):
        return _OVERSIZED
    entries = allow.load(cwd)
    if tool_name == "Bash":
        subject, steps = _bash_steps(tool_input, cwd)
    else:
        subject, steps = _edit_steps(tool_name, tool_input)
    asks: list[Finding] = []
    for step in steps:
        # Every finding a step returned is decided first: a deny is final, even when the step was slow.
        # The deadline only turns "not decided yet" into ask.
        for finding in step():
            if allow.is_allowed(finding.rule_id, subject, entries):
                continue
            if not finding.rule_id.startswith("ask."):
                return Decision("deny", finding.rule_id, finding.reason, finding.hint)
            asks.append(finding)
        if _past(deadline):
            raise _Deadline
    if tool_name == "Bash":
        # The package check runs only after the fast detectors found no deny, on its own network budget
        # (pkg_rules.BUDGET_S) rather than the detector deadline. Its findings pass the allow-list like any other.
        package_asks: list[Finding] = []
        for finding in pkg_rules.check(subject, cwd):
            if allow.is_allowed(finding.rule_id, subject, entries):
                continue
            if not finding.rule_id.startswith("ask."):
                return Decision("deny", finding.rule_id, finding.reason, finding.hint)
            package_asks.append(finding)
        asks = package_asks + asks  # the package finding is the specific one (`sudo npm i <young>`)
    if asks:
        first = asks[0]
        others = list(dict.fromkeys(f.reason for f in asks[1:] if f.rule_id != first.rule_id))
        reason = "; also ".join([first.reason, *others])
        return Decision("ask", first.rule_id, reason, first.hint)
    return Decision("allow")


def _oversized(command: Any) -> bool:
    """Checked before any regex runs: padding must not buy time past the hook timeout."""
    if not isinstance(command, str) or len(command) <= MAX_COMMAND_BYTES // 4:
        return False
    return len(command) > MAX_COMMAND_BYTES or len(command.encode("utf-8", "surrogatepass")) > MAX_COMMAND_BYTES


def _past(deadline: float) -> bool:
    return time.monotonic() > deadline


def _bash_steps(tool_input: dict[str, Any], cwd: Path) -> tuple[str, list[Callable[[], list[Finding]]]]:
    command = tool_input.get("command")
    if not isinstance(command, str):
        raise TypeError("Bash command is not a string")
    return command, [lambda: bash_rules.check(command, cwd), lambda: ask_rules.check_bash(command)]


def _edit_steps(tool_name: str, tool_input: dict[str, Any]) -> tuple[str, list[Callable[[], list[Finding]]]]:
    path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
    text = "\n".join(new_content(tool_name, tool_input))[:MAX_SCAN_BYTES]
    return path, [lambda: secret_rules.scan(text), lambda: ask_rules.check_path(path)]


def new_content(tool_name: str, tool_input: dict[str, Any]) -> list[str]:
    """Only text being written: never old_string, never what is already on disk."""
    pieces: list[Any] = [tool_input.get("content"), tool_input.get("new_string"), tool_input.get("new_source")]
    edits = tool_input.get("edits")
    if isinstance(edits, list):
        pieces.extend(e.get("new_string") for e in edits if isinstance(e, dict))
    return [p for p in pieces if isinstance(p, str)]


def evaluate_post(tool_name: str, tool_input: Any, tool_response: Any) -> list[Warning]:
    """Warn-tier findings; empty on any error (warnings must never break a session)."""
    try:
        return warn_rules.check(tool_name, tool_input, tool_response)
    except Exception:  # noqa: BLE001 - a warning must never break the session
        return []
