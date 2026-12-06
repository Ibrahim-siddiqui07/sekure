import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from sekure import onboard, tomlw

ROOT = Path(__file__).parents[1]
SLACK = float(os.environ.get("SEKURE_LATENCY_SLACK", "1.0"))
TIMING_RUNS = 3


def call(script, payload, env_extra):
    env = {**os.environ, **env_extra}
    start = time.perf_counter()
    proc = subprocess.run([sys.executable, "-I", str(ROOT / "hooks" / script)],
                          input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=10)
    return proc, time.perf_counter() - start


def configured_project(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".sekure").mkdir(parents=True)
    doc = onboard.profile_document(onboard.Answers(), "0.1.0")
    (repo / ".sekure" / "profile.toml").write_text(tomlw.dumps(doc))
    return repo


@pytest.mark.parametrize("script,budget", [("session_start.py", 0.3), ("prompt_hint.py", 0.15)])
def test_hook_runs_isolated_within_budget(tmp_path, skills_root, script, budget):
    repo = configured_project(tmp_path)
    env = {"SEKURE_SKILLS_DIR": str(skills_root), "SEKURE_HOME": str(tmp_path / "home")}
    payload = {"cwd": str(repo), "prompt": "fix this bug"}
    call(script, payload, env)  # warm the bytecode cache so we time steady state
    # Best of N: wall-clock timing on a loaded machine is noisy; the minimum reflects the hook's own cost.
    proc, elapsed = min((call(script, payload, env) for _ in range(TIMING_RUNS)), key=lambda r: r[1])
    assert proc.returncode == 0, proc.stderr
    print(f"LATENCY {script} {elapsed:.3f}s (budget {budget}s)")
    assert elapsed < budget * SLACK, f"{script} took {elapsed:.3f}s"
    out = json.loads(proc.stdout)
    assert "hookSpecificOutput" in out
    if script == "prompt_hint.py":
        assert "sekure:debug" in out["hookSpecificOutput"]["additionalContext"]


def test_statusline_command_within_budget(tmp_path):
    repo = configured_project(tmp_path)
    env = {**os.environ, "SEKURE_HOME": str(tmp_path / "home")}
    cmd = [sys.executable, "-I", str(ROOT / "bin" / "sekure"), "statusline"]
    payload = json.dumps({"cwd": str(repo), "cost": {"total_cost_usd": 1.5}})
    subprocess.run(cmd, input=payload, capture_output=True, text=True, env=env, timeout=10)

    def timed():
        start = time.perf_counter()
        result = subprocess.run(cmd, input=payload, capture_output=True, text=True, env=env, timeout=10)
        return result, time.perf_counter() - start

    proc, elapsed = min((timed() for _ in range(TIMING_RUNS)), key=lambda r: r[1])
    assert proc.returncode == 0, proc.stderr
    print(f"LATENCY statusline {elapsed:.3f}s (budget 0.15s)")
    assert proc.stdout.startswith("sekure"), proc.stdout
    assert elapsed < 0.15 * SLACK, f"statusline took {elapsed:.3f}s"


@pytest.mark.parametrize("module", ["sekure.hook_entry", "sekure.context"])
def test_hot_path_does_not_load_heavy_modules(module):
    code = (
        f"import sys; sys.path.insert(0, {str(ROOT)!r}); import {module}; "
        "heavy = {'sekure.doctor', 'subprocess', 'concurrent.futures', 'tempfile'} & set(sys.modules); "
        "print(sorted(heavy))"
    )
    proc = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=10)
    assert proc.stdout.strip() == "[]", proc.stdout + proc.stderr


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
