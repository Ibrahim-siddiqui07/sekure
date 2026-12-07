import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from sekure.hook_entry import pre_tool
except Exception:  # noqa: BLE001 - broken env fails open; session_start reports "security hooks DISABLED"
    raise SystemExit(0)

raise SystemExit(pre_tool(sys.stdin, sys.stdout))
