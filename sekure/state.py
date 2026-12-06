"""Per-project runtime state, stored under sekure_home() (never inside the repo)."""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from . import paths
from .fsutil import safe_write


STEP_PATTERN = re.compile(r"^[a-z0-9_-]{1,32}$")


@dataclass(frozen=True)
class State:
    off: bool = False
    step: str = ""

    def with_changes(self, **changes: object) -> "State":
        return replace(self, **changes)


def read_state(root: Path) -> State:
    try:
        data = json.loads(paths.state_path(root).read_text(encoding="utf-8"))
        step = str(data.get("step", ""))
        return State(off=bool(data.get("off", False)), step=step if STEP_PATTERN.fullmatch(step) else "")
    except (OSError, ValueError, AttributeError):
        return State()


def write_state(root: Path, new_state: State) -> None:
    target = paths.state_path(root)
    safe_write(target, json.dumps(asdict(new_state)), paths.sekure_home())


def is_off(root: Path) -> bool:
    return os.environ.get("SEKURE_OFF") == "1" or read_state(root).off
