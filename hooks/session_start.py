import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from sekure.hook_entry import session_start
except Exception as exc:  # noqa: BLE001 - e.g. python3 < 3.11 has no tomllib; never break the session
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "SessionStart",
        "additionalContext": "sekure: disabled, needs Python >= 3.11 as `python3`.\n"
                             f"sekure: security hooks DISABLED: {type(exc).__name__}: {exc}"[:400],
    }}))
    raise SystemExit(0)

raise SystemExit(session_start(sys.stdin, sys.stdout))
