import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SLACK = float(os.environ.get("SEKURE_LATENCY_SLACK", "1.0"))


def call(script, payload, env_extra):
    env = {**os.environ, **env_extra}
    start = time.perf_counter()
    proc = subprocess.run([sys.executable, "-I", str(ROOT / "hooks" / script)],
                          input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=10)
    return proc, time.perf_counter() - start


@pytest.mark.parametrize("script,budget", [("session_start.py", 0.3), ("prompt_hint.py", 0.3)])
def test_hook_runs_isolated_within_budget(tmp_path, skills_root, script, budget):
    env = {"SEKURE_SKILLS_DIR": str(skills_root), "SEKURE_HOME": str(tmp_path / "home")}
    proc, elapsed = call(script, {"cwd": str(tmp_path), "prompt": "fix this bug"}, env)
    assert proc.returncode == 0, proc.stderr
    assert elapsed < budget * SLACK, f"{script} took {elapsed:.3f}s"
    if proc.stdout:
        assert "hookSpecificOutput" in json.loads(proc.stdout)


@pytest.mark.parametrize("script", ["session_start.py", "prompt_hint.py"])
def test_hook_survives_broken_package(tmp_path, script):
    fake = tmp_path / "plugin"
    (fake / "hooks").mkdir(parents=True)
    (fake / "sekure").mkdir()
    (fake / "sekure" / "__init__.py").write_text("")
    (fake / "sekure" / "hook_entry.py").write_text("import module_that_does_not_exist\n")
    (fake / "hooks" / script).write_text((ROOT / "hooks" / script).read_text())
    proc = subprocess.run([sys.executable, "-I", str(fake / "hooks" / script)],
                          input="{}", capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0 and proc.stderr == ""
    if script == "session_start.py":
        assert "Python >= 3.11" in json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]


def test_hooks_json_wiring():
    data = json.loads((ROOT / "hooks" / "hooks.json").read_text())
    for event in ("SessionStart", "UserPromptSubmit"):
        entry = data["hooks"][event][0]["hooks"][0]
        assert entry["type"] == "command" and "python3 -I" in entry["command"]
        assert "${CLAUDE_PLUGIN_ROOT}" in entry["command"] and entry["timeout"] <= 2
