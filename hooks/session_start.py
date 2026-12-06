import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from sekure.hook_entry import session_start
except Exception:  # noqa: BLE001 - e.g. python3 < 3.11 has no tomllib; never break the session
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "SessionStart",
        "additionalContext": "sekure: disabled, needs Python >= 3.11 as `python3`.",
    }}))
    raise SystemExit(0)

raise SystemExit(session_start(sys.stdin, sys.stdout))
