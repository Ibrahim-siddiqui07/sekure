import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from sekure.hook_entry import post_tool
except Exception:  # noqa: BLE001 - warnings are advisory; never break a tool call
    raise SystemExit(0)

raise SystemExit(post_tool(sys.stdin, sys.stdout))
