"""Per-project runtime state in .sekure/state.json (not committed)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from . import paths


@dataclass(frozen=True)
class State:
    off: bool = False
    step: str = ""

    def with_changes(self, **changes: object) -> "State":
        return replace(self, **changes)


def read_state(root: Path) -> State:
    try:
        data = json.loads(paths.state_path(root).read_text(encoding="utf-8"))
        return State(off=bool(data.get("off", False)), step=str(data.get("step", "")))
    except (OSError, ValueError, AttributeError):
        return State()


def write_state(root: Path, new_state: State) -> None:
    target = paths.state_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(new_state)), encoding="utf-8")
    os.replace(tmp, target)


def is_off(root: Path) -> bool:
    return os.environ.get("SEKURE_OFF") == "1" or read_state(root).off
