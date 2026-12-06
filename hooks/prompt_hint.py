import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from sekure.hook_entry import prompt_hint
except Exception:  # noqa: BLE001 - session_start already reports the problem once
    raise SystemExit(0)

raise SystemExit(prompt_hint(sys.stdin, sys.stdout))
