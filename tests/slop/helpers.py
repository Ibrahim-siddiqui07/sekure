"""Shared helpers for slop tests: temp git repos and a fake ruff on PATH."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(root: Path, *args: str) -> str:
    env = {**os.environ, **GIT_ENV}
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=env).stdout


def init_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    return root


def commit_all(root: Path, message: str = "c") -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def install_fake_tool(bin_dir: Path, monkeypatch, name: str, output: object = (), exit_code: int = 1) -> Path:
    """A fake `name` that prints canned output and records argv, cwd and the cwd's biome.json, one JSON line per call.
    Prepended to PATH, so git stays reachable."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    payload = output if isinstance(output, str) else json.dumps(output if isinstance(output, dict) else list(output))
    data = bin_dir / f"{name}-output.txt"
    data.write_text(payload, encoding="utf-8")
    record = bin_dir / f"{name}-argv.json"
    script = bin_dir / name
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "cfg = os.path.join(os.getcwd(), 'biome.json')\n"
        "entry = {'argv': sys.argv[1:], 'cwd': os.getcwd(),\n"
        "         'config': open(cfg).read() if os.path.exists(cfg) else None}\n"
        f"with open({str(record)!r}, 'a') as f: f.write(json.dumps(entry) + '\\n')\n"
        f"sys.stdout.write(open({str(data)!r}).read())\n"
        f"sys.exit({exit_code})\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    return record


def calls(record: Path) -> list[list[str]]:
    return [json.loads(line)["argv"] for line in record.read_text().splitlines()]


def install_fake_ruff(bin_dir: Path, monkeypatch, output: object = (), exit_code: int = 1) -> Path:
    return install_fake_tool(bin_dir, monkeypatch, "ruff", output, exit_code)


def ruff_item(path: Path, row: int, code: str, message: str = "msg") -> dict:
    return {"code": code, "filename": str(path), "location": {"row": row, "column": 1}, "message": message}


def rdjson(*items: tuple[Path, int, str]) -> dict:
    return {"source": {"name": "Biome"}, "diagnostics": [
        {"code": {"value": rule if "/" in rule else f"lint/suspicious/{rule}"}, "message": "msg", "severity": "ERROR",
         "location": {"path": str(path), "range": {"start": {"line": line, "column": 1}}}}
        for path, line, rule in items]}
